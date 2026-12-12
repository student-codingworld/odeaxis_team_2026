"""Reusable audit logging service.

Every privileged action across CodeAxis must record an AuditLog entry through
``log_audit``. The service scrubs sensitive keys (passwords, tokens, OTPs) so
secrets can never end up in the audit trail.
"""
import logging
from typing import Any

from django.http import HttpRequest

from .models import AuditLog

logger = logging.getLogger(__name__)

SENSITIVE_KEY_MARKERS = ("password", "secret", "token", "otp", "passphrase")


def _scrub(value: Any) -> Any:
    """Recursively remove sensitive keys from dicts/lists before storing."""
    if isinstance(value, dict):
        return {
            k: "***redacted***"
            if any(marker in str(k).lower() for marker in SENSITIVE_KEY_MARKERS)
            else _scrub(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    return value


def _client_ip(request: HttpRequest) -> str | None:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip() or None
    return request.META.get("REMOTE_ADDR") or None


def _user_agent(request: HttpRequest) -> str:
    return request.META.get("HTTP_USER_AGENT", "")[:500]


def log_audit(
    *,
    action: str,
    request: HttpRequest | None = None,
    user=None,
    entity=None,
    description: str = "",
    old_value: Any = None,
    new_value: Any = None,
    result_status: str = AuditLog.ResultStatus.SUCCESS,
) -> AuditLog:
    """Create and persist an AuditLog entry.

    ``request`` provides IP address and user agent. ``user`` is the acting
    user; when omitted the request user is used. ``entity`` is any model
    instance being acted upon.
    """
    if user is None and request is not None:
        user = getattr(request, "user", None)
        if user is not None and not getattr(user, "is_authenticated", False):
            user = None

    entity_type = ""
    entity_id = ""
    if entity is not None:
        entity_type = entity._meta.label
        entity_id = str(entity.pk)

    user_role = ""
    if user is not None:
        user_role = getattr(user, "role", "") or ""

    entry = AuditLog.objects.create(
        user=user,
        user_role=user_role,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        description=description[:2000],
        old_value=_scrub(old_value) if old_value is not None else None,
        new_value=_scrub(new_value) if new_value is not None else None,
        ip_address=_client_ip(request) if request is not None else None,
        user_agent=_user_agent(request) if request is not None else "",
        result_status=result_status,
    )
    return entry
