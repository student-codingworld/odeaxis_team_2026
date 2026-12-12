"""Unattended, timezone-aware backup scheduler (Phase 14).

Fires daily at ``BACKUP_SCHEDULE_TIME`` in ``BACKUP_TIMEZONE``
(default 02:00 Asia/Kolkata) no matter what timezone the host runs in.
On a UTC production host that is 20:30 UTC of the previous day - the
equivalent fixed schedule required by the spec.

Usage:
    manage.py run_backup_scheduler            # loop until stopped
    manage.py run_backup_scheduler --once     # run both backups now
    manage.py run_backup_scheduler --dry-run  # print the next run and exit

Intended to run under systemd (service + timer), a container command,
or a host cron entry of ``30 20 * * *`` in UTC. See BACKUPS.md.
"""
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core.backups import BackupError, load_config, next_run_after, run_backup


class Command(BaseCommand):
    help = "Run scheduled database/media backups at 02:00 in the backup timezone."

    def add_arguments(self, parser):
        parser.add_argument(
            "--once", action="store_true", help="Run both backups once and exit."
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            dest="dry_run",
            help="Print the next scheduled run (local + UTC) and exit.",
        )

    def _run_both(self) -> int:
        failures = 0
        for kind in ("database", "media"):
            try:
                record = run_backup(kind)
                self.stdout.write(
                    self.style.SUCCESS(
                        f"{kind} backup OK: {record.filename} ({record.size_display})"
                    )
                )
            except BackupError as exc:
                failures += 1
                self.stderr.write(self.style.ERROR(f"{kind} backup FAILED: {exc}"))
        return failures

    def handle(self, *args, **options):
        config = load_config()
        tz = ZoneInfo(config.timezone_name)

        if options["dry_run"]:
            nxt = next_run_after(
                timezone.now(), config.timezone_name, config.schedule_time
            )
            self.stdout.write(
                f"Next backup run: {nxt.isoformat()} "
                f"({nxt.astimezone(ZoneInfo('UTC')).isoformat()} UTC), "
                f"schedule={config.schedule_time} tz={config.timezone_name}, "
                f"enabled={config.enabled}"
            )
            return

        if options["once"]:
            if self._run_both():
                raise CommandError("One or more backups failed.")
            return

        if not config.enabled:
            raise CommandError(
                "BACKUP_ENABLED is false; the scheduler has nothing to run. "
                "Use --once to force a manual run."
            )

        self.stdout.write(
            f"Backup scheduler started: daily {config.schedule_time} "
            f"{config.timezone_name} (host tz={timezone.get_current_timezone()})."
        )
        while True:
            now = timezone.now()
            next_run = next_run_after(
                now, config.timezone_name, config.schedule_time
            )
            delay = (next_run - now).total_seconds()
            self.stdout.write(
                f"Sleeping until {next_run.isoformat()} "
                f"({int(delay)}s); waiting for SIGINT/SIGTERM to stop."
            )
            time.sleep(delay)
            self._run_both()
