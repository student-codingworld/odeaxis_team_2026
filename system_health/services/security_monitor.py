"""Security event monitoring built on the existing audit trail.

Aggregates counts from ``audit.models.AuditLog`` only - the audit system
is never duplicated, no new per-request logging is added and no sensitive
payloads are read.
"""
from __future__ import annotations

import time
from datetime import timedelta

from django.db.models import Count
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .constants import SECURITY
from .outcome import CheckOutcome

WINDOW = timedelta(hours=24)
FAILED_LOGIN_THRESHOLD = 10
DENIED_THRESHOLD = 20


def security_summary(*, hours: int = 24) -> dict:
    from audit.models import AuditLog

    now = timezone.now()
    since = now - timedelta(hours=hours)
    qs = AuditLog.objects.filter(timestamp__gte=since)

    def count(**kwargs) -> int:
        return qs.filter(**kwargs).count()

    failed_logins = count(action="LOGIN_FAILED")
    locked_logins = count(action="LOGIN_LOCKED")
    denied = count(result_status=AuditLog.ResultStatus.DENIED)
    failures = count(result_status=AuditLog.ResultStatus.FAILURE)

    recent_critical = list(
        qs.filter(result_status=AuditLog.ResultStatus.FAILURE)
        .order_by("-timestamp")
        .values("action", "entity_type", "timestamp")[:15]
    )

    config_actions = qs.filter(
        action__in=(
            "BACKUP_CONFIG_CHANGED",
            "EMAIL_CONFIG_CHANGED",
            "GDRIVE_AUTH_FAILED",
            "GDRIVE_DISCONNECTED",
        )
    ).count()

    return {
        "window_hours": hours,
        "failed_logins": failed_logins,
        "locked_logins": locked_logins,
        "denied_requests": denied,
        "failed_actions": failures,
        "config_changes": config_actions,
        "recent_failures": [
            {
                "action": row["action"],
                "entity_type": row["entity_type"] or "",
                "at": row["timestamp"].isoformat(),
            }
            for row in recent_critical
        ],
    }


def check_security() -> CheckOutcome:
    started = time.monotonic()
    summary = security_summary(hours=24)

    from ..models import SystemAlert

    open_critical = SystemAlert.objects.filter(
        status__in=[
            SystemAlert.Status.DETECTED,
            SystemAlert.Status.ACTIVE,
            SystemAlert.Status.ACKNOWLEDGED,
        ],
        severity__in=[SystemAlert.Severity.CRITICAL, SystemAlert.Severity.EMERGENCY],
    ).count()

    try:
        from backup_management.models import BackupAlert

        open_backup_critical = BackupAlert.objects.filter(
            is_resolved=False, severity=BackupAlert.Severity.CRITICAL
        ).count()
    except Exception:  # noqa: BLE001 - app present in production, defensive
        open_backup_critical = 0

    metrics = {
        **summary,
        "open_critical_system_alerts": open_critical,
        "open_critical_backup_alerts": open_backup_critical,
    }
    duration = int((time.monotonic() - started) * 1000)

    problems = []
    if summary["failed_logins"] >= FAILED_LOGIN_THRESHOLD:
        problems.append(
            _("{count} failed login attempt(s) in the last {hours} hours.").format(
                count=summary["failed_logins"], hours=24
            )
        )
    if summary["denied_requests"] >= DENIED_THRESHOLD:
        problems.append(
            _("{count} permission-denied event(s) in the last 24 hours.").format(
                count=summary["denied_requests"]
            )
        )
    if open_critical > 0:
        problems.append(_("{count} critical system alert(s) open.").format(count=open_critical))
    if open_backup_critical > 0:
        problems.append(
            _("{count} critical backup alert(s) open.").format(count=open_backup_critical)
        )

    if problems:
        return CheckOutcome(
            service_name=SECURITY,
            status="WARNING",
            message=" ".join(str(p) for p in problems),
            metrics=metrics,
            duration_ms=duration,
            alert_key="security_events",
            alert_title="Security events need attention",
        )

    return CheckOutcome(
        service_name=SECURITY,
        status="HEALTHY",
        message=_(
            "No security anomalies in the last 24 hours ({logins} failed login(s) observed)."
        ).format(logins=summary["failed_logins"]),
        metrics=metrics,
        duration_ms=duration,
    )
