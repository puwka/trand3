"""
Minimal Supabase client via REST API. No supabase-py (avoids gotrue/httpx conflicts).
Uses only httpx.
"""

from typing import Any
import time

import httpx

from app.config import settings


def _headers() -> dict[str, str]:
    return {
        "apikey": settings.supabase_service_key,
        "Authorization": f"Bearer {settings.supabase_service_key}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }


def _rest(path: str) -> str:
    base = settings.supabase_url.rstrip("/")
    return f"{base}/rest/v1/{path.lstrip('/')}"


def table(name: str) -> "TableClient":
    return TableClient(name)

def _request_with_retries(method: str, url: str, *, headers: dict[str, str], params: dict | None = None, json: Any = None, timeout: int = 30):
    """
    Supabase REST sometimes drops SSL connections (UNEXPECTED_EOF).
    Retry a few times to make reads/writes stable.
    """
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            with httpx.Client(timeout=timeout) as client:
                r = client.request(method, url, headers=headers, params=params, json=json)
                r.raise_for_status()
                return r
        except (httpx.ConnectError, httpx.ReadError, httpx.RemoteProtocolError, httpx.TimeoutException) as e:
            last_exc = e
            # short backoff: 0.2s, 0.5s, 1.0s
            time.sleep(0.2 * (attempt + 1) ** 2)
    raise last_exc if last_exc else RuntimeError("Request failed")


class TableClient:
    def __init__(self, name: str):
        self.name = name
        self.url = _rest(self.name)

    def select(self, columns: str = "*", order: str | None = None, desc: bool = False, **filters) -> list[dict]:
        params: dict[str, Any] = {"select": columns}
        if order:
            params["order"] = f"{order}.{'desc' if desc else 'asc'}"
        for k, v in filters.items():
            params[k] = f"eq.{v}"
        r = _request_with_retries("GET", self.url, headers=_headers(), params=params, timeout=30)
        return r.json() or []

    def insert(self, data: dict | list[dict]) -> list[dict]:
        r = _request_with_retries("POST", self.url, headers=_headers(), json=data, timeout=30)
        return r.json() or []

    def update(self, data: dict, **filters) -> list[dict]:
        params = {k: f"eq.{v}" for k, v in filters.items()}
        r = _request_with_retries("PATCH", self.url, headers=_headers(), params=params, json=data, timeout=30)
        return r.json() or []

    def delete(self, **filters) -> None:
        params = {k: f"eq.{v}" for k, v in filters.items()}
        _request_with_retries("DELETE", self.url, headers=_headers(), params=params, timeout=30)


def storage_upload(bucket: str, path: str, data: bytes, content_type: str) -> str:
    """Upload file to Supabase Storage. Returns public URL."""
    base = settings.supabase_url.rstrip("/")
    url = f"{base}/storage/v1/object/{bucket}/{path}"
    headers = {
        "Authorization": f"Bearer {settings.supabase_service_key}",
        "Content-Type": content_type,
    }
    with httpx.Client(timeout=60) as client:
        r = client.post(url, headers=headers, content=data)
        r.raise_for_status()
    return f"{base}/storage/v1/object/public/{bucket}/{path}"
