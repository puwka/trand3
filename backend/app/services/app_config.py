from __future__ import annotations

import logging
from typing import Optional

from app.config.viral_config import MIN_VIEWS_THRESHOLD as ENV_MIN_VIEWS_THRESHOLD
from app.database import table

logger = logging.getLogger(__name__)


def get_int(key: str) -> Optional[int]:
    try:
        rows = table("app_config").select(columns="value", key=key)
        if not rows:
            return None
        raw = rows[0].get("value")
        if raw is None:
            return None
        s = str(raw).strip()
        if s == "":
            return None
        return int(s)
    except Exception as e:
        logger.warning("[app_config] get_int failed key=%s: %s", key, e)
        return None


def set_int(key: str, value: int) -> int:
    v = int(value)
    if v < 0:
        v = 0
    payload = {"key": key, "value": str(v)}
    try:
        # Upsert via REST: try update first, else insert
        updated = table("app_config").update({"value": payload["value"]}, key=key)
        if updated:
            return v
        table("app_config").insert(payload)
        return v
    except Exception as e:
        logger.warning("[app_config] set_int failed key=%s: %s", key, e)
        raise


def get_float(key: str) -> Optional[float]:
    try:
        rows = table("app_config").select(columns="value", key=key)
        if not rows:
            return None
        raw = rows[0].get("value")
        if raw is None:
            return None
        s = str(raw).strip()
        if s == "":
            return None
        return float(s)
    except Exception as e:
        logger.warning("[app_config] get_float failed key=%s: %s", key, e)
        return None


def set_float(key: str, value: float) -> float:
    v = float(value)
    if v < 0:
        v = 0.0
    payload = {"key": key, "value": str(v)}
    try:
        updated = table("app_config").update({"value": payload["value"]}, key=key)
        if updated:
            return v
        table("app_config").insert(payload)
        return v
    except Exception as e:
        logger.warning("[app_config] set_float failed key=%s: %s", key, e)
        raise


def get_anomaly_baseline_videos() -> int:
    v = get_int("anomaly_baseline_videos")
    if v is None:
        return 30
    return max(5, min(200, int(v)))


def get_anomaly_multiplier(window_key: str) -> float:
    key = f"anomaly_multiplier_{window_key}"
    v = get_float(key)
    if v is None:
        return 5.0
    return max(1.0, min(100.0, float(v)))


def get_min_views_threshold() -> int:
    """
    Runtime min views threshold.
    Priority: DB app_config(min_views_threshold) -> .env MIN_VIEWS_THRESHOLD.
    """
    db = get_int("min_views_threshold")
    if db is not None:
        return max(0, int(db))
    return int(ENV_MIN_VIEWS_THRESHOLD)

