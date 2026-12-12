"""Create one PostgreSQL backup now (manual or scripted)."""
from django.core.management.base import BaseCommand, CommandError

from core.backups import BackupError, run_backup


class Command(BaseCommand):
    help = "Create a database backup (pg_dump -> gzip) and record the result."

    def handle(self, *args, **options):
        try:
            record = run_backup("database")
        except BackupError as exc:
            raise CommandError(f"Database backup failed: {exc}") from exc
        self.stdout.write(
            self.style.SUCCESS(
                f"Database backup stored: {record.filename} "
                f"({record.size_display}, destination={record.destination})"
            )
        )
