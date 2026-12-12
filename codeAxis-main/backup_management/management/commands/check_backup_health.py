"""Report overall backup system health (exit 1 on critical problems)."""
from __future__ import annotations

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from backup_management.models import (
    BackupAlert,
    BackupDestination,
    BackupRecord,
    BackupRetentionPolicy,
    BackupTransfer,
)
from backup_management.services import destination_service, gdrive_service, transfer_service


class Command(BaseCommand):
    help = (
        "Print a health summary of backups, transfers, destinations and "
        "retention. Exits non-zero when critical issues are found."
    )

    def handle(self, *args, **options):
        issues: list[str] = []
        now = timezone.now()

        completed = BackupRecord.objects.filter(
            creation_status=BackupRecord.CreationStatus.COMPLETED,
        ).count()
        failed = BackupRecord.objects.filter(
            creation_status=BackupRecord.CreationStatus.FAILED,
        ).count()
        queued = BackupRecord.objects.filter(
            creation_status__in=[
                BackupRecord.CreationStatus.QUEUED,
                BackupRecord.CreationStatus.RUNNING,
            ],
        ).count()
        self.stdout.write(
            f"Backups: completed={completed} failed={failed} "
            f"queued_or_running={queued}",
        )
        if failed:
            issues.append(f"{failed} failed backup(s)")

        stale = BackupTransfer.objects.filter(
            status=BackupTransfer.TransferStatus.TRANSFERRING,
            started_at__lt=now - timedelta(hours=1),
        ).count()
        failed_transfers = BackupTransfer.objects.filter(
            status=BackupTransfer.TransferStatus.FAILED,
        ).count()
        self.stdout.write(
            f"Transfers: stuck={stale} failed={failed_transfers}",
        )
        if stale:
            issues.append(f"{stale} stuck transfer(s)")

        fleet = destination_service.fleet_health()
        self.stdout.write(
            f"Destinations: total={fleet['total']} online={fleet['online']} "
            f"offline={fleet['offline']} enabled={fleet['enabled']}",
        )
        gdrive = gdrive_service.dashboard_summary()
        drive_ok = bool(
            gdrive.get("exists") and gdrive.get("enabled") and gdrive.get("connected")
        )
        if gdrive.get("exists"):
            self.stdout.write(
                f"Google Drive: enabled={gdrive.get('enabled')} "
                f"connected={gdrive.get('connected')} "
                f"pending={gdrive.get('pending', 0)} "
                f"failed={gdrive.get('failed', 0)} "
                f"verified={gdrive.get('verified', 0)}"
            )
            if gdrive.get("enabled") and not gdrive.get("connected"):
                issues.append("Google Drive enabled but not connected")
        if fleet["total"] == 0:
            # A configured Google Drive destination is a valid recovery
            # destination on its own (no external agent required).
            if not drive_ok:
                issues.append("no backup destinations registered")
        elif fleet["online"] == 0:
            issues.append("no destination online (heartbeats missing)")

        open_alerts = BackupAlert.objects.filter(is_resolved=False).count()
        critical = BackupAlert.objects.filter(
            is_resolved=False, severity=BackupAlert.Severity.CRITICAL,
        ).count()
        self.stdout.write(
            f"Alerts: open={open_alerts} critical={critical}",
        )
        if critical:
            issues.append(f"{critical} critical alert(s)")

        policy = BackupRetentionPolicy.get_solo()
        self.stdout.write(
            f"Retention: enabled={policy.is_enabled} "
            f"last_run={policy.last_run_at or 'never'}",
        )
        if not policy.is_enabled:
            self.stdout.write(self.style.WARNING(
                "  retention policy disabled - expired copies accumulate",
            ))

        if issues:
            self.stderr.write(
                self.style.ERROR("Health issues: " + "; ".join(issues)),
            )
            raise SystemExit(1)
        self.stdout.write(self.style.SUCCESS("Backup system healthy."))
