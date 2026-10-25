"""Verify backup integrity: existence, size, SHA-256 and archive readability."""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.backups import BackupRecord, verify_artifact, verify_record


class Command(BaseCommand):
    help = (
        "Verify a backup: by --record id (full check against the stored "
        "metadata) or by --file path with --kind (archive integrity only)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--record", type=int, help="BackupRecord id to verify.")
        parser.add_argument("--file", type=str, help="Path to a backup artifact.")
        parser.add_argument(
            "--kind",
            choices=["database", "media"],
            help="Backup kind for --file verification.",
        )

    def handle(self, *args, **options):
        if options["record"]:
            try:
                record = BackupRecord.objects.get(pk=options["record"])
            except BackupRecord.DoesNotExist as exc:
                raise CommandError(f"No backup record with id {options['record']}.") from exc
            problems = verify_record(record)
            if problems:
                for problem in problems:
                    self.stderr.write(self.style.ERROR(f"- {problem}"))
                raise CommandError(
                    f"Backup verification FAILED for record {record.pk} ({record.filename})."
                )
            self.stdout.write(
                self.style.SUCCESS(
                    f"Backup OK: {record.filename} ({record.size_display}, "
                    f"sha256={record.sha256[:12]}...)"
                )
            )
            return

        if options["file"]:
            if not options["kind"]:
                raise CommandError("--file requires --kind database|media.")
            path = Path(options["file"])
            problems = list(verify_artifact(path, options["kind"]))
            if problems:
                for problem in problems:
                    self.stderr.write(self.style.ERROR(f"- {problem}"))
                raise CommandError(f"Backup verification FAILED for {path}.")
            from core.backups import sha256_of

            self.stdout.write(
                self.style.SUCCESS(
                    f"Backup OK: {path.name} (sha256={sha256_of(path)})"
                )
            )
            return

        raise CommandError("Provide --record ID or --file PATH (with --kind).")
