"""Create one Django media backup now (tar.gz of MEDIA_ROOT)."""
from django.core.management.base import BaseCommand, CommandError

from core.backups import BackupError, run_backup


class Command(BaseCommand):
    help = "Create a media-files backup (tar.gz of MEDIA_ROOT) and record it."

    def handle(self, *args, **options):
        try:
            record = run_backup("media")
        except BackupError as exc:
            raise CommandError(f"Media backup failed: {exc}") from exc
        self.stdout.write(
            self.style.SUCCESS(
                f"Media backup stored: {record.filename} "
                f"({record.size_display}, destination={record.destination})"
            )
        )
