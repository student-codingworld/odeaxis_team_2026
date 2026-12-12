"""Run one queued backup job (or queue a new ad-hoc backup).

Used by the detached "Backup Now" spawn and by operators:

    python manage.py create_backup --job <uuid>
    python manage.py create_backup --type MANUAL [--media]
    python manage.py create_backup --process-queued

Never prints credentials; failure reasons are scrubbed.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from backup_management.models import BackupRecord
from backup_management.services.backup_service import (
    BackupEngineError,
    process_queued_backups,
    queue_backup,
    run_backup_job,
)


class Command(BaseCommand):
    help = "Create or execute CodeAxis backup_management backup jobs."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--job", help="UUID of an existing queued BackupRecord.")
        parser.add_argument(
            "--type",
            default="MANUAL",
            choices=[c[0] for c in BackupRecord.BackupType.choices],
            help="Backup type when queueing a new job (default MANUAL).",
        )
        parser.add_argument(
            "--media", action="store_true",
            help="Backup application files/media instead of the database.",
        )
        parser.add_argument(
            "--process-queued", action="store_true",
            help="Process up to 10 currently queued jobs.",
        )

    def handle(self, *args, **options):
        if options["process_queued"]:
            records = process_queued_backups()
            self.stdout.write(
                self.style.SUCCESS(f"Processed {len(records)} queued backup(s).")
            )
            return

        if options["job"]:
            record = BackupRecord.objects.filter(pk=options["job"]).first()
            if record is None:
                raise CommandError(f"No backup record with id {options['job']}.")
        else:
            kind = (
                BackupRecord.ContentKind.MEDIA
                if options["media"]
                else BackupRecord.ContentKind.DATABASE
            )
            record = queue_backup(options["type"], kind)

        self.stdout.write(f"Running backup {record.backup_id} ...")
        try:
            record = run_backup_job(record)
        except BackupEngineError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            self.style.SUCCESS(
                f"Backup {record.backup_id} {record.creation_status.lower()} "
                f"({record.size_display})."
            )
        )
