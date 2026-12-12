"""Evaluate retention policy and delete only fully eligible server files."""
from __future__ import annotations

from django.core.management.base import BaseCommand

from backup_management.services import retention_service


class Command(BaseCommand):
    help = (
        "Run the backup retention policy: delete server-side files only "
        "when the full safety gate approves (verified external copy, not "
        "protected, expired, key available). Metadata is always preserved."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run", action="store_true",
            help="Report what would happen without deleting anything.",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        summary = retention_service.run_retention(dry_run=dry_run)
        if summary.get("skipped"):
            self.stdout.write(self.style.WARNING(f"Skipped: {summary['reason']}"))
            return
        prefix = "[dry-run] " if dry_run else ""
        self.stdout.write(
            f"{prefix}deleted={len(summary['deleted'])} "
            f"retained={len(summary['retained'])} "
            f"failed={len(summary['failed'])} "
            f"protected={summary['protected_count']}"
        )
        for entry in summary["retained"]:
            self.stdout.write(f"  kept {entry['backup_id']}: {entry['reason']}")
        for backup_id in summary["deleted"]:
            self.stdout.write(self.style.SUCCESS(f"  deleted {backup_id}"))
        for backup_id in summary["failed"]:
            self.stderr.write(self.style.ERROR(f"  failed {backup_id}"))
