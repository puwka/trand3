"""
Background Worker: Viral trend detector pipeline.
Fetch -> Hard filter -> Score -> Sort -> AI quality filter (top 30%) -> Save.
Auto-parse runs per source by parse_interval_minutes.
"""

import asyncio
import logging
from collections import defaultdict
from datetime import datetime, timezone

import httpx
from apscheduler.schedulers.background import BackgroundScheduler

from app.config import ingestion_settings
from app.database import table
from app.models.video_model import Video
from app.services.collector_service import fetch_from_sources
from app.services.ingestion_helpers import parse_source_identifier, platform_to_collector
from app.adapters.apify.apify_client import ApifyCreditsExhaustedError
from app.services.quality_gate import apply_quality_gate, GateResult
from app.services.viral_pipeline import run_viral_pipeline
from app.services.published_metrics import fetch_published_metrics
from app.services.source_metrics import store_source_video_snapshot

logging.basicConfig(level=logging.INFO)


def _parse_ts(value):
    """Parse last_parsed_at from DB (ISO string or None)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    s = str(value).strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return datetime.fromisoformat(s)
    except Exception:
        return None

# True when scheduler is running a cycle (auto-parse)
_parsing_in_progress = False


def is_parsing_in_progress() -> bool:
    return _parsing_in_progress


_CREDIT_KEYWORDS = ("credit", "quota", "usage limit", "exceeded", "plan limit", "insufficient", "лимит", "кредит")


def _is_source_credits_error(e: Exception) -> bool:
    msg = str(e).lower()
    return any(kw in msg for kw in _CREDIT_KEYWORDS)


logger = logging.getLogger(__name__)


def _sources_due() -> list[dict]:
    """Return active sources that are due for auto-parse (by parse_interval_minutes)."""
    now = datetime.now(timezone.utc)
    all_sources = table("sources").select(order="created_at", desc=True)
    due = []
    for s in all_sources:
        if s.get("status") != "active":
            continue
        interval = s.get("parse_interval_minutes")
        if interval is None:
            interval = 30
        try:
            interval = int(interval)
        except (TypeError, ValueError):
            interval = 30
        if interval <= 0:
            continue
        last = _parse_ts(s.get("last_parsed_at"))
        if last is None:
            due.append(s)
            continue
        if (now - last).total_seconds() >= interval * 60:
            due.append(s)
    return due


def run_worker_cycle():
    """One tick: run pipeline only for sources that are due by their interval."""
    global _parsing_in_progress
    due = _sources_due()
    if not due:
        return {"processed": 0, "viral": 0, "skipped": 0, "errors": 0, "rejected_filter": 0}
    _parsing_in_progress = True
    try:
        stats = _run_worker_cycle(sources=due)
        now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        for src in due:
            try:
                table("sources").update({"last_parsed_at": now_iso}, id=src["id"])
            except Exception as e:
                logger.warning("Failed to update last_parsed_at for source %s: %s", src.get("id"), e)
        return stats
    finally:
        _parsing_in_progress = False


def run_worker_cycle_manual():
    """Run pipeline for all active sources (manual «Парсить сейчас»). Does not update last_parsed_at."""
    global _parsing_in_progress
    _parsing_in_progress = True
    try:
        return _run_worker_cycle(sources=None)
    finally:
        _parsing_in_progress = False


def _run_worker_cycle(sources: list[dict] | None = None):
    """Inner implementation: fetch -> viral pipeline -> save. If sources given, use only those."""
    stats = {"processed": 0, "viral": 0, "skipped": 0, "errors": 0, "rejected_filter": 0}

    if sources is None:
        sources = table("sources").select(order="created_at", desc=True)
        sources = [s for s in sources if s.get("status") == "active"]
    if not sources:
        logger.info("No active sources, skipping cycle")
        return stats

    by_platform: dict[str, list[tuple[dict, str]]] = defaultdict(list)
    for src in sources:
        platform = (src.get("platform") or "").lower()
        url = src.get("url", "")
        ident = parse_source_identifier(platform, url)
        if ident:
            coll_platform = platform_to_collector(platform)
            by_platform[coll_platform].append((src, ident))

    if by_platform:
        logger.info("Worker fetching from platforms: %s", {p: len(v) for p, v in by_platform.items()})

    all_videos: list[tuple[dict, Video]] = []
    for coll_platform, items in by_platform.items():
        for src, ident in items:
            try:
                videos = asyncio.run(fetch_from_sources([ident], coll_platform))
                for v in videos:
                    all_videos.append((src, v))
                    try:
                        store_source_video_snapshot(src, v)
                    except Exception as se:
                        logger.warning(
                            "Failed to store source snapshot source=%s video=%s: %s",
                            src.get("id"),
                            getattr(v, "video_id", ""),
                            se,
                        )
            except ApifyCreditsExhaustedError as e:
                logger.exception(f"Fetch failed for {coll_platform}: {e}")
                stats["errors"] += 1
                stats["error_message"] = str(e)
            except Exception as e:
                logger.exception(f"Fetch failed for {coll_platform}: {e}")
                stats["errors"] += 1
                if _is_source_credits_error(e):
                    stats["error_message"] = f"Источник {coll_platform}: {e}"

    if not all_videos:
        return stats

    from app.services.app_config import get_min_views_threshold
    MIN_VIEWS_THRESHOLD = get_min_views_threshold()

    before_views_filter = len(all_videos)
    if MIN_VIEWS_THRESHOLD > 0:
        # Keep only videos with views >= threshold
        all_videos = [(src, v) for src, v in all_videos if (v.views or 0) >= MIN_VIEWS_THRESHOLD]
        rejected_by_views = before_views_filter - len(all_videos)
        if rejected_by_views:
            stats["rejected_by_views"] = rejected_by_views
        logger.info(
            "Views filter (>%s): %s fetched, %s passed, %s rejected",
            MIN_VIEWS_THRESHOLD, before_views_filter, len(all_videos), rejected_by_views,
        )
    if not all_videos:
        logger.info("All videos filtered out (views <= %s). Set MIN_VIEWS_THRESHOLD=0 in .env to disable.", MIN_VIEWS_THRESHOLD)
        return stats

    # Views-only mode: skip viral pipeline, AI, quality gate.
    # Save all videos that passed views filter.
    for source, video in all_videos:
        try:
            external_id = f"{video.platform}:{video.video_id}"
            existing = table("videos").select(columns="id", external_id=external_id)
            if existing:
                stats["skipped"] += 1
                continue

            title = (video.title or video.description or "")[:200] or "Video"
            desc = (video.description or "")[:5000]

            record = {
                "source_id": source["id"],
                "external_id": external_id,
                "title": title,
                "description": desc,
                "ai_summary": "",
                "virality_score": 10,
                "is_viral": True,
                "storage_path": video.url,
                "quality_decision_reason": "accepted_views_only",
                "views": int(video.views or 0),
            }

            if ingestion_settings.DRY_RUN:
                logger.info(
                    "[DRY_RUN] Would save (views-only): %s",
                    title[:50],
                )
                stats["processed"] += 1
                stats["viral"] += 1
                continue

            try:
                table("videos").insert(record)
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 409:
                    stats["skipped"] += 1
                    continue
                raise

            stats["processed"] += 1
            stats["viral"] += 1
            logger.info(
                f"Saved (views-only) {title[:50]}... views={video.views}"
            )

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 409:
                stats["skipped"] += 1
            else:
                stats["errors"] += 1
                body = ""
                try:
                    body = e.response.text
                except Exception:
                    body = ""
                logger.exception(
                    "Error saving video %s: %s; response=%s",
                    video.video_id,
                    e,
                    body[:2000] if body else "",
                )
        except Exception as e:
            stats["errors"] += 1
            logger.exception(f"Error saving video {video.video_id}: {e}")

    return stats


def start_worker(tick_minutes: int = 1):
    """Start the background scheduler. Tick every tick_minutes to check per-source intervals."""
    from datetime import datetime

    scheduler = BackgroundScheduler()
    scheduler.add_job(
        run_worker_cycle,
        "interval",
        minutes=tick_minutes,
        id="trend_worker",
        next_run_time=datetime.now(),
    )
    scheduler.add_job(
        analyze_published_due,
        "interval",
        minutes=1,
        id="published_analytics",
        next_run_time=datetime.now(),
    )
    scheduler.start()
    logger.info(f"Worker started, tick every {tick_minutes} min (per-source intervals)")


def analyze_published_due():
    """Analyze published video URLs (video_results.url) by per-row schedule."""
    now = datetime.now(timezone.utc)
    try:
        results = table("video_results").select(order="created_at", desc=True)
    except Exception as e:
        logger.warning("[published_analytics] failed to load video_results: %s", e)
        return

    analyzed = 0
    for r in results:
        url = r.get("url")
        if not url:
            continue
        interval = r.get("analyze_interval_minutes")
        if interval is None:
            interval = 60
        try:
            interval = int(interval)
        except Exception:
            interval = 60
        if interval <= 0:
            continue

        last = _parse_ts(r.get("last_analyzed_at"))
        if last is not None and (now - last).total_seconds() < interval * 60:
            continue

        try:
            m = fetch_published_metrics(str(url))
            payload = {
                "last_analyzed_at": now.isoformat().replace("+00:00", "Z"),
                "views": m.views,
                "likes": m.likes,
                "comments": m.comments,
                "shares": m.shares,
            }
            if m.platform and not r.get("platform"):
                payload["platform"] = m.platform
            table("video_results").update(payload, id=r.get("id"))
            analyzed += 1
            # protect from long runs
            if analyzed >= 50:
                break
        except Exception as e:
            logger.warning("[published_analytics] analyze failed for %s: %s", r.get("id"), e)
            continue

    if analyzed:
        logger.info("[published_analytics] analyzed=%d", analyzed)
