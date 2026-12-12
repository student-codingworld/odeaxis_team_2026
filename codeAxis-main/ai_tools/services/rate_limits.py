"""Simple cache-backed rate limiting for public upload endpoints.

Uses Django's configured cache (locmem in development). Production
deployments should point CACHES at Redis or similar for multi-process
accuracy. Keys never include resume content.
"""
from __future__ import annotations

from django.conf import settings
from django.core.cache import cache


def client_ip(request) -> str:
    """Best-effort client IP; honours REMOTE_ADDR only (no header spoofing)."""
    return request.META.get("REMOTE_ADDR") or "unknown"


def allow_upload(request, *, bucket: str = "ai_tools_upload") -> bool:
    """Return True if this client is under the configured hourly limit.

    Increments the counter only when allowed so rejected requests do not
    consume quota.
    """
    limit = settings.AI_TOOLS_UPLOAD_RATE_LIMIT
    if limit <= 0:
        return True
    ip = client_ip(request)
    key = f"rate:{bucket}:{ip}"
    current = cache.get(key, 0)
    if current >= limit:
        return False
    if current == 0:
        cache.set(key, 1, timeout=3600)
    else:
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 1, timeout=3600)
    return True
