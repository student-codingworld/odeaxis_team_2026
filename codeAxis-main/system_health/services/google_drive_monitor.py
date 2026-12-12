"""Google Drive connectivity monitoring (metadata only).

Reads the existing ``GoogleDriveConnection`` / ``BackupDestination`` state
and database-side transfer statistics. No Google API call is made during
ordinary health checks - live pinging is reserved for the explicit
diagnostic action. Tokens and client secrets are never exposed.
"""
from __future__ import annotations

import time

from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .constants import GOOGLE_DRIVE
from .outcome import CheckOutcome


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def _safe_stats(raw: dict) -> dict:
    """Reduce ``drive_stats`` output to JSON-safe primitives.

    ``drive_stats`` is built for template rendering and contains model
    instances; health metrics are persisted as JSON and must not.
    """

    def transfer_ref(transfer) -> dict | None:
        if transfer is None:
            return None
        backup = getattr(transfer, "backup", None)
        return {
            "backup_id": getattr(backup, "backup_id", "") or "",
            "status": getattr(transfer, "status", ""),
            "at": _iso(
                getattr(transfer, "verified_at", None)
                or getattr(transfer, "updated_at", None)
            ),
        }

    return {
        "exists": bool(raw.get("exists")),
        "env_configured": raw.get("env_configured"),
        "enabled": raw.get("enabled"),
        "connected": raw.get("connected"),
        "account_email": raw.get("account_email", "") or "",
        "folder_name": raw.get("folder_name", "") or "",
        "folder_id": raw.get("folder_id", "") or "",
        "pending": raw.get("pending", 0),
        "failed": raw.get("failed", 0),
        "verified": raw.get("verified", 0),
        "uploading": raw.get("uploading", 0),
        "paused_historical": raw.get("paused_historical", 0),
        "connection_status": raw.get("connection_status", "") or "",
        "destination_error": raw.get("destination_error", "") or "",
        "last_error": raw.get("last_error", "") or "",
        "last_test_at": _iso(raw.get("last_test_at")),
        "last_test_ok": raw.get("last_test_ok"),
        "last_test_detail": raw.get("last_test_detail", "") or "",
        "last_success": transfer_ref(raw.get("last_success")),
        "last_failed": transfer_ref(raw.get("last_failed")),
        "recent_count": len(raw.get("recent") or []),
        "upload_after": _iso(raw.get("upload_after")),
        "error": raw.get("error"),
    }


def drive_metadata() -> dict:
    """DB-only Google Drive state (safe to render)."""
    from backup_management.models import BackupDestination, GoogleDriveConnection

    if not settings.GOOGLE_DRIVE_CLIENT_ID:
        return {"env_configured": False}

    destination = BackupDestination.objects.filter(
        destination_type=BackupDestination.DestinationType.GOOGLE_DRIVE
    ).first()
    if destination is None:
        return {"env_configured": True, "destination_registered": False}

    connection = GoogleDriveConnection.objects.filter(destination=destination).first()

    raw_stats: dict = {"exists": False}
    try:
        from backup_management.services.gdrive_service import drive_stats

        raw_stats = drive_stats(destination)
    except Exception:  # noqa: BLE001 - informational only
        raw_stats = {"exists": True, "error": "stats unavailable"}
    stats = _safe_stats(raw_stats)

    return {
        "env_configured": True,
        "destination_registered": True,
        "enabled": destination.is_enabled,
        "connection_status": destination.connection_status,
        "connected": bool(connection and connection.is_connected),
        "has_refresh_token": bool(connection and connection.has_tokens),
        "account_email": (connection.account_email if connection else "") or "",
        "folder_name": (connection.folder_name if connection else "") or "",
        "token_expires_at": (
            connection.token_expires_at.isoformat()
            if connection and connection.token_expires_at
            else None
        ),
        "last_error": (connection.last_error if connection else "") or "",
        "last_test_at": (
            connection.last_test_at.isoformat()
            if connection and connection.last_test_at
            else None
        ),
        "last_test_ok": connection.last_test_ok if connection else None,
        "stats": stats,
        "checked_locally_at": timezone.now().isoformat(),
    }


def check_google_drive() -> CheckOutcome:
    started = time.monotonic()
    metrics = drive_metadata()
    duration = int((time.monotonic() - started) * 1000)

    if not metrics.get("env_configured"):
        return CheckOutcome(
            service_name=GOOGLE_DRIVE,
            status="NOT_CONFIGURED",
            message=_("Google Drive OAuth client is not configured."),
            metrics=metrics,
            duration_ms=duration,
        )

    if not metrics.get("destination_registered"):
        return CheckOutcome(
            service_name=GOOGLE_DRIVE,
            status="NOT_CONFIGURED",
            message=_("Google Drive backup destination is not registered."),
            metrics=metrics,
            duration_ms=duration,
        )

    if not metrics.get("enabled"):
        return CheckOutcome(
            service_name=GOOGLE_DRIVE,
            status="NOT_CONFIGURED",
            message=_("Google Drive destination is registered but disabled."),
            metrics=metrics,
            duration_ms=duration,
        )

    if not metrics.get("connected"):
        return CheckOutcome(
            service_name=GOOGLE_DRIVE,
            status="CRITICAL",
            message=_("Google Drive destination is enabled but the account is not connected."),
            metrics=metrics,
            duration_ms=duration,
            alert_key="connection",
            alert_title="Google Drive not connected",
        )

    if metrics.get("last_error"):
        return CheckOutcome(
            service_name=GOOGLE_DRIVE,
            status="WARNING",
            message=_("Google Drive recorded a recent error: {error}").format(
                error=metrics["last_error"][:200]
            ),
            metrics=metrics,
            duration_ms=duration,
            alert_key="recent_error",
            alert_title="Google Drive recent error",
        )

    stats = metrics.get("stats") or {}
    failed = stats.get("failed") or 0
    if failed:
        return CheckOutcome(
            service_name=GOOGLE_DRIVE,
            status="WARNING",
            message=_("{count} Google Drive transfer(s) failed.").format(count=failed),
            metrics=metrics,
            duration_ms=duration,
            alert_key="transfer_failures",
            alert_title="Google Drive transfer failures",
        )

    return CheckOutcome(
        service_name=GOOGLE_DRIVE,
        status="HEALTHY",
        message=_("Google Drive connected as {email}; {verified} verified copy/copies.").format(
            email=metrics.get("account_email") or "configured account",
            verified=stats.get("verified", 0),
        ),
        metrics=metrics,
        duration_ms=duration,
    )
