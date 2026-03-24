"""
VK Clips adapter via VK API.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app.adapters.base_adapter import BaseAdapter
from app.config import ingestion_settings
from app.models.video_model import Video

logger = logging.getLogger(__name__)

VK_API_BASE = "https://api.vk.com/method"


class VKAdapter(BaseAdapter):
    """VK Clips ingestion via VK API."""

    platform = "vk"

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._token = ingestion_settings.VK_TOKEN

    async def fetch_trending(self) -> list[Video]:
        """Fetch trending VK Clips (via newsfeed or discover)."""
        return await self._safe_fetch(self._fetch_trending_impl)

    async def _fetch_trending_impl(self) -> list[Video]:
        # VK video.get: popular clips
        params = {
            "access_token": self._token,
            "v": "5.131",
            "count": self.max_results,
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            r = await client.get(f"{VK_API_BASE}/video.get", params=params)
        data = r.json()
        items = self._parse_video_response(data)
        return [v for v in [self._normalize(i) for i in items] if v]

    async def fetch_by_keywords(self, keywords: list[str]) -> list[Video]:
        """Search VK video by query."""
        results: list[Video] = []
        for kw in keywords[:3]:
            batch = await self._safe_fetch(self._search_impl, kw)
            results.extend(batch)
        return results[: self.max_results * 2]

    async def _search_impl(self, query: str) -> list[Video]:
        params = {
            "access_token": self._token,
            "v": "5.131",
            "q": query,
            "count": min(30, self.max_results),
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            r = await client.get(f"{VK_API_BASE}/video.search", params=params)
        data = r.json()
        items = self._parse_video_response(data)
        return [v for v in [self._normalize(i) for i in items] if v]

    async def fetch_from_sources(self, channel_list: list[str]) -> list[Video]:
        """Fetch clips from VK users/groups (owner_id)."""
        results: list[Video] = []
        for owner in channel_list[:10]:
            owner_id = owner.strip()
            batch = await self._safe_fetch(self._fetch_owner_impl, owner_id)
            results.extend(batch)
        return results

    async def _fetch_owner_impl(self, owner_id: str) -> list[Video]:
        oid = owner_id
        if not oid.startswith("-") and not oid.startswith("+"):
            oid = f"-{oid}" if owner_id.isdigit() else owner_id
        params = {
            "access_token": self._token,
            "v": "5.131",
            "owner_id": oid,
            "count": self.max_results,
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            r = await client.get(f"{VK_API_BASE}/video.get", params=params)
        data = r.json()
        items = self._parse_video_response(data)
        return [v for v in [self._normalize(i) for i in items] if v]

    def _parse_video_response(self, data: dict) -> list[dict]:
        err = data.get("error")
        if err:
            raise RuntimeError(f"VK API error: {err.get('error_msg', err)}")
        resp = data.get("response", {})
        items = resp.get("items", [])
        if isinstance(items, list):
            return items
        return []

    def _normalize(self, raw: Any) -> Optional[Video]:
        """Convert VK API video item to Video model."""
        try:
            if not isinstance(raw, dict):
                return None
            d = raw
            video_id = str(d.get("id", ""))
            owner_id = str(d.get("owner_id", ""))
            if not video_id:
                return None

            return Video(
                platform=self.platform,
                video_id=f"{owner_id}_{video_id}",
                url=d.get("player", f"https://vk.com/clip{owner_id}_{video_id}"),
                author_id=owner_id,
                author_name="",
                author_followers=0,
                views=int(d.get("views", 0) or 0),
                likes=int(d.get("likes", {}).get("count", 0) if isinstance(d.get("likes"), dict) else 0),
                comments=int(d.get("comments", 0) or 0),
                shares=0,
                publish_time=self._parse_timestamp(d.get("date")),
                duration=int(d.get("duration", 0) or 0),
                title=(d.get("title", "") or "")[:500],
                description=d.get("description", "") or "",
                hashtags=[],
                sound_id=str(d.get("content_restricted", 0)),
                thumbnail_url=self._get_thumbnail(d),
                raw_payload=d,
            )
        except Exception as e:
            logger.warning(f"[vk] _normalize failed: {e}")
            return None

    @staticmethod
    def _get_thumbnail(d: dict) -> str:
        url = d.get("photo_320") or d.get("photo_130")
        if url:
            return str(url)
        imgs = d.get("image", [])
        if imgs and isinstance(imgs[0], dict) and imgs[0].get("url"):
            return str(imgs[0]["url"])
        return ""

    @staticmethod
    def _parse_timestamp(ts: Optional[int]) -> Optional[datetime]:
        if ts is None:
            return None
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        except (ValueError, OSError):
            return None
