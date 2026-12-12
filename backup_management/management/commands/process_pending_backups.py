"""Process queued backup jobs (scheduled worker entry point).

Install via systemd timer/cron so automatic backups never depend on a
developer running commands manually. Safe to run concurrently: a
database-level lock plus per-job locks prevent duplicate execution.

    python manage.py process_pending_backups
"""
from __future__ import annotations

from django.core.management.base import BaseCommand

from backup_management.services.backup_service import process_queued_backups
from backup_management.services.backup_scheduler import create_due_scheduled_backups


class Command(BaseCommand):
    help = "Queue due scheduled backups and run queued backup_management jobs."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--skip-schedule", action="store_true",
            help="Only run queued jobs; do not evaluate the schedule.",
        )

    def handle(self, *args, **options):
        if not options["skip_schedule"]:
            scheduled = create_due_scheduled_backups()
            if scheduled:
                self.stdout.write(
                    f"Queued {len(scheduled)} scheduled backup(s): "
                    + ", ".join(r.backup_id for r in scheduled)
                )
        records = process_queued_backups()
        failed = [r for r in records if r.creation_status == "FAILED"]
        self.stdout.write(
            self.style.SUCCESS(
                f"Processed {len(records)} job(s), {len(failed)} failed."
            )
        )
