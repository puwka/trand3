import json
import re
from typing import Any

import httpx
import yt_dlp
from openai import OpenAI

from app.config import settings
from app.services.yt_utils import yt_dlp_cookie_opts


def extract_metadata(video_url: str) -> dict[str, Any]:
    """Extract video metadata using yt-dlp without downloading."""
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": False,
        "skip_download": True,
    }
    ydl_opts.update(yt_dlp_cookie_opts())
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(video_url, download=False)
        if not info:
            raise ValueError(f"Could not extract info from {video_url}")
        return {
            "title": info.get("title", ""),
            "description": info.get("description", "") or "",
            "id": info.get("id", ""),
        }


def analyze_video(
    title: str, description: str, topics: list[dict[str, str]]
) -> dict[str, Any]:
    """
    Send metadata + topics to ChatGPT (NeuroAPI).
    Returns: {is_viral: bool, score: int 1-10, summary: str}
    """
    topics_str = ", ".join(
        f"{t['keyword']}: {t.get('description', '')}" for t in topics
    )
    prompt = f"""Analyze if this video fits the topics: {topics_str}

Video:
Title: {title}
Description: {description[:1000]}

Return ONLY valid JSON in this exact format, no other text:
{{"is_viral": true/false, "score": 1-10, "summary": "brief summary"}}
"""

    verify_ssl = settings.openai_ssl_verify.lower() != "false"
    http_client = httpx.Client(verify=verify_ssl, timeout=60)
    client = OpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.neuroapi_base_url,
        http_client=http_client,
    )
    response = client.chat.completions.create(
        model=settings.neuroapi_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
    )
    content = response.choices[0].message.content.strip()

    # Try to parse JSON from response (handle markdown code blocks)
    match = re.search(r"\{[\s\S]*\}", content)
    if match:
        content = match.group(0)
    data = json.loads(content)

    return {
        "is_viral": bool(data.get("is_viral", False)),
        "score": min(10, max(1, int(data.get("score", 5)))),
        "summary": str(data.get("summary", ""))[:2000],
    }


def average_views_via_neuroapi(views: list[int]) -> int | None:
    """
    Compute average views via NeuroAPI model.
    Returns integer average or None when list is empty.
    """
    clean = [max(0, int(v)) for v in views if v is not None]
    if not clean:
        return None

    prompt = f"""You are given a list of video view counts.
Calculate the arithmetic mean and return ONLY JSON in format:
{{"avg_views": 12345}}

views: {clean}
"""
    verify_ssl = settings.openai_ssl_verify.lower() != "false"
    http_client = httpx.Client(verify=verify_ssl, timeout=60)
    client = OpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.neuroapi_base_url,
        http_client=http_client,
    )
    response = client.chat.completions.create(
        model=settings.neuroapi_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    content = (response.choices[0].message.content or "").strip()
    match = re.search(r"\{[\s\S]*\}", content)
    if match:
        content = match.group(0)
    data = json.loads(content)
    avg = data.get("avg_views")
    if avg is None:
        return int(round(sum(clean) / len(clean)))
    return max(0, int(avg))


def deep_analyze_source_anomaly(snapshot: dict[str, Any]) -> dict[str, Any]:
    """
    Deep AI analysis for an anomalous source snapshot.
    Returns compact structured JSON for UI/reporting.
    """
    title = str(snapshot.get("video_title") or "")
    platform = str(snapshot.get("platform") or "")
    window = str(snapshot.get("anomaly_window") or "")
    ratio = snapshot.get("anomaly_ratio")
    views = snapshot.get("views")
    likes = snapshot.get("likes")
    comments = snapshot.get("comments")
    shares = snapshot.get("shares")

    prompt = f"""Analyze why this short video may be overperforming versus account baseline.
Return ONLY valid JSON:
{{
  "summary": "2-4 sentences",
  "hook": "first impression / hook idea",
  "triggers": ["trigger1", "trigger2", "trigger3"],
  "format_notes": ["note1", "note2"],
  "hypotheses": ["hypothesis1", "hypothesis2"],
  "confidence": 0-100
}}

Data:
- Platform: {platform}
- Title: {title}
- Anomaly window: {window}
- Anomaly ratio: {ratio}
- Views: {views}
- Likes: {likes}
- Comments: {comments}
- Shares: {shares}
"""
    verify_ssl = settings.openai_ssl_verify.lower() != "false"
    http_client = httpx.Client(verify=verify_ssl, timeout=60)
    client = OpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.neuroapi_base_url,
        http_client=http_client,
    )
    response = client.chat.completions.create(
        model=settings.neuroapi_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
    )
    content = (response.choices[0].message.content or "").strip()
    match = re.search(r"\{[\s\S]*\}", content)
    if match:
        content = match.group(0)
    data = json.loads(content)
    return {
        "summary": str(data.get("summary", ""))[:4000],
        "hook": str(data.get("hook", ""))[:1000],
        "triggers": [str(x)[:200] for x in (data.get("triggers") or [])][:10],
        "format_notes": [str(x)[:300] for x in (data.get("format_notes") or [])][:10],
        "hypotheses": [str(x)[:300] for x in (data.get("hypotheses") or [])][:10],
        "confidence": max(0, min(100, int(data.get("confidence", 0) or 0))),
        "raw_json": data,
    }
