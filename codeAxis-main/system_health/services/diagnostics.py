"""Safe, on-demand diagnostic actions for the System Health Center.

Every action is read-only (or explicitly non-destructive), bounded, and
recorded as a ``DiagnosticExecution``. Destructive operations - database
reset/repair, backup deletion, restore, storage cleanup, queue purging,
service restarts, arbitrary shell/SQL execution - are intentionally NOT
implemented here.
"""
from __future__ import annotations

import logging
import time
from typing import Callable

from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .constants import MAX_CHECKSUM_VERIFY_BYTES, TEST_EMAIL_COOLDOWN_SECONDS
from ..models import DiagnosticExecution

logger = logging.getLogger(__name__)


class DiagnosticError(RuntimeError):
    """Raised when a diagnostic cannot run (unknown name, cooldown, etc.)."""


def _record_start(name: str, user) -> DiagnosticExecution:
    return DiagnosticExecution.objects.create(
        diagnostic_name=name,
        initiated_by=user,
        status=DiagnosticExecution.Status.RUNNING,
        started_at=timezone.now(),
    )


def _record_finish(
    execution: DiagnosticExecution, *, ok: bool, summary: dict
) -> DiagnosticExecution:
    execution.status = (
        DiagnosticExecution.Status.SUCCESS
        if ok
        else DiagnosticExecution.Status.FAILED
    )
    execution.completed_at = timezone.now()
    execution.result_summary = summary
    execution.save(update_fields=["status", "completed_at", "result_summary"])
    return execution


def run_diagnostic(name: str, *, user, request=None) -> DiagnosticExecution:
    """Execute a named diagnostic and persist its outcome."""
    handler = DIAGNOSTICS.get(name)
    if handler is None:
        raise DiagnosticError(f"Unknown diagnostic: {name}")

    execution = _record_start(name, user)
    started = time.monotonic()
    try:
        summary = handler(user=user, request=request)
        summary.setdefault("duration_ms", int((time.monotonic() - started) * 1000))
        _record_finish(execution, ok=bool(summary.get("ok", True)), summary=summary)
    except DiagnosticError as exc:
        _record_finish(
            execution,
            ok=False,
            summary={"ok": False, "error": str(exc), "duration_ms": int((time.monotonic() - started) * 1000)},
        )
        raise
    except Exception as exc:  # noqa: BLE001 - diagnostics must not crash views
        logger.exception("Diagnostic %s failed", name)
        _record_finish(
            execution,
            ok=False,
            summary={
                "ok": False,
                "error": str(exc)[:500],
                "duration_ms": int((time.monotonic() - started) * 1000),
            },
        )
    return execution


# --- individual diagnostics -------------------------------------------------


def diag_test_database(user=None, request=None) -> dict:
    from . import database_monitor

    outcome = database_monitor.check_database()
    return {
        "ok": outcome.status == "HEALTHY",
        "status": outcome.status,
        "message": outcome.message,
        "metrics": outcome.metrics,
    }


def diag_test_email(user=None, request=None) -> dict:
    from . import email_monitor

    config = email_monitor.email_configuration()
    result: dict = {"ok": True, "config": config}
    if config["is_smtp"]:
        reachable, detail = email_monitor.smtp_reachable(
            config["host"], config["port"] or 587
        )
        result["ok"] = reachable
        result["detail"] = detail
    else:
        result["detail"] = f"Local backend ({config['backend']}); no SMTP connection required."
    return result


def diag_test_google_drive(user=None, request=None) -> dict:
    """Explicit admin action - the only health path allowed to ping Google."""
    from backup_management.models import BackupDestination
    from backup_management.services.gdrive_service import (
        GDriveServiceError,
        test_connection,
    )

    destination = BackupDestination.objects.filter(
        destination_type=BackupDestination.DestinationType.GOOGLE_DRIVE
    ).first()
    if destination is None:
        return {"ok": False, "detail": "Google Drive destination is not registered."}
    try:
        result = test_connection(destination, request=request, user=user)
        return {"ok": True, "detail": result.get("detail", "Connection OK.")}
    except GDriveServiceError as exc:
        return {"ok": False, "detail": str(exc)}


def diag_check_storage(user=None, request=None) -> dict:
    from . import storage_monitor

    outcome = storage_monitor.check_storage(force_logical=True)
    return {
        "ok": outcome.status in ("HEALTHY", "WARNING"),
        "status": outcome.status,
        "message": outcome.message,
        "metrics": outcome.metrics,
    }


def diag_verify_latest_backup(user=None, request=None) -> dict:
    """Verify the newest completed backup: existence, size, SHA-256, manifest."""
    import hashlib

    from backup_management.models import BackupRecord
    from backup_management.services.backup_verification import record_path

    record = (
        BackupRecord.objects.filter(
            creation_status=BackupRecord.CreationStatus.COMPLETED
        )
        .order_by("-completed_at")
        .first()
    )
    if record is None:
        return {"ok": False, "detail": "No completed backup exists to verify."}

    summary: dict = {"backup_id": record.backup_id, "ok": True, "problems": []}
    try:
        path = record_path(record)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "backup_id": record.backup_id, "detail": str(exc)}

    if not path.exists():
        summary["ok"] = False
        summary["problems"].append("Artifact file is missing from storage.")
        summary["detail"] = "Artifact file is missing from storage."
        return summary

    actual_size = path.stat().st_size
    summary["size_bytes"] = actual_size
    if record.final_size and actual_size != record.final_size:
        summary["ok"] = False
        summary["problems"].append(
            f"Size mismatch: stored {actual_size}, recorded {record.final_size}."
        )

    manifest = path.with_name(path.name + ".manifest.json")
    summary["manifest_present"] = manifest.exists()
    if not manifest.exists():
        summary["problems"].append("Recovery manifest sidecar is missing.")

    if actual_size <= MAX_CHECKSUM_VERIFY_BYTES:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        actual_sha = digest.hexdigest()
        summary["checksum"] = actual_sha
        if record.sha256_encrypted and actual_sha != record.sha256_encrypted.lower():
            summary["ok"] = False
            summary["problems"].append("SHA-256 checksum does not match the recorded value.")
        elif record.sha256_encrypted:
            summary["checksum_match"] = True
    else:
        summary["checksum"] = None
        summary["checksum_skipped"] = (
            f"File larger than {MAX_CHECKSUM_VERIFY_BYTES // (1024 ** 3)} GiB; "
            "size and manifest checks only."
        )

    summary["verified_at"] = record.last_verified_at.isoformat() if record.last_verified_at else None
    if summary["problems"]:
        summary["ok"] = False
        summary["detail"] = " ".join(summary["problems"])
    else:
        summary["detail"] = "Backup artifact exists, size matches and checksum verifies."
    return summary


def diag_check_scheduled_jobs(user=None, request=None) -> dict:
    from . import scheduled_job_monitor

    outcome = scheduled_job_monitor.check_scheduled_jobs()
    jobs = (outcome.metrics or {}).get("jobs", [])
    return {
        "ok": outcome.status in ("HEALTHY", "WARNING"),
        "status": outcome.status,
        "message": outcome.message,
        "jobs": [
            {"name": j["name"], "status": j["status"], "evidence": j.get("evidence", "")}
            for j in jobs
        ],
    }


def diag_run_application(user=None, request=None) -> dict:
    """Aggregate read-only application diagnostics."""
    import os
    import sys

    from django.conf import settings
    from django.db import connection
    from django.utils.translation import gettext_lazy as _

    sections: list[dict] = []

    sections.append(
        {
            "name": "Runtime",
            "checks": [
                {"label": "Python", "value": sys.version.split()[0], "ok": True},
                {"label": "Django", "value": __import__("django").get_version(), "ok": True},
                {"label": "Settings module", "value": os.environ.get("DJANGO_SETTINGS_MODULE", ""), "ok": True},
                {"label": "DEBUG", "value": str(settings.DEBUG), "ok": not settings.DEBUG},
            ],
        }
    )

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        db_ok, db_value = True, f"{connection.vendor} reachable"
    except Exception as exc:  # noqa: BLE001
        db_ok, db_value = False, str(exc)[:200]
    sections.append(
        {
            "name": "Database",
            "checks": [
                {"label": "Engine", "value": connection.settings_dict.get("ENGINE", ""), "ok": True},
                {"label": "Connectivity", "value": db_value, "ok": db_ok},
            ],
        }
    )

    media_root = str(settings.MEDIA_ROOT)
    media_ok = os.path.isdir(media_root) and os.access(media_root, os.W_OK)
    static_ok = os.path.isdir(settings.STATIC_ROOT)
    sections.append(
        {
            "name": "Filesystem",
            "checks": [
                {"label": "MEDIA_ROOT present & writable", "value": media_root, "ok": media_ok},
                {"label": "STATIC_ROOT present", "value": str(settings.STATIC_ROOT), "ok": static_ok},
                {"label": "Email backend", "value": settings.EMAIL_BACKEND, "ok": True},
            ],
        }
    )

    from ..models import SystemAlert

    open_alerts = SystemAlert.objects.filter(
        status__in=[
            SystemAlert.Status.DETECTED,
            SystemAlert.Status.ACTIVE,
            SystemAlert.Status.ACKNOWLEDGED,
        ]
    ).count()
    sections.append(
        {
            "name": "Incidents",
            "checks": [
                {"label": "Open system alerts", "value": str(open_alerts), "ok": open_alerts == 0},
            ],
        }
    )

    ok = all(c["ok"] for section in sections for c in section["checks"])
    return {
        "ok": ok,
        "detail": _("Application diagnostics completed.").format(),
        "sections": sections,
    }


def diag_send_test_email(user=None, request=None) -> dict:
    """Send one test email to the acting super administrator.

    Reuses the configured backend, is rate limited by cooldown, logs the
    result and never exposes SMTP credentials.
    """
    from django.core.mail import send_mail

    from audit.services import log_audit

    if user is None or not getattr(user, "email", ""):
        raise DiagnosticError("The acting administrator has no email address configured.")

    last = (
        DiagnosticExecution.objects.filter(
            diagnostic_name="send_test_email",
            status__in=[
                DiagnosticExecution.Status.SUCCESS,
                DiagnosticExecution.Status.FAILED,
            ],
            started_at__gte=timezone.now()
            - timezone.timedelta(seconds=TEST_EMAIL_COOLDOWN_SECONDS),
        )
        .order_by("-started_at")
        .first()
    )
    if last is not None:
        raise DiagnosticError(
            "Test email cooldown active; wait a few minutes before sending another."
        )

    try:
        send_mail(
            subject="CodeAxis System Health - test email",
            message=(
                "This is a test email from the CodeAxis System Health Center.\n\n"
                f"Initiated by: {user.get_full_name() or user.username}\n"
                f"Time: {timezone.localtime().strftime('%d %b %Y, %H:%M:%S %Z')}"
            ),
            from_email=None,
            recipient_list=[user.email],
            fail_silently=False,
        )
    except Exception as exc:  # noqa: BLE001 - report, do not crash
        log_audit(
            action="HEALTH_TEST_EMAIL",
            request=request,
            user=user,
            description="System health test email failed.",
            result_status="FAILURE",
            new_value={"error": str(exc)[:200]},
        )
        return {"ok": False, "detail": f"Test email failed: {str(exc)[:300]}"}

    log_audit(
        action="HEALTH_TEST_EMAIL",
        request=request,
        user=user,
        description="System health test email sent.",
        result_status="SUCCESS",
    )
    return {"ok": True, "detail": f"Test email sent to {user.email}."}


DIAGNOSTICS: dict[str, Callable[..., dict]] = {
    "test_database": diag_test_database,
    "test_email": diag_test_email,
    "test_google_drive": diag_test_google_drive,
    "check_storage": diag_check_storage,
    "verify_latest_backup": diag_verify_latest_backup,
    "check_scheduled_jobs": diag_check_scheduled_jobs,
    "run_application": diag_run_application,
    "send_test_email": diag_send_test_email,
}

DIAGNOSTIC_LABELS = {
    "test_database": "Test Database Connection",
    "test_email": "Test Email Connection",
    "test_google_drive": "Test Google Drive Connection",
    "check_storage": "Check Storage Capacity",
    "verify_latest_backup": "Verify Latest Backup",
    "check_scheduled_jobs": "Check Scheduled Job Status",
    "run_application": "Run Application Diagnostics",
    "send_test_email": "Send Test Email",
}

DIAGNOSTIC_ICONS = {
    "test_database": "bi-database",
    "test_email": "bi-envelope-at",
    "test_google_drive": "bi-cloud-arrow-up",
    "check_storage": "bi-hdd-stack",
    "verify_latest_backup": "bi-patch-check",
    "check_scheduled_jobs": "bi-clock-history",
    "run_application": "bi-clipboard2-pulse",
    "send_test_email": "bi-send",
}
