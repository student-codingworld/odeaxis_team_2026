"""Synchronize destinations: check heartbeats, flag stale devices,
and ensure enabled destinations have transfer rows for new backups.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand

from backup_management.models import BackupDestination, BackupRecord, BackupTransfer
from backup_management.services import destination_service, gdrive_service, transfer_service


class Command(BaseCommand):
    help = (
        "Refresh destination health and create missing transfer rows so "
        "every completed backup reaches every enabled destination."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run", action="store_true",
            help="Report planned changes without writing them.",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        created = 0
        for record in BackupRecord.objects.filter(
            creation_status=BackupRecord.CreationStatus.COMPLETED,
        ):
            for destination in BackupDestination.objects.filter(is_enabled=True):
                if not BackupTransfer.objects.filter(
                    backup=record, destination=destination,
                ).exists():
                    # Google Drive never back-fills history: only backups
                    # completed after the destination was enabled (its
                    # config["upload_after"] gate) get a transfer row.
                    if destination.destination_type == BackupDestination.DestinationType.GOOGLE_DRIVE:
                        upload_after = gdrive_service.upload_after(destination)
                        if upload_after is None or record.completed_at is None or record.completed_at < upload_after:
                            continue
                    if not dry_run:
                        BackupTransfer.objects.create(
                            backup=record, destination=destination,
                        )
                    created += 1
                    self.stdout.write(
                        f"  transfer {record.backup_id} -> {destination.name}"
                        + (" (dry-run)" if dry_run else ""),
                    )

        stale = destination_service.stale_destinations()
        for destination in stale:
            self.stdout.write(self.style.WARNING(
                f"  stale heartbeat: {destination.name}",
            ))
            if not dry_run:
                # Record error state without inventing a fake timestamp.
                if destination.last_heartbeat is None:
                    destination_service.mark_destination_error(
                        destination, "No heartbeat received yet.",
                    )

        pending = transfer_service.pending_transfers().count()
        self.stdout.write(
            f"Created {created} transfer row(s); pending transfers={pending}; "
            f"stale destinations={len(stale)}.",
        )
