"""
Apify YouTube Shorts adapter.
Uses an Apify actor to scrape YouTube Shorts/videos and normalize to Video model.

NOTE: Actor input/output can differ; normalization is defensive.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

from app.adapters.apify.apify_client import run_actor
from app.adapters.base_adapter import BaseAdapter
from app.config import ingestion_settings
from app.models.video_model import Video

logger = logging.getLogger(__name__)


def _parse_time(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(int(value), tz=timezone.utc)
        s = str(value)
        if s.isdigit():
            return datetime.fromtimestamp(int(s), tz=timezone.utc)
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


class ApifyYouTubeAdapter(BaseAdapter):
    platform = "youtube"

    def _normalize(self, raw: Any) -> Optional[Video]:
        try:
            d = raw if isinstance(raw, dict) else {}
            if not d:
                return None

            video_id = str(d.get("id") or d.get("videoId") or d.get("video_id") or "")
            url = str(
                d.get("shortsURL")
                or d.get("videoURL")
                or d.get("url")
                or d.get("videoUrl")
                or d.get("webpageUrl")
                or d.get("webpage_url")
                or ""
            )
            title = str(d.get("title") or d.get("text") or "")[:500]
            desc = str(d.get("description") or "")
            def _parse_count(raw: Any) -> int:
                if raw is None:
                    return 0
                if isinstance(raw, (int, float)):
                    return int(raw)
                s = str(raw).strip()
                if not s:
                    return 0
                # remove spaces and commas: "345 678" / "345,678"
                s_clean = s.replace(" ", "").replace(",", "")
                try:
                    # handle K/M suffixes: "1.2K", "3.4M"
                    if s_clean[-1].upper() in ("K", "M"):
                        mult = 1_000 if s_clean[-1].upper() == "K" else 1_000_000
                        num = float(s_clean[:-1])
                        return int(num * mult)
                    return int(s_clean)
                except Exception:
                    return 0

            views = _parse_count(d.get("views") or d.get("viewCount") or d.get("view_count"))
            likes = _parse_count(d.get("likes") or d.get("likeCount") or d.get("like_count"))
            comments = _parse_count(d.get("comments") or d.get("commentCount") or d.get("comment_count"))

            # duration may come as seconds (int) or as string "HH:MM:SS"
            dur_raw = (
                d.get("lengthSeconds")
                or d.get("duration")
                or d.get("durationSec")
                or d.get("duration_sec")
                or 0
            )
            if isinstance(dur_raw, str) and ":" in dur_raw:
                try:
                    parts = [int(p) for p in dur_raw.split(":")]
                    if len(parts) == 3:
                        h, m, s = parts
                        duration = h * 3600 + m * 60 + s
                    elif len(parts) == 2:
                        m, s = parts
                        duration = m * 60 + s
                    else:
                        duration = int(parts[0])
                except Exception:
                    duration = 0
            else:
                try:
                    duration = int(dur_raw)
                except Exception:
                    duration = 0

            if not video_id and url:
                # try to infer id from URL
                if "/shorts/" in url:
                    video_id = url.split("/shorts/", 1)[1].split("?", 1)[0].split("/", 1)[0]
                elif "v=" in url:
                    video_id = url.split("v=", 1)[1].split("&", 1)[0]
            if not url and video_id:
                url = f"https://www.youtube.com/shorts/{video_id}"
            if not video_id:
                return None

            return Video(
                platform=self.platform,
                video_id=video_id,
                url=url,
                author_id=str(d.get("channelId") or d.get("authorId") or ""),
                author_name=str(
                    d.get("channelDisplayName")
                    or d.get("channelTitle")
                    or d.get("authorName")
                    or d.get("channelHandle")
                    or ""
                ),
                author_followers=int(d.get("authorFollowers") or 0),
                views=views,
                likes=likes,
                comments=comments,
                shares=0,
                publish_time=_parse_time(
                    d.get("date") or d.get("publishedAt") or d.get("publishTime") or d.get("timestamp")
                ),
                duration=duration,
                title=title,
                description=desc,
                hashtags=[],
                sound_id="",
                thumbnail_url=str(d.get("thumbnailUrl") or d.get("thumbnail") or ""),
                raw_payload=d,
            )
        except Exception as e:
            logger.warning("[apify_youtube] _normalize failed: %s", e)
            return None

    async def fetch_trending(self) -> list[Video]:
        token = ingestion_settings.APIFY_TOKEN
        if not token:
            return []
        actor_id = str(ingestion_settings.APIFY_YOUTUBE_ACTOR or "").strip()
        # ybmeng/youtube-shorts-scraper does not support keyword search input.
        if "ybmeng/youtube-shorts-scraper" in actor_id:
            return []
        run_input = {
            "search": "shorts",
            "resultsLimit": min(30, self.max_results),
        }
        items = await run_actor(
            actor_id,
            run_input,
            token,
            timeout_secs=ingestion_settings.APIFY_TIMEOUT_SECS,
        )
        out: list[Video] = []
        for it in items:
            v = self._normalize(it)
            if v:
                out.append(v)
        return out[: self.max_results]

    async def fetch_by_keywords(self, keywords: list[str]) -> list[Video]:
        token = ingestion_settings.APIFY_TOKEN
        if not token or not keywords:
            return []
        actor_id = str(ingestion_settings.APIFY_YOUTUBE_ACTOR or "").strip()
        # ybmeng/youtube-shorts-scraper does not support keyword search input.
        if "ybmeng/youtube-shorts-scraper" in actor_id:
            return []
        run_input = {
            "search": keywords[0].strip(),
            "resultsLimit": min(50, self.max_results * 2),
        }
        items = await run_actor(
            actor_id,
            run_input,
            token,
            timeout_secs=ingestion_settings.APIFY_TIMEOUT_SECS,
        )
        out: list[Video] = []
        for it in items:
            v = self._normalize(it)
            if v:
                out.append(v)
        return out[: self.max_results * 2]

    async def fetch_from_sources(self, channel_list: list[str]) -> list[Video]:
        token = ingestion_settings.APIFY_TOKEN
        if not token or not channel_list:
            return []
        actor_id = str(ingestion_settings.APIFY_YOUTUBE_ACTOR or "").strip()

        # ybmeng/youtube-shorts-scraper expects channelNames + required fields.
        if "ybmeng/youtube-shorts-scraper" in actor_id:
            channel_names: list[str] = []
            for ident in channel_list[:25]:
                s = str(ident or "").strip()
                if not s:
                    continue
                if s.startswith("http"):
                    # https://www.youtube.com/@handle[/...]
                    if "/@" in s:
                        handle = s.split("/@", 1)[1].split("/", 1)[0].split("?", 1)[0]
                        if handle:
                            channel_names.append(handle)
                            continue
                    # https://www.youtube.com/channel/UCxxxx[/...]
                    if "/channel/" in s:
                        ch_id = s.split("/channel/", 1)[1].split("/", 1)[0].split("?", 1)[0]
                        if ch_id:
                            channel_names.append(ch_id)
                            continue
                    # last resort: keep raw url (some actors accept it)
                    channel_names.append(s)
                else:
                    channel_names.append(s[1:] if s.startswith("@") else s)

            # de-dup preserving order
            seen: set[str] = set()
            channel_names = [x for x in channel_names if x and not (x in seen or seen.add(x))]
            if not channel_names:
                return []

            run_input = {
                "channelNames": channel_names,
                "maxResults": min(2000, max(100, self.max_results * 200)),
                "dateRange": "All Time",
                "sortOrder": "Newest First",
            }
        else:
            # newbs/Youtube-Shorts expects "channel" (array of URLs or @handles), uses /videos page
            channels = []
            for ident in channel_list[:10]:
                s = str(ident or "").strip()
                if not s:
                    continue
                if s.startswith("http"):
                    channels.append(s)
                elif s.startswith("UC"):
                    channels.append(f"https://www.youtube.com/channel/{s}/videos")
                elif s.startswith("@"):
                    channels.append(f"https://www.youtube.com/{s}/videos")
                else:
                    channels.append(f"https://www.youtube.com/@{s}/videos")
            if not channels:
                return []

            run_input = {
                "channel": channels,
                "numberOfResults": min(100, self.max_results * 5),
            }
        # Some actors with opaque IDs (e.g. 65aDXHapxlrOSbbUP) require `channelUrls`,
        # while others expect `channel` or `channelNames`.
        items = await run_actor(
            actor_id,
            run_input,
            token,
            timeout_secs=ingestion_settings.APIFY_TIMEOUT_SECS,
        )
        if not items and "channel" in run_input and isinstance(run_input.get("channel"), list):
            items = await run_actor(
                actor_id,
                {
                    "channelUrls": run_input["channel"],
                    "resultsLimit": min(100, self.max_results * 5),
                },
                token,
                timeout_secs=ingestion_settings.APIFY_TIMEOUT_SECS,
                retries=0,
            )
        if not items and "channel" in run_input and isinstance(run_input.get("channel"), list):
            items = await run_actor(
                actor_id,
                {
                    "channelUrls": [{"url": u} for u in run_input["channel"]],
                    "resultsLimit": min(100, self.max_results * 5),
                },
                token,
                timeout_secs=ingestion_settings.APIFY_TIMEOUT_SECS,
                retries=0,
            )
        out: list[Video] = []
        for it in items:
            v = self._normalize(it)
            if v:
                out.append(v)
        return out[: self.max_results * 5]

