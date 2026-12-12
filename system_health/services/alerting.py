"""Alert lifecycle: detection, deduplication, acknowledgement, resolution.

Incidents are fingerprinted so repeated failures of the same check update
one open alert instead of creating duplicates. When a check returns to
healthy the matching incident is resolved automatically. Optional in-app
notifications use the existing Notification model with a cooldown - no
email is sent automatically.
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .constants import ALERT_NOTIFY_COOLDOWN_SECONDS, service_label
from ..models import HealthCheckConfiguration, SystemAlert
from .outcome import CheckOutcome

logger = logging.getLogger(__name__)

_SEVERITY_BY_STATUS = {
    "WARNING": SystemAlert.Severity.WARNING,
    "CRITICAL": SystemAlert.Severity.CRITICAL,
    "UNAVAILABLE": SystemAlert.Severity.CRITICAL,
}


def _fingerprint(outcome: CheckOutcome) -> str:
    from .constants import alert_fingerprint

    return alert_fingerprint(outcome.service_name, outcome.alert_key or outcome.service_name)


def _severity_for(outcome: CheckOutcome) -> str:
    if outcome.alert_severity in SystemAlert.Severity.values:
        return outcome.alert_severity
    return _SEVERITY_BY_STATUS.get(outcome.status, SystemAlert.Severity.WARNING)


def evaluate_outcome(outcome: CheckOutcome) -> SystemAlert | None:
    """Create/update or resolve the incident matching this check outcome.

    Returns the open alert when the check needs attention, else None.
    """
    fingerprint = _fingerprint(outcome)

    if not outcome.needs_attention:
        resolve_open(fingerprint, details=outcome.message)
        return None

    now = timezone.now()
    severity = _severity_for(outcome)
    with transaction.atomic():
        alert = (
            SystemAlert.objects.select_for_update()
            .filter(fingerprint=fingerprint, status__in=[
                SystemAlert.Status.DETECTED,
                SystemAlert.Status.ACTIVE,
                SystemAlert.Status.ACKNOWLEDGED,
            ])
            .first()
        )
        if alert is not None:
            alert.last_detected_at = now
            alert.occurrence_count += 1
            alert.description = outcome.message[:2000]
            if alert.status == SystemAlert.Status.DETECTED:
                alert.status = SystemAlert.Status.ACTIVE
            # Escalate severity if the situation got worse.
            order = list(SystemAlert.Severity.values)
            if severity in order and alert.severity in order:
                if order.index(severity) > order.index(alert.severity):
                    alert.severity = severity
            alert.save(update_fields=[
                "last_detected_at", "occurrence_count", "description",
                "status", "severity", "updated_at",
            ])
            _maybe_notify(alert)
            return alert

        alert = SystemAlert.objects.create(
            fingerprint=fingerprint,
            service_name=outcome.service_name,
            title=outcome.alert_title_or_default[:255],
            description=outcome.message[:2000],
            severity=severity,
            status=SystemAlert.Status.DETECTED,
            first_detected_at=now,
            last_detected_at=now,
        )
        _maybe_notify(alert)
        return alert


def resolve_open(fingerprint: str, *, details: str = "", user=None) -> int:
    """Resolve every open incident with this fingerprint. Returns count."""
    now = timezone.now()
    open_alerts = SystemAlert.objects.filter(
        fingerprint=fingerprint,
        status__in=[
            SystemAlert.Status.DETECTED,
            SystemAlert.Status.ACTIVE,
            SystemAlert.Status.ACKNOWLEDGED,
        ],
    )
    count = 0
    for alert in open_alerts:
        alert.status = SystemAlert.Status.RESOLVED
        alert.resolved_at = now
        alert.resolution_details = (details or _("Check returned to healthy."))[:2000]
        if user is not None and alert.acknowledged_by_id is None:
            alert.acknowledged_by = user
            alert.acknowledged_at = now
        alert.save(update_fields=[
            "status", "resolved_at", "resolution_details",
            "acknowledged_by", "acknowledged_at", "updated_at",
        ])
        count += 1
    return count


def acknowledge(alert: SystemAlert, *, user) -> None:
    if alert.status == SystemAlert.Status.RESOLVED:
        return
    alert.status = SystemAlert.Status.ACKNOWLEDGED
    alert.acknowledged_by = user
    alert.acknowledged_at = timezone.now()
    alert.save(update_fields=[
        "status", "acknowledged_by", "acknowledged_at", "updated_at",
    ])


def resolve_manually(alert: SystemAlert, *, user, details: str = "") -> None:
    alert.status = SystemAlert.Status.RESOLVED
    alert.resolved_at = timezone.now()
    alert.resolution_details = (details or _("Resolved manually by an administrator."))[:2000]
    alert.acknowledged_by = user
    alert.acknowledged_at = alert.acknowledged_at or timezone.now()
    alert.save(update_fields=[
        "status", "resolved_at", "resolution_details",
        "acknowledged_by", "acknowledged_at", "updated_at",
    ])


def _maybe_notify(alert: SystemAlert) -> None:
    """Role-wide in-app notification with cooldown (never an email blast)."""
    config = HealthCheckConfiguration.objects.filter(
        service_name=alert.service_name
    ).first()
    if config is not None and not config.notification_enabled:
        return
    now = timezone.now()
    if alert.last_notified_at and (
        now - alert.last_notified_at
    ).total_seconds() < ALERT_NOTIFY_COOLDOWN_SECONDS:
        return
    try:
        from accounts.models import User
        from notifications.models import Notification

        Notification.objects.create(
            recipient=None,
            recipient_role=User.Role.SUPER_ADMINISTRATOR,
            event="SYSTEM_HEALTH_ALERT",
            title=f"System health: {alert.title}",
            message=f"[{alert.severity}] {alert.description[:400]}",
            link="/system/health/alerts/",
        )
        alert.last_notified_at = now
        alert.save(update_fields=["last_notified_at", "updated_at"])
    except Exception:  # noqa: BLE001 - alerting must never break monitoring
        logger.warning("System health alert notification failed", exc_info=True)
