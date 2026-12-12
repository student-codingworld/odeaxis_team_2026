"""Upload completed backups to the optional Google Drive destination.

Scheduled worker entry point (same pattern as the other backup
commands - install via cron or a systemd timer, see DEPLOYMENT.md):

    python manage.py process_google_drive_uploads

Behaviour:

- No-op (single status line) when Google Drive is absent, disabled,
  unconfigured or disconnected - the existing backup system never
  depends on this command.
- Claims due PENDING/FAILED transfers with the existing backoff rules
  and ``CODEAXIS_BACKUP_MAX_RETRIES`` bound; manual retries through the
  dashboard always remain possible.
- Uploads are resumable, streamed from disk in bounded chunks and
  idempotent (never creates duplicate remote files).
- Verification compares file size and Google's ``md5Checksum`` with the
  locally computed MD5; the recorded SHA-256 stays the primary
  integrity reference. ``--deep-verify`` additionally downloads the
  remote copy through a controlled streaming SHA-256 comparison
  (outside any HTTP request cycle).
"""
from __future__ import annotations

from django.core.management.base import BaseCommand

from backup_management.services import gdrive_service


class Command(BaseCommand):
    help = (
        "Process due Google Drive backup uploads (async, resumable, "
        "verified). Safe no-op when the destination is not enabled."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--deep-verify", action="store_true",
            help=(
                "After uploading, download the remote copy and compare its "
                "full SHA-256 with the recorded checksum (slower)."
            ),
        )
        parser.add_argument(
            "--limit", type=int, default=10,
            help="Maximum transfers to process in this run (default 10).",
        )

    def handle(self, *args, **options):
        summary = gdrive_service.process_drive_uploads(
            deep_verify=options["deep_verify"],
            limit=max(1, int(options["limit"])),
        )
        if summary["skipped"]:
            self.stdout.write(f"Skipped: {summary['reason']}")
            return
        line = (
            f"Processed {summary['processed']} transfer(s): "
            f"{summary['verified']} verified, {summary['failed']} failed."
        )
        if summary.get("reclaimed"):
            line += f" Reclaimed {summary['reclaimed']} stalled upload(s)."
        if summary.get("reason"):
            line += f" Stopped early: {summary['reason']}"
        if summary["failed"]:
            self.stdout.write(self.style.WARNING(line))
        else:
            self.stdout.write(self.style.SUCCESS(line))
