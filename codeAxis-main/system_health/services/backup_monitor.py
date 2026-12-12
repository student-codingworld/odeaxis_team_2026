"""Backup system health from existing backup_management records.

Read-only integration: metadata, transfers, alerts and verification state
are read from the existing models. No backup is created, deleted, restored
or synchronized by this monitor, and no checksum of large files is
computed here (checksum verification is an explicit diagnostic action).
"""
from __future__ import annotations

import time
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db.models import Count, Max, Sum
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .constants import BACKUPS
from .outcome import CheckOutcome

# A daily backup older than this is considered overdue.
BACKUP_OVERDUE_AFTER = timedelta(hours=26)


def _local_backup_summary() -> dict:
    """Summary of the legacy (Phase 14 / core) backup system, if enabled."""
    if not getattr(settings, "BACKUP_ENABLED", False):
        return {"enabled": False}
    from core.models import BackupRecord

    last_success = (
        BackupRecord.objects.filter(status=BackupRecord.Status.SUCCESS)
        .order_by("-finished_at")
        .first()
    )
    last_failure = (
        BackupRecord.objects.filter(status=BackupRecord.Status.FAILED)
        .order_by("-finished_at")
        .first()
    )
    return {
        "enabled": True,
        "last_success_at": last_success.finished_at.isoformat() if last_success else None,
        "last_success_filename": last_success.filename if last_success else "",
        "last_failure_at": last_failure.finished_at.isoformat() if last_failure else None,
    }


def check_backups() -> CheckOutcome:
    started = time.monotonic()
    from backup_management.models import (
        BackupAlert,
        BackupRecord,
        BackupRetentionPolicy,
        BackupTransfer,
    )
    from backup_management.services.backup_verification import record_path

    if not settings.CODEAXIS_BACKUP_ENABLED:
        return CheckOutcome(
            service_name=BACKUPS,
            status="NOT_CONFIGURED",
            message=_("Backup management is disabled (CODEAXIS_BACKUP_ENABLED=false)."),
            metrics={"enabled": False},
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    now = timezone.now()
    records = BackupRecord.objects.all()
    status_counts = dict(
        records.values("creation_status").annotate(c=Count("id")).values_list(
            "creation_status", "c"
        )
    )
    completed_qs = records.filter(creation_status=BackupRecord.CreationStatus.COMPLETED)
    failed_qs = records.filter(creation_status=BackupRecord.CreationStatus.FAILED)

    last_completed = completed_qs.order_by("-completed_at").first()
    last_failed = failed_qs.order_by("-completed_at").first()
    recent_failures = failed_qs.filter(completed_at__gte=now - timedelta(hours=24)).count()

    transfers = BackupTransfer.objects.all()
    transfer_counts = dict(
        transfers.values("status").annotate(c=Count("id")).values_list("status", "c")
    )
    open_alerts = BackupAlert.objects.filter(is_resolved=False)
    critical_alerts = open_alerts.filter(severity=BackupAlert.Severity.CRITICAL).count()

    policy = BackupRetentionPolicy.get_solo()

    last_verified_at = records.aggregate(v=Max("last_verified_at"))["v"]

    artifact = {"checked": False}
    if last_completed is not None:
        try:
            path = record_path(last_completed)
            exists = path.exists()
            actual_size = path.stat().st_size if exists else None
            manifest = path.with_name(path.name + ".manifest.json")
            artifact = {
                "checked": True,
                "backup_id": last_completed.backup_id,
                "exists": exists,
                "size_matches": (
                    actual_size == last_completed.final_size
                    if exists and last_completed.final_size
                    else False
                ),
                "actual_size": actual_size,
                "expected_size": last_completed.final_size,
                "manifest_present": manifest.exists(),
                "last_verified_at": (
                    last_completed.last_verified_at.isoformat()
                    if last_completed.last_verified_at
                    else None
                ),
                # Checksums are intentionally NOT recomputed here.
                "checksum_verified_at": (
                    last_completed.last_verified_at.isoformat()
                    if last_completed.last_verified_at
                    else None
                ),
            }
        except Exception as exc:  # noqa: BLE001 - path guard errors etc.
            artifact = {"checked": True, "error": str(exc)[:200]}

    age = None
    if last_completed and last_completed.completed_at:
        age = int((now - last_completed.completed_at).total_seconds())

    metrics = {
        "enabled": True,
        "counts": {
            "queued": status_counts.get(BackupRecord.CreationStatus.QUEUED, 0),
            "running": status_counts.get(BackupRecord.CreationStatus.RUNNING, 0),
            "completed": status_counts.get(BackupRecord.CreationStatus.COMPLETED, 0),
            "failed": status_counts.get(BackupRecord.CreationStatus.FAILED, 0),
        },
        "total_bytes": completed_qs.aggregate(s=Sum("final_size"))["s"] or 0,
        "last_completed_at": (
            last_completed.completed_at.isoformat() if last_completed else None
        ),
        "last_completed_id": last_completed.backup_id if last_completed else None,
        "last_completed_kind": (
            last_completed.get_content_kind_display() if last_completed else None
        ),
        "last_failed_at": last_failed.completed_at.isoformat() if last_failed else None,
        "last_failed_error": (last_failed.failure_reason or "")[:300] if last_failed else "",
        "recent_failures_24h": recent_failures,
        "backup_age_seconds": age,
        "transfers": {
            "pending": transfer_counts.get(BackupTransfer.TransferStatus.PENDING, 0),
            "transferring": transfer_counts.get(
                BackupTransfer.TransferStatus.TRANSFERRING, 0
            ),
            "transferred": transfer_counts.get(
                BackupTransfer.TransferStatus.TRANSFERRED, 0
            ),
            "verified": transfer_counts.get(BackupTransfer.TransferStatus.VERIFIED, 0),
            "failed": transfer_counts.get(BackupTransfer.TransferStatus.FAILED, 0),
        },
        "open_alerts": open_alerts.count(),
        "critical_alerts": critical_alerts,
        "artifact": artifact,
        "last_verified_at": last_verified_at.isoformat() if last_verified_at else None,
        "retention": {
            "enabled": policy.is_enabled,
            "daily_retention_days": policy.daily_retention_days,
            "weekly_retention_weeks": policy.weekly_retention_weeks,
            "monthly_retention_months": policy.monthly_retention_months,
            "last_run_at": policy.last_run_at.isoformat() if policy.last_run_at else None,
        },
        "next_run": _safe_next_run(),
        "legacy": _local_backup_summary(),
    }

    duration = int((time.monotonic() - started) * 1000)

    if recent_failures > 0 or critical_alerts > 0:
        return CheckOutcome(
            service_name=BACKUPS,
            status="CRITICAL",
            message=_(
                "{failures} failed backup(s) in the last 24 hours; {alerts} critical backup alert(s) open."
            ).format(failures=recent_failures, alerts=critical_alerts),
            metrics=metrics,
            duration_ms=duration,
            alert_key="recent_failures",
            alert_title="Backup failures detected",
        )

    if artifact.get("checked") and not artifact.get("error"):
        if not artifact.get("exists"):
            return CheckOutcome(
                service_name=BACKUPS,
                status="CRITICAL",
                message=_("Latest backup artifact is missing from storage.").format(),
                metrics=metrics,
                duration_ms=duration,
                alert_key="artifact_missing",
                alert_title="Backup artifact missing",
            )
        if artifact.get("expected_size") and not artifact.get("size_matches"):
            return CheckOutcome(
                service_name=BACKUPS,
                status="CRITICAL",
                message=_("Latest backup artifact size does not match the recorded checksum metadata."),
                metrics=metrics,
                duration_ms=duration,
                alert_key="artifact_corrupt",
                alert_title="Backup artifact size mismatch",
            )

    if last_completed is None:
        return CheckOutcome(
            service_name=BACKUPS,
            status="WARNING",
            message=_("Backup management is enabled but no backup has completed yet."),
            metrics=metrics,
            duration_ms=duration,
            alert_key="no_backups",
            alert_title="No backups completed",
        )

    problems = []
    if age is not None and age > BACKUP_OVERDUE_AFTER.total_seconds():
        problems.append(
            _("Last backup is {hours} hours old (expected within 26 hours).").format(
                hours=round(age / 3600)
            )
        )
    if metrics["transfers"]["failed"] > 0:
        problems.append(
            _("{count} backup transfer(s) failed.").format(count=metrics["transfers"]["failed"])
        )
    if metrics["open_alerts"] > 0:
        problems.append(
            _("{count} backup alert(s) open.").format(count=metrics["open_alerts"])
        )

    if problems:
        return CheckOutcome(
            service_name=BACKUPS,
            status="WARNING",
            message=" ".join(str(p) for p in problems),
            metrics=metrics,
            duration_ms=duration,
            alert_key="backup_freshness",
            alert_title="Backup system needs attention",
        )

    return CheckOutcome(
        service_name=BACKUPS,
        status="HEALTHY",
        message=_("Latest backup {backup} completed {when} and is present on disk.").format(
            backup=last_completed.backup_id,
            when=timezone.localtime(last_completed.completed_at).strftime("%d %b %Y, %H:%M"),
        ),
        metrics=metrics,
        duration_ms=duration,
    )


def _safe_next_run() -> dict | None:
    try:
        from backup_management.services.backup_scheduler import next_scheduled_run

        return next_scheduled_run()
    except Exception:  # noqa: BLE001 - informational only
        return None
