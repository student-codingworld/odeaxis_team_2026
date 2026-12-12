"""Backup alerting with deduplication and notification cooldowns.

Never sends unlimited repeated notifications for the same unresolved
issue: identical ``dedup_key``s reuse the existing open alert and only
re-notify after the cooldown window. Integrates with the existing
CodeAxis notification infrastructure (role-wide super-administrator
notifications) for critical events.
"""
from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from ..models import BackupAlert, BackupDestination, BackupRecord

# Minimum gap between notifications for the same unresolved alert.
NOTIFY_COOLDOWN = timedelta(hours=1)


def raise_alert(
    *,
    alert_type: str,
    message: str,
    severity: str = BackupAlert.Severity.WARNING,
    backup: BackupRecord | None = None,
    destination: BackupDestination | None = None,
    dedup_key: str | None = None,
    notify: bool = False,
) -> BackupAlert:
    """Create or reuse an open alert for this issue."""
    key = dedup_key or f"{alert_type}:{destination.pk if destination else '-'}:{backup.pk if backup else '-'}"
    now = timezone.now()
    alert = (
        BackupAlert.objects.filter(dedup_key=key, is_resolved=False)
        .order_by("-created_at")
        .first()
    )
    if alert is not None:
        # Reuse the open alert; update message/severity but keep history.
        alert.message = message
        alert.severity = severity
        alert.save(update_fields=["message", "severity"])
        created = False
    else:
        alert = BackupAlert.objects.create(
            alert_type=alert_type,
            severity=severity,
            message=message,
            backup=backup,
            destination=destination,
            dedup_key=key,
        )
        created = True

    should_notify = notify and (
        created or alert.last_notified_at is None
        or (now - alert.last_notified_at) >= NOTIFY_COOLDOWN
    )
    if should_notify:
        _send_notification(alert)
        alert.last_notified_at = now
        alert.save(update_fields=["last_notified_at"])
    return alert


def _send_notification(alert: BackupAlert) -> None:
    """Best-effort role-wide notification; failures are logged, never raised."""
    if alert.severity not in (
        BackupAlert.Severity.WARNING,
        BackupAlert.Severity.CRITICAL,
    ):
        return
    try:
        from accounts.models import User
        from notifications.services import emit_workflow_event

        emit_workflow_event(
            "BACKUP_ALERT",
            recipient="",
            subject=f"CodeAxis backup alert: {alert.get_alert_type_display()}",
            message=alert.message,
            notification_role=User.Role.SUPER_ADMINISTRATOR,
            notification_message=f"[{alert.severity}] {alert.message[:200]}",
        )
    except Exception:  # noqa: BLE001 - alerting must never break the pipeline
        import logging

        logging.getLogger("backup_management").warning(
            "Backup alert notification delivery failed", exc_info=True
        )


def resolve_alert(alert: BackupAlert, *, user=None) -> None:
    alert.is_resolved = True
    alert.resolved_at = timezone.now()
    alert.resolved_by = user
    alert.save(update_fields=["is_resolved", "resolved_at", "resolved_by"])


def resolve_by_key(dedup_key: str, *, user=None) -> int:
    """Resolve all open alerts with this key; returns count resolved."""
    alerts = BackupAlert.objects.filter(dedup_key=dedup_key, is_resolved=False)
    count = 0
    for alert in alerts:
        resolve_alert(alert, user=user)
        count += 1
    return count


def open_alerts():
    return BackupAlert.objects.filter(is_resolved=False)
