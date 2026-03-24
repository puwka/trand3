import asyncio
from fastapi import APIRouter, Body, HTTPException
from datetime import datetime, timezone

from app.database import table
from app.adapters import ReelsAdapter, TikTokAdapter, VKAdapter, YouTubeAdapter
from app.models import (
    SourceCreate,
    SourceBulkCreate,
    SourceResponse,
    TopicCreate,
    TopicResponse,
    VideoResponse,
    PublishedVideoAnalytics,
)
from app.services.published_metrics import fetch_published_metrics
from app.services.collector_service import fetch_from_sources
from app.services.ingestion_helpers import parse_source_identifier, platform_to_collector
from app.services.analyzer import average_views_via_neuroapi, deep_analyze_source_anomaly

router = APIRouter()


def _sources():
    return table("sources")


def _topics():
    return table("topics")


def _videos():
    return table("videos")


def _run_async(coro):
    try:
        return asyncio.run(coro)
    except RuntimeError:
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()


def _direct_source_fetch(platform: str, ident: str, sample_size: int) -> list:
    """
    Source analysis must use direct adapters only (no Apify).
    """
    p = platform_to_collector(platform)
    if p == "tiktok":
        return _run_async(TikTokAdapter(max_results=sample_size).fetch_from_sources([ident]))
    if p == "reels":
        return _run_async(ReelsAdapter(max_results=sample_size).fetch_from_sources([ident]))
    if p == "youtube":
        return _run_async(YouTubeAdapter(max_results=sample_size).fetch_from_sources([ident]))
    if p == "vk":
        return _run_async(VKAdapter(max_results=sample_size).fetch_from_sources([ident]))
    return _run_async(fetch_from_sources([ident], p, use_apify=False, max_results=sample_size))


def _refresh_source_avg_views(source_row: dict, sample_size: int = 20) -> dict:
    """
    Recalculate average views for source by latest videos from its channel/profile.
    Stores:
    - avg_views_last_20
    - avg_views_last_20_count
    - avg_views_last_20_updated_at
    """
    source_id = source_row.get("id")
    if not source_id:
        raise HTTPException(status_code=400, detail="Source id is required")

    platform = str(source_row.get("platform") or "")
    url = str(source_row.get("url") or "")
    ident = parse_source_identifier(platform, url)
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    if not ident:
        payload = {
            "avg_views_last_20": None,
            "avg_views_last_20_count": 0,
            "avg_views_last_20_updated_at": now_iso,
        }
        updated = _sources().update(payload, id=source_id)
        return updated[0] if updated else {**source_row, **payload}

    videos = _direct_source_fetch(platform, ident, sample_size)
    videos = sorted(videos, key=lambda v: (v.publish_time is not None, v.publish_time), reverse=True)
    sample = videos[:sample_size]
    views = [max(0, int(v.views or 0)) for v in sample]

    try:
        avg_views = average_views_via_neuroapi(views)
    except Exception:
        avg_views = int(round(sum(views) / len(views))) if views else None
    payload = {
        "avg_views_last_20": avg_views,
        "avg_views_last_20_count": len(views),
        "avg_views_last_20_updated_at": now_iso,
    }
    updated = _sources().update(payload, id=source_id)
    return updated[0] if updated else {**source_row, **payload}

def _is_distributed_or_uploaded_video(row: dict) -> bool:
    """
    In your full DB schema, videos used by the bot/distribution flow have extra fields like:
    uploaded_by_user_id, content_code, performer_code, performer_sequence, drive_file_id, etc.
    Those should NOT appear in the main Dashboard feed.
    """
    markers = (
        "uploaded_by_user_id",
        "content_code",
        "performer_code",
        "performer_sequence",
        "drive_file_id",
    )
    return any(row.get(k) not in (None, "", 0) for k in markers)


# --- Sources ---
@router.get("/sources", response_model=list[SourceResponse])
def list_sources():
    return _sources().select(order="created_at", desc=True)


@router.post("/sources", response_model=SourceResponse)
def create_source(source: SourceCreate):
    r = _sources().insert(source.dict())
    if not r:
        raise HTTPException(status_code=500, detail="Failed to create source")
    try:
        return _refresh_source_avg_views(r[0])
    except Exception:
        # Source should still be created even if external parsing fails.
        return r[0]


@router.post("/sources/bulk")
def create_sources_bulk(body: SourceBulkCreate):
    urls = [u.strip() for u in body.urls if isinstance(u, str) and u.strip()]
    if not urls:
        raise HTTPException(status_code=400, detail="No valid urls provided")

    unique_urls: list[str] = []
    seen: set[str] = set()
    for url in urls:
        key = url.lower()
        if key in seen:
            continue
        seen.add(key)
        unique_urls.append(url)

    existing_rows = _sources().select(columns="url", platform=body.platform.value)
    existing = {str(r.get("url", "")).strip().lower() for r in existing_rows if r.get("url")}

    created = 0
    skipped = 0
    for url in unique_urls:
        if url.lower() in existing:
            skipped += 1
            continue
        payload = {
            "platform": body.platform.value,
            "url": url,
            "status": body.status.value,
            "parse_interval_minutes": body.parse_interval_minutes,
        }
        inserted = _sources().insert(payload)
        if inserted:
            created += 1
            existing.add(url.lower())
            try:
                _refresh_source_avg_views(inserted[0])
            except Exception:
                pass
        else:
            skipped += 1

    return {"ok": True, "created": created, "skipped": skipped, "total": len(unique_urls)}


@router.post("/sources/{source_id}/refresh-avg-views", response_model=SourceResponse)
def refresh_source_avg_views(source_id: str):
    rows = _sources().select(id=source_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Source not found")
    return _refresh_source_avg_views(rows[0])


@router.delete("/sources/{source_id}")
def delete_source(source_id: str):
    _sources().delete(id=source_id)
    return {"ok": True}


@router.patch("/sources/{source_id}", response_model=SourceResponse)
def update_source(source_id: str, body: dict = Body(...)):
    """Update source. Body: {platform?, url?, status?, parse_interval_minutes?}."""
    allowed = {"platform", "url", "status", "parse_interval_minutes"}
    payload = {k: v for k, v in body.items() if k in allowed and v is not None}
    if not payload:
        raise HTTPException(status_code=400, detail="No fields to update")
    r = _sources().update(payload, id=source_id)
    if not r:
        raise HTTPException(status_code=404, detail="Source not found")
    return r[0]


# --- Topics ---
@router.get("/topics", response_model=list[TopicResponse])
def list_topics():
    return _topics().select(order="created_at", desc=True)


@router.post("/topics", response_model=TopicResponse)
def create_topic(topic: TopicCreate):
    r = _topics().insert(topic.dict())
    if not r:
        raise HTTPException(status_code=500, detail="Failed to create topic")
    return r[0]


@router.delete("/topics/{topic_id}")
def delete_topic(topic_id: str):
    _topics().delete(id=topic_id)
    return {"ok": True}


@router.patch("/topics/{topic_id}", response_model=TopicResponse)
def update_topic(topic_id: str, body: dict = Body(...)):
    """Update topic. Body: {keyword?, description?}."""
    allowed = {"keyword", "description"}
    payload = {k: v for k, v in body.items() if k in allowed}
    if not payload:
        raise HTTPException(status_code=400, detail="No fields to update")
    r = _topics().update(payload, id=topic_id)
    if not r:
        raise HTTPException(status_code=404, detail="Topic not found")
    return r[0]


# --- Videos ---
@router.get("/videos", response_model=list[VideoResponse])
def list_videos():
    rows = _videos().select(order="created_at", desc=True, is_viral="true")
    return [r for r in rows if not _is_distributed_or_uploaded_video(r)]


@router.get("/videos/all", response_model=list[VideoResponse])
def list_all_videos():
    rows = _videos().select(order="created_at", desc=True)
    return [r for r in rows if not _is_distributed_or_uploaded_video(r)]


@router.delete("/videos/{video_id}")
def delete_video(video_id: str):
    rows = _videos().select(columns="id", id=video_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Video not found")
    _videos().delete(id=video_id)
    return {"ok": True}


@router.get("/parse-now/status")
def parse_now_status():
    """Проверка: идёт ли парсинг (авто или вручную)."""
    from app.worker import is_parsing_in_progress

    return {"running": is_parsing_in_progress()}


@router.post("/parse-now")
def parse_now():
    """Запустить парсинг вручную (все активные источники)."""
    from app.worker import run_worker_cycle_manual

    stats = run_worker_cycle_manual()
    if stats.get("error_message"):
        return {"ok": False, "message": stats["error_message"], **stats}
    sources = _sources().select()
    sources_active = [s for s in sources if s.get("status") == "active"]
    if not sources_active:
        return {"ok": True, "message": "Добавьте хотя бы один источник (канал) в Настройках", **stats}
    if stats["processed"] == 0 and stats["skipped"] == 0 and stats["errors"] == 0:
        hint = "Видео не найдено за последние 30 дней."
        if stats.get("rejected_by_views", 0):
            hint = f"Найдено видео, но все {stats['rejected_by_views']} отсечено фильтром просмотров (>300k). Установите MIN_VIEWS_THRESHOLD=0 в .env для отключения."
        else:
            hint += " Проверьте формат URL (YouTube: youtube.com/@username или youtube.com/channel/UC...) и что канал публикует Shorts."
        return {"ok": True, "message": hint, **stats}

    msg = f"Обработано: {stats['processed']}, вирусных: {stats['viral']}"
    if stats.get("rejected_by_views", 0):
        msg += f", по просмотрам: {stats['rejected_by_views']}"
    if stats.get("rejected_filter", 0):
        msg += f", pipeline: {stats['rejected_filter']}"
    if stats["skipped"]:
        msg += f", пропущено (уже есть): {stats['skipped']}"
    if stats["errors"]:
        msg += f", ошибок: {stats['errors']}"
    return {"ok": True, "message": msg, **stats}


def _normalize_sheet_id(value: str) -> str:
    """Extract spreadsheet ID from URL or raw ID."""
    if not value or not value.strip():
        return ""
    s = value.strip().strip('"\'')
    # URL: .../d/ID/edit or .../d/ID?...
    if "/d/" in s:
        s = s.split("/d/")[-1].split("/")[0].split("?")[0].split("#")[0]
    # Raw ID with trailing path
    elif "/" in s or "?" in s:
        s = s.split("/")[0].split("?")[0].split("#")[0]
    return s.strip()


# --- Export to Google Sheets ---
@router.post("/export/google-sheets")
def export_to_google_sheets():
    """Выгрузить видео в Google Таблицу."""
    import os
    from app.config import settings
    from app.services.google_sheets_export import export_videos_to_sheet

    raw = settings.google_sheet_id or os.getenv("GOOGLE_SHEET_ID", "")
    sheet_id = _normalize_sheet_id(raw)
    if not sheet_id:
        raise HTTPException(
            status_code=400,
            detail="GOOGLE_SHEET_ID не настроен. Добавьте в .env ID таблицы из URL: docs.google.com/spreadsheets/d/ID/edit",
        )

    videos = _videos().select(order="created_at", desc=True)
    result = export_videos_to_sheet(videos, sheet_id=sheet_id)
    if not result["ok"]:
        raise HTTPException(status_code=500, detail=result["message"])
    return result


# --- Config status (для настроек, без секретов) ---
@router.get("/config/status")
def config_status():
    """Текущий статус интеграций (без секретов)."""
    from app.config import settings, ingestion_settings

    return {
        "youtube": bool(ingestion_settings.YOUTUBE_API_KEY),
        "apify": bool(ingestion_settings.USE_APIFY and ingestion_settings.APIFY_TOKEN),
        "use_apify": bool(ingestion_settings.USE_APIFY),
        "apify_actors": {
            "tiktok": ingestion_settings.APIFY_TIKTOK_ACTOR,
            "reels": ingestion_settings.APIFY_REELS_ACTOR,
            "youtube": ingestion_settings.APIFY_YOUTUBE_ACTOR,
        },
        "google_sheets": bool(getattr(settings, "google_sheet_id", "") or ""),
        "dry_run": ingestion_settings.DRY_RUN,
        "debug": ingestion_settings.DEBUG,
    }


@router.get("/config/parser")
def config_parser():
    """Параметры парсера (из .env)."""
    from app.config import ingestion_settings

    return {
        "max_results_per_platform": ingestion_settings.MAX_RESULTS_PER_PLATFORM,
        "request_timeout": ingestion_settings.REQUEST_TIMEOUT,
        "retry_count": ingestion_settings.RETRY_COUNT,
        "apify_timeout_secs": ingestion_settings.APIFY_TIMEOUT_SECS,
    }


@router.get("/config/min-views-threshold")
def get_min_views_threshold():
    """Минимум просмотров для попадания в базу/панель."""
    from app.services.app_config import get_min_views_threshold as _get

    return {"min_views_threshold": _get()}


@router.patch("/config/min-views-threshold")
def set_min_views_threshold(body: dict = Body(...)):
    """Body: {min_views_threshold: int}."""
    if "min_views_threshold" not in body:
        raise HTTPException(status_code=400, detail="min_views_threshold is required")
    try:
        v = int(body["min_views_threshold"])
    except Exception:
        raise HTTPException(status_code=400, detail="min_views_threshold must be int")
    v = max(0, min(2_000_000_000, v))
    from app.services.app_config import set_int

    set_int("min_views_threshold", v)
    return {"ok": True, "min_views_threshold": v}


@router.get("/config/anomaly")
def get_anomaly_config():
    from app.services.app_config import (
        get_anomaly_baseline_videos,
        get_anomaly_multiplier,
    )

    return {
        "baseline_videos": get_anomaly_baseline_videos(),
        "multiplier_1h": get_anomaly_multiplier("1h"),
        "multiplier_3h": get_anomaly_multiplier("3h"),
        "multiplier_24h": get_anomaly_multiplier("24h"),
        "multiplier_7d": get_anomaly_multiplier("7d"),
        "multiplier_30d": get_anomaly_multiplier("30d"),
    }


@router.patch("/config/anomaly")
def set_anomaly_config(body: dict = Body(...)):
    from app.services.app_config import set_float, set_int

    payload: dict = {}
    if "baseline_videos" in body:
        try:
            bv = int(body["baseline_videos"])
        except Exception:
            raise HTTPException(status_code=400, detail="baseline_videos must be int")
        payload["baseline_videos"] = set_int("anomaly_baseline_videos", max(5, min(200, bv)))

    keys = ("1h", "3h", "24h", "7d", "30d")
    for k in keys:
        field = f"multiplier_{k}"
        if field not in body:
            continue
        try:
            v = float(body[field])
        except Exception:
            raise HTTPException(status_code=400, detail=f"{field} must be number")
        payload[field] = set_float(f"anomaly_multiplier_{k}", max(1.0, min(100.0, v)))
    if not payload:
        raise HTTPException(status_code=400, detail="No fields to update")
    return {"ok": True, **payload}


@router.get("/anomalies/sources")
def list_source_anomalies(limit: int = 200, source_id: str | None = None, platform: str | None = None):
    limit = max(1, min(1000, int(limit)))
    filters = {"is_anomaly": "true"}
    if source_id:
        filters["source_id"] = source_id
    if platform:
        filters["platform"] = platform
    rows = table("source_video_snapshots").select(order="captured_at", desc=True, **filters)
    return rows[:limit]


@router.post("/anomalies/sources/{snapshot_id}/deep-analyze")
def deep_analyze_source_snapshot(snapshot_id: str):
    import json

    rows = table("source_video_snapshots").select(id=snapshot_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Snapshot not found")
    snapshot = rows[0]
    result = deep_analyze_source_anomaly(snapshot)
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    payload = {
        "deep_analysis_summary": result.get("summary") or "",
        "deep_analysis_json": json.dumps(result.get("raw_json") or {}, ensure_ascii=False),
        "deep_analysis_at": now_iso,
    }
    updated = table("source_video_snapshots").update(payload, id=snapshot_id)
    return {"ok": True, "snapshot": updated[0] if updated else snapshot, "analysis": result}


# --- Published videos analytics ---
@router.get("/videos/published", response_model=list[PublishedVideoAnalytics])
def list_published_videos():
    """
    Аналитика выложенных видео:
    связывает video_distribution + video_results + videos + users.
    """
    # Distribution assignments (one per performer per video)
    distributions = table("video_distribution").select(order="assigned_at", desc=True)
    if not distributions:
        return []

    video_rows = {v["id"]: v for v in table("videos").select()}
    user_rows = {u["id"]: u for u in table("users").select()}
    results = table("video_results").select()

    # Group all results per distribution (одно задание может иметь несколько ссылок).
    results_by_dist: dict[str, list[dict]] = {}
    for r in results:
        did = r.get("distribution_id")
        if not did:
            continue
        results_by_dist.setdefault(did, []).append(r)

    for did in results_by_dist:
        results_by_dist[did].sort(
            key=lambda x: x.get("created_at") or "",
            reverse=True,
        )

    items: list[PublishedVideoAnalytics] = []
    for d in distributions:
        vid = d.get("video_id")
        uid = d.get("user_id")
        v = video_rows.get(vid or "")
        u = user_rows.get(uid or "")
        related_results = results_by_dist.get(d.get("id")) or [None]

        if not v:
            # Skip orphaned distribution rows
            continue

        user_name = None
        if u:
            user_name = (
                u.get("full_name")
                or u.get("username")
                or (str(u.get("telegram_id")) if u.get("telegram_id") else None)
            )

        for r in related_results:
            row = r or {}
            items.append(
                PublishedVideoAnalytics(
                    distribution_id=d.get("id"),
                    result_id=row.get("id"),
                    video_id=vid,
                    user_id=uid,
                    user_name=user_name,
                    video_title=v.get("title") or "",
                    video_platform=v.get("platform"),
                    topic_id=v.get("topic_id"),
                    performer_code=v.get("performer_code"),
                    performer_sequence=v.get("performer_sequence"),
                    completed=bool(d.get("completed")),
                    assigned_at=d.get("assigned_at"),
                    completed_at=d.get("completed_at"),
                    result_url=row.get("url"),
                    result_platform=row.get("platform"),
                    result_created_at=row.get("created_at"),
                    analyze_interval_minutes=row.get("analyze_interval_minutes"),
                    last_analyzed_at=row.get("last_analyzed_at"),
                    views=row.get("views"),
                    likes=row.get("likes"),
                    comments=row.get("comments"),
                    shares=row.get("shares"),
                )
            )

    return items


@router.patch("/video-results/{result_id}")
def update_video_result(result_id: str, body: dict = Body(...)):
    """Update video_results row. Body supports: analyze_interval_minutes."""
    allowed = {"analyze_interval_minutes"}
    payload = {k: v for k, v in body.items() if k in allowed and v is not None}
    if not payload:
        raise HTTPException(status_code=400, detail="No fields to update")
    # clamp interval (0 disables)
    if "analyze_interval_minutes" in payload:
        try:
            v = int(payload["analyze_interval_minutes"])
        except Exception:
            raise HTTPException(status_code=400, detail="analyze_interval_minutes must be int")
        payload["analyze_interval_minutes"] = max(0, min(1440, v))
    r = table("video_results").update(payload, id=result_id)
    if not r:
        raise HTTPException(status_code=404, detail="Result not found")
    return {"ok": True, "result": r[0]}


@router.post("/video-results/{result_id}/analyze-now")
def analyze_video_result_now(result_id: str):
    """Fetch metrics now and store into video_results."""
    rows = table("video_results").select(id=result_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Result not found")
    row = rows[0]
    url = row.get("url")
    if not url:
        raise HTTPException(status_code=400, detail="No url to analyze")
    m = fetch_published_metrics(str(url))
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    payload = {
        "last_analyzed_at": now,
        "views": m.views,
        "likes": m.likes,
        "comments": m.comments,
        "shares": m.shares,
    }
    if m.platform and not row.get("platform"):
        payload["platform"] = m.platform
    updated = table("video_results").update(payload, id=result_id)
    return {"ok": True, "metrics": payload, "row": updated[0] if updated else None}
