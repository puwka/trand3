from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.database import table
from app.models.video_model import Video
from app.services.app_config import get_anomaly_baseline_videos, get_anomaly_multiplier

WINDOWS_HOURS: dict[str, float] = {
    "1h": 1.0,
    "3h": 3.0,
    "24h": 24.0,
    "7d": 24.0 * 7,
    "30d": 24.0 * 30,
}


def _parse_iso(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
    s = str(value).strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _minutes_between(a: datetime | None, b: datetime | None) -> int | None:
    if not a or not b:
        return None
    return int((a - b).total_seconds() // 60)


def _load_source_snapshots(source_id: str, limit: int = 8000) -> list[dict]:
    rows = table("source_video_snapshots").select(order="captured_at", desc=True, source_id=source_id)
    return rows[:limit]


def _baseline_for_window(
    snapshots: list[dict],
    source_id: str,
    window_hours: float,
    baseline_videos: int,
    exclude_external_id: str,
) -> float | None:
    by_video: dict[str, dict[str, Any]] = {}
    window_minutes = int(window_hours * 60)
    for r in snapshots:
        if r.get("source_id") != source_id:
            continue
        ext = str(r.get("external_video_id") or "")
        if not ext or ext == exclude_external_id:
            continue
        age = r.get("age_minutes")
        if age is None:
            continue
        try:
            age_i = int(age)
        except Exception:
            continue
        if age_i < 0 or age_i > window_minutes:
            continue
        views = int(r.get("views") or 0)
        captured = _parse_iso(r.get("captured_at"))
        item = by_video.get(ext)
        if item is None:
            by_video[ext] = {"max_views": views, "latest": captured}
        else:
            item["max_views"] = max(int(item["max_views"]), views)
            prev_latest = item.get("latest")
            if captured and (prev_latest is None or captured > prev_latest):
                item["latest"] = captured

    items = list(by_video.values())
    items.sort(key=lambda x: x.get("latest") or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    selected = items[:baseline_videos]
    if not selected:
        return None
    vals = [int(i["max_views"]) for i in selected if int(i["max_views"]) >= 0]
    if not vals:
        return None
    return float(sum(vals)) / float(len(vals))


def store_source_video_snapshot(source_row: dict, video: Video) -> dict:
    source_id = str(source_row.get("id") or "")
    if not source_id:
        return {"ok": False, "reason": "missing_source_id"}

    captured_at = _iso_now()
    published_at = video.publish_time.isoformat().replace("+00:00", "Z") if video.publish_time else None
    captured_dt = _parse_iso(captured_at)
    published_dt = _parse_iso(published_at) if published_at else None
    age_minutes = _minutes_between(captured_dt, published_dt)
    external_video_id = f"{video.platform}:{video.video_id}"
    views = max(0, int(video.views or 0))
    likes = max(0, int(video.likes or 0))
    comments = max(0, int(video.comments or 0))
    shares = max(0, int(video.shares or 0))

    baseline_videos = get_anomaly_baseline_videos()
    snapshots = _load_source_snapshots(source_id)

    anomaly_window = None
    anomaly_ratio = None
    anomaly_score = 0.0
    baseline_map: dict[str, float | None] = {}

    for key, hours in WINDOWS_HOURS.items():
        baseline = _baseline_for_window(
            snapshots=snapshots,
            source_id=source_id,
            window_hours=hours,
            baseline_videos=baseline_videos,
            exclude_external_id=external_video_id,
        )
        baseline_map[key] = baseline
        if baseline is None or baseline <= 0:
            continue
        ratio = float(views) / baseline
        threshold = get_anomaly_multiplier(key)
        if ratio >= threshold:
            if anomaly_ratio is None or ratio > anomaly_ratio:
                anomaly_ratio = ratio
                anomaly_window = key
                anomaly_score = ratio

    payload = {
        "source_id": source_id,
        "platform": str(source_row.get("platform") or video.platform or ""),
        "external_video_id": external_video_id,
        "video_url": video.url or "",
        "video_title": (video.title or "")[:500],
        "published_at": published_at,
        "captured_at": captured_at,
        "age_minutes": age_minutes,
        "views": views,
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "baseline_1h": baseline_map["1h"],
        "baseline_3h": baseline_map["3h"],
        "baseline_24h": baseline_map["24h"],
        "baseline_7d": baseline_map["7d"],
        "baseline_30d": baseline_map["30d"],
        "anomaly_window": anomaly_window,
        "anomaly_ratio": anomaly_ratio,
        "anomaly_score": anomaly_score,
        "is_anomaly": anomaly_window is not None,
    }
    inserted = table("source_video_snapshots").insert(payload)
    return {"ok": bool(inserted), "row": inserted[0] if inserted else payload}
