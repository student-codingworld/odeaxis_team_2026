"""Verify stored backup files (checksum + structure) and report problems."""
from __future__ import annotations

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import models
from django.utils import timezone

from backup_management.models import BackupRecord
from backup_management.services import backup_verification


class Command(BaseCommand):
    help = (
        "Verify backup files against their recorded SHA-256 checksums and "
        "pg_dump/tar structure. Updates last_verified_at on success."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--backup-id", default="",
            help="Verify a single backup code (e.g. BKP-20261122-0001).",
        )
        parser.add_argument(
            "--only-failed", action="store_true",
            help="Skip backups already verified in the last 24 hours.",
        )

    def handle(self, *args, **options):
        qs = BackupRecord.objects.filter(
            creation_status=BackupRecord.CreationStatus.COMPLETED,
        ).order_by("-created_at")
        if options["backup_id"]:
            qs = BackupRecord.objects.filter(backup_id=options["backup_id"])
        if options["only_failed"]:
            cutoff = timezone.now() - timedelta(hours=24)
            qs = qs.filter(
                models.Q(last_verified_at__isnull=True)
                | models.Q(last_verified_at__lt=cutoff),
            )
        problems_count = 0
        checked = 0
        for record in qs:
            checked += 1
            problems = backup_verification.verify_record(record)
            if problems:
                problems_count += 1
                self.stderr.write(
                    self.style.ERROR(
                        f"{record.backup_id}: " + "; ".join(problems),
                    ),
                )
            else:
                self.stdout.write(
                    self.style.SUCCESS(f"{record.backup_id}: OK"),
                )
        self.stdout.write(
            f"Checked {checked} backup(s); {problems_count} with problems.",
        )
        if problems_count:
            raise SystemExit(1)
