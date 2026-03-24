"""
Collector service: orchestrates adapters, merges results, applies deduplication.
Apify adapters extend (not replace) existing when USE_APIFY=True.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import List, Optional

from app.adapters import ReelsAdapter, TikTokAdapter, VKAdapter, YouTubeAdapter
from app.config import ingestion_settings
from app.models.video_model import Video
from app.services.deduplicator import deduplicate
from app.services.normalizer import normalize_videos

logger = logging.getLogger(__name__)


def _get_adapters(
    platforms: Optional[List[str]] = None,
    use_apify: Optional[bool] = None,
    max_results: Optional[int] = None,
) -> List:
    """Return direct adapters. If use_apify=True, direct adapters are disabled."""
    if use_apify is None:
        use_apify = bool(ingestion_settings.USE_APIFY and ingestion_settings.APIFY_TOKEN)
    all_adapters = {
        "tiktok": TikTokAdapter if ingestion_settings.TIKTOK_ENABLED and not use_apify else None,
        "youtube": YouTubeAdapter if ingestion_settings.YOUTUBE_API_KEY and not use_apify else None,
        "reels": ReelsAdapter if not use_apify else None,
        "vk": VKAdapter if ingestion_settings.VK_TOKEN and not use_apify else None,
    }
    selected = platforms or list(all_adapters.keys())
    return [
        all_adapters[p](max_results=max_results) if max_results is not None else all_adapters[p]()
        for p in selected
        if all_adapters.get(p) is not None
    ]


def _get_apify_adapters(
    platforms: Optional[List[str]] = None,
    use_apify: Optional[bool] = None,
    max_results: Optional[int] = None,
) -> List:
    """Return Apify adapters when USE_APIFY and token set. Extends, never replaces."""
    if use_apify is None:
        use_apify = bool(ingestion_settings.USE_APIFY and ingestion_settings.APIFY_TOKEN)
    if not use_apify:
        return []
    try:
        from app.adapters.apify import ApifyReelsAdapter, ApifyTikTokAdapter, ApifyYouTubeAdapter
    except ImportError as e:
        logger.warning("[APIFY] apify adapters import failed: %s", e)
        return []
    selected = platforms or ["tiktok", "reels", "youtube"]
    adapters = []
    if "tiktok" in selected:
        adapters.append(ApifyTikTokAdapter(max_results=max_results) if max_results is not None else ApifyTikTokAdapter())
    if "reels" in selected:
        adapters.append(ApifyReelsAdapter(max_results=max_results) if max_results is not None else ApifyReelsAdapter())
    if "youtube" in selected:
        adapters.append(ApifyYouTubeAdapter(max_results=max_results) if max_results is not None else ApifyYouTubeAdapter())
    return adapters


def _all_adapters(
    platforms: Optional[List[str]] = None,
    use_apify: Optional[bool] = None,
    max_results: Optional[int] = None,
) -> List:
    """Existing + Apify adapters. Apify runs in parallel, results merged."""
    base = _get_adapters(platforms, use_apify=use_apify, max_results=max_results)
    apify = _get_apify_adapters(platforms, use_apify=use_apify, max_results=max_results)
    return base + apify


async def fetch_trending(platforms: Optional[List[str]] = None) -> List[Video]:
    """Fetch trending videos from all platforms in parallel. Apify extends when USE_APIFY."""
    adapters = _all_adapters(platforms)
    if not adapters:
        logger.warning("No adapters enabled")
        return []

    start = time.monotonic()

    async def _fetch(a):
        try:
            return await a.fetch_trending()
        except Exception as e:
            logger.warning("[APIFY] fetch_trending failed for %s: %s", getattr(a, "platform", "?"), e)
            return []

    results = await asyncio.gather(*[_fetch(a) for a in adapters])
    flat = [v for sub in results for v in sub]
    flat = normalize_videos(flat)
    flat = deduplicate(flat)

    if ingestion_settings.DEBUG:
        elapsed = time.monotonic() - start
        per_platform = {a.platform: len(r) for a, r in zip(adapters, results)}
        logger.info(f"fetch_trending: {per_platform} in {elapsed:.2f}s, total={len(flat)}")

    return flat


async def fetch_by_keywords(
    keywords: List[str],
    platforms: Optional[List[str]] = None,
) -> List[Video]:
    """Fetch videos by keywords from all platforms in parallel. Apify extends when USE_APIFY."""
    adapters = _all_adapters(platforms)
    if not adapters:
        return []

    start = time.monotonic()

    async def _fetch(a):
        try:
            return await a.fetch_by_keywords(keywords)
        except Exception as e:
            logger.warning("[APIFY] fetch_by_keywords failed for %s: %s", getattr(a, "platform", "?"), e)
            return []

    results = await asyncio.gather(*[_fetch(a) for a in adapters])
    flat = [v for sub in results for v in sub]
    flat = normalize_videos(flat)
    flat = deduplicate(flat)

    if ingestion_settings.DEBUG:
        elapsed = time.monotonic() - start
        per_platform = {a.platform: len(r) for a, r in zip(adapters, results)}
        logger.info(f"fetch_by_keywords: {per_platform} in {elapsed:.2f}s, total={len(flat)}")

    return flat


async def fetch_from_sources(
    channel_list: List[str],
    platform: str,
    use_apify: Optional[bool] = None,
    max_results: Optional[int] = None,
) -> List[Video]:
    """
    Fetch videos from a list of channels/sources for a given platform.
    use_apify:
    - None: use global USE_APIFY from config
    - True: include Apify adapters
    - False: force direct adapters only
    max_results:
    - None: use global MAX_RESULTS_PER_PLATFORM from config
    - int: force max results per adapter call
    channel_list format depends on platform:
    - youtube: @username or UC... or youtube.com/channel/UC...
    - tiktok: @username
    - reels: username
    - vk: owner_id or -group_id
    """
    adapters = _all_adapters([platform], use_apify=use_apify, max_results=max_results)
    if not adapters:
        return []

    start = time.monotonic()

    async def _fetch(a):
        try:
            return await a.fetch_from_sources(channel_list)
        except Exception as e:
            logger.warning("[APIFY] fetch_from_sources failed for %s: %s", getattr(a, "platform", "?"), e)
            return []

    results = await asyncio.gather(*[_fetch(a) for a in adapters])
    flat = [v for sub in results for v in sub]
    videos = normalize_videos(flat)
    videos = deduplicate(videos)
    if ingestion_settings.DEBUG:
        elapsed = time.monotonic() - start
        logger.info(f"fetch_from_sources [{platform}]: {len(videos)} in {elapsed:.2f}s")
    return videos
