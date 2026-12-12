"""Email delivery health from existing configuration and delivery logs.

Reuses the configured Django email backend and the existing
``EmailDeliveryLog`` records. No new delivery mechanism is introduced and
credentials are never read into metrics.
"""
from __future__ import annotations

import socket
import time

from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from notifications.models import EmailDeliveryLog

from .constants import EMAIL
from .outcome import CheckOutcome

_CONNECT_TIMEOUT_SECONDS = 5


def email_configuration() -> dict:
    """Non-secret view of the active email configuration."""
    backend = settings.EMAIL_BACKEND
    is_smtp = "smtp" in backend
    return {
        "backend": backend,
        "is_smtp": is_smtp,
        "host": settings.EMAIL_HOST if is_smtp else "",
        "port": settings.EMAIL_PORT if is_smtp else None,
        "use_tls": bool(settings.EMAIL_USE_TLS),
        "username_configured": bool(getattr(settings, "EMAIL_HOST_USER", "")),
        # Never expose EMAIL_HOST_PASSWORD or DEFAULT_FROM_EMAIL secrets.
        "timeout_seconds": getattr(settings, "EMAIL_TIMEOUT", None),
        "from_email": settings.DEFAULT_FROM_EMAIL,
    }


def delivery_stats(*, hours: int = 24) -> dict:
    """Aggregate existing EmailDeliveryLog rows (no delivery performed)."""
    now = timezone.now()
    window_start = now - timezone.timedelta(hours=hours)
    qs = EmailDeliveryLog.objects.all()
    total = qs.count()
    sent = qs.filter(status=EmailDeliveryLog.Status.SENT).count()
    failed = qs.filter(status=EmailDeliveryLog.Status.FAILED).count()
    pending = qs.filter(
        status__in=[
            EmailDeliveryLog.Status.PENDING,
            EmailDeliveryLog.Status.RETRYING,
        ]
    ).count()
    recent_failed = qs.filter(
        status=EmailDeliveryLog.Status.FAILED, updated_at__gte=window_start
    ).count()

    last_sent = (
        qs.filter(status=EmailDeliveryLog.Status.SENT, sent_at__isnull=False)
        .order_by("-sent_at")
        .values_list("sent_at", flat=True)
        .first()
    )
    last_failed = (
        qs.filter(status=EmailDeliveryLog.Status.FAILED)
        .order_by("-updated_at")
        .values_list("updated_at", flat=True)
        .first()
    )

    terminal = sent + failed
    success_pct = round(sent / terminal * 100, 1) if terminal >= 10 else None

    failure_history = [
        {
            "event": row.event,
            "subject": (row.subject or "")[:120],
            "error": (row.last_error or "")[:300],
            "at": (
                timezone.localtime(row.updated_at).strftime("%d %b %Y, %H:%M")
                if row.updated_at
                else None
            ),
        }
        for row in qs.filter(status=EmailDeliveryLog.Status.FAILED).order_by(
            "-updated_at"
        )[:8]
    ]

    return {
        "total_attempts": total,
        "sent": sent,
        "failed": failed,
        "pending": pending,
        "recent_failed_24h": recent_failed,
        "last_sent_at": last_sent.isoformat() if last_sent else None,
        "last_failed_at": last_failed.isoformat() if last_failed else None,
        "success_pct": success_pct,
        "failure_history": failure_history,
    }


def smtp_reachable(host: str, port: int, timeout: int = _CONNECT_TIMEOUT_SECONDS) -> tuple[bool, str]:
    """TCP reachability probe only - no authentication, no mail is sent."""
    if not host:
        return False, "SMTP host is not configured."
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True, f"TCP connection to {host}:{port} succeeded."
    except OSError as exc:
        return False, f"TCP connection to {host}:{port} failed: {exc}"


def check_email() -> CheckOutcome:
    started = time.monotonic()
    config = email_configuration()
    stats = delivery_stats(hours=24)
    metrics = {**config, **stats}

    if not config["is_smtp"]:
        return CheckOutcome(
            service_name=EMAIL,
            status="HEALTHY",
            message=_(
                "Local email backend active ({backend}); SMTP connectivity is not required."
            ).format(backend=config["backend"]),
            metrics=metrics,
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    if not config["host"]:
        return CheckOutcome(
            service_name=EMAIL,
            status="NOT_CONFIGURED",
            message=_("SMTP backend selected but EMAIL_HOST is not configured."),
            metrics=metrics,
            duration_ms=int((time.monotonic() - started) * 1000),
            alert_key="configuration",
            alert_title="Email SMTP not configured",
        )

    reachable, detail = smtp_reachable(config["host"], config["port"] or 587)
    metrics["smtp_reachable"] = reachable
    metrics["smtp_probe_detail"] = detail

    if not reachable:
        return CheckOutcome(
            service_name=EMAIL,
            status="CRITICAL",
            message=detail,
            metrics=metrics,
            duration_ms=int((time.monotonic() - started) * 1000),
            alert_key="connectivity",
            alert_title="SMTP server unreachable",
        )

    if stats["recent_failed_24h"] > 0:
        return CheckOutcome(
            service_name=EMAIL,
            status="WARNING",
            message=_(
                "SMTP reachable but {count} delivery attempt(s) failed in the last 24 hours."
            ).format(count=stats["recent_failed_24h"]),
            metrics=metrics,
            duration_ms=int((time.monotonic() - started) * 1000),
            alert_key="recent_failures",
            alert_title="Recent email delivery failures",
        )

    return CheckOutcome(
        service_name=EMAIL,
        status="HEALTHY",
        message=_("SMTP reachable; {sent} delivered, {failed} failed overall.").format(
            sent=stats["sent"], failed=stats["failed"]
        ),
        metrics=metrics,
        duration_ms=int((time.monotonic() - started) * 1000),
    )
