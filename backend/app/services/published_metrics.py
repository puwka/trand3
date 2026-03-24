"""
Fetch basic public metrics (views/likes/comments/shares) for a published video URL.

Priority:
1) Platform APIs already used by the app (YouTube Data API / VK API / TikTokApi)
2) Fallback to yt-dlp extractors (best-effort)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

import yt_dlp

from app.config import ingestion_settings
from app.adapters.vk_adapter import VK_API_BASE

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PublishedMetrics:
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    platform: str | None = None


def _int(v):
    try:
        if v is None:
            return None
        return int(v)
    except Exception:
        return None


def _extract_youtube_id(url: str) -> str | None:
    u = urlparse(url)
    host = (u.netloc or "").lower()
    path = u.path or ""
    qs = parse_qs(u.query or "")
    if "youtu.be" in host:
        vid = path.strip("/").split("/")[0]
        return vid or None
    if "youtube.com" in host:
        if path.startswith("/watch"):
            vid = (qs.get("v") or [None])[0]
            return vid or None
        if path.startswith("/shorts/"):
            vid = path.split("/shorts/", 1)[1].split("/", 1)[0]
            return vid or None
        if path.startswith("/embed/"):
            vid = path.split("/embed/", 1)[1].split("/", 1)[0]
            return vid or None
    return None


def _extract_tiktok_id(url: str) -> str | None:
    # https://www.tiktok.com/@user/video/123...
    u = urlparse(url)
    parts = [p for p in (u.path or "").split("/") if p]
    for i, p in enumerate(parts):
        if p == "video" and i + 1 < len(parts):
            return parts[i + 1]
    return None


def _extract_vk_owner_video(url: str) -> tuple[str, str] | None:
    # clip{owner_id}_{video_id} or video{owner_id}_{video_id}
    p = (urlparse(url).path or "").lower()
    for prefix in ("/clip", "/video"):
        if prefix in p:
            tail = p.split(prefix, 1)[1].strip("/")
            if "_" in tail:
                owner_id, vid = tail.split("_", 1)
                return owner_id, vid
    return None


def _fetch_youtube(url: str) -> PublishedMetrics | None:
    vid = _extract_youtube_id(url)
    if not vid or not ingestion_settings.YOUTUBE_API_KEY:
        return None
    try:
        from googleapiclient.discovery import build

        yt = build("youtube", "v3", developerKey=ingestion_settings.YOUTUBE_API_KEY, cache_discovery=False)
        resp = yt.videos().list(part="statistics", id=vid).execute()
        items = resp.get("items") or []
        if not items:
            return None
        stats = items[0].get("statistics") or {}
        return PublishedMetrics(
            views=_int(stats.get("viewCount")),
            likes=_int(stats.get("likeCount")),
            comments=_int(stats.get("commentCount")),
            shares=None,
            platform="YouTube",
        )
    except Exception as e:
        logger.warning("[published_metrics] youtube fetch failed: %s", e)
        return None


def _fetch_vk(url: str) -> PublishedMetrics | None:
    if not ingestion_settings.VK_TOKEN:
        return None
    ids = _extract_vk_owner_video(url)
    if not ids:
        return None
    owner_id, vid = ids
    try:
        import httpx

        params = {
            "access_token": ingestion_settings.VK_TOKEN,
            "v": "5.131",
            "videos": f"{owner_id}_{vid}",
        }
        r = httpx.get(f"{VK_API_BASE}/video.get", params=params, timeout=30)
        data = r.json()
        if data.get("error"):
            return None
        items = (data.get("response") or {}).get("items") or []
        if not items:
            return None
        d = items[0]
        return PublishedMetrics(
            views=_int(d.get("views")),
            likes=_int((d.get("likes") or {}).get("count") if isinstance(d.get("likes"), dict) else None),
            comments=_int(d.get("comments")),
            shares=None,
            platform="VK",
        )
    except Exception as e:
        logger.warning("[published_metrics] vk fetch failed: %s", e)
        return None


def _fetch_tiktok(url: str) -> PublishedMetrics | None:
    if not ingestion_settings.TIKTOK_ENABLED:
        return None
    vid = _extract_tiktok_id(url)
    if not vid:
        return None
    try:
        import asyncio
        from TikTokApi import TikTokApi

        async def _run():
            api = TikTokApi()
            async with api:
                ms_token = ingestion_settings.TIKTOK_MS_TOKEN
                ms_tokens = [ms_token] if ms_token else []
                await api.create_sessions(
                    ms_tokens=ms_tokens,
                    num_sessions=1,
                    sleep_after=3,
                    browser=ingestion_settings.TIKTOK_BROWSER,
                    headless=True,
                )
                v = api.video(id=vid)
                data = await v.info()
                stats = (data or {}).get("stats") or (data or {}).get("statsV2") or {}
                return PublishedMetrics(
                    views=_int(stats.get("playCount") or stats.get("play_count")),
                    likes=_int(stats.get("diggCount") or stats.get("digg_count")),
                    comments=_int(stats.get("commentCount") or stats.get("comment_count")),
                    shares=_int(stats.get("shareCount") or stats.get("share_count")),
                    platform="TikTok",
                )

        return asyncio.run(_run())
    except Exception as e:
        logger.warning("[published_metrics] tiktok fetch failed: %s", e)
        return None


def fetch_published_metrics(url: str) -> PublishedMetrics:
    # 1) Try platform APIs (same sources as ingestion)
    for fn in (_fetch_youtube, _fetch_vk, _fetch_tiktok):
        m = fn(url)
        if m:
            return m

    # 2) Fallback: yt-dlp best-effort
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": False,
        "skip_download": True,
    }

    try:
        # Do NOT load browser cookies here — can fail on Windows DPAPI.
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False) or {}
    except Exception as e:
        logger.warning("[published_metrics] yt-dlp fallback failed: %s", e)
        return PublishedMetrics(platform=None)

    # yt-dlp keys vary by extractor
    return PublishedMetrics(
        views=_int(info.get("view_count") or info.get("views")),
        likes=_int(info.get("like_count") or info.get("likes")),
        comments=_int(info.get("comment_count") or info.get("comments")),
        shares=_int(info.get("repost_count") or info.get("share_count") or info.get("shares")),
        platform=str(info.get("extractor_key") or info.get("extractor") or info.get("webpage_url_domain") or "")
        or None,
    )

