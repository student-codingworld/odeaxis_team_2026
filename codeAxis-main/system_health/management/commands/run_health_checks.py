"""Run system health checks from the command line (cron-friendly).

Examples::

    python manage.py run_health_checks
    python manage.py run_health_checks --force
    python manage.py run_health_checks --service database --service email
    python manage.py run_health_checks --force --fail-on-critical

The application does not install cron entries; schedule this command with
host cron or a systemd timer the same way other CodeAxis maintenance
commands are scheduled.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.utils import timezone

from system_health.services.constants import SERVICE_NAMES
from system_health.services.health_aggregator import run_all_checks, run_check


class Command(BaseCommand):
    help = "Run CodeAxis system health checks and store a snapshot."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Ignore per-service freshness intervals and re-run every check.",
        )
        parser.add_argument(
            "--service",
            action="append",
            dest="services",
            metavar="SERVICE",
            help="Run only the named service (repeatable).",
        )
        parser.add_argument(
            "--fail-on-critical",
            action="store_true",
            help="Exit with status 1 when the overall health is critical.",
        )

    def handle(self, *args, **options):
        force = options["force"]
        services = options["services"]
        fail_on_critical = options["fail_on_critical"]

        if services:
            unknown = [s for s in services if s not in SERVICE_NAMES]
            if unknown:
                self.stderr.write(
                    self.style.ERROR(
                        f"Unknown service(s): {', '.join(unknown)}. "
                        f"Valid: {', '.join(SERVICE_NAMES)}"
                    )
                )
                raise SystemExit(2)
            ran_any = False
            for name in services:
                outcome = run_check(name, force=force)
                if outcome is None:
                    continue
                ran_any = True
                self.stdout.write(f"[{outcome.status}] {name}: {outcome.message}")
            if not ran_any:
                self.stdout.write("No checks ran (all fresh or disabled).")
            return

        snapshot, ran = run_all_checks(force=force)
        if not ran and snapshot is None:
            self.stdout.write("Another health check run is in progress; nothing to do.")
            return
        if not ran:
            self.stdout.write(
                "Another health check run is in progress; showing last snapshot."
            )
        if snapshot is None:
            self.stdout.write("No snapshot available.")
            return

        self.stdout.write(
            f"Overall: {snapshot.overall_status} "
            f"(healthy={snapshot.healthy_services}, "
            f"warning={snapshot.warning_services}, "
            f"critical={snapshot.critical_services}, "
            f"unavailable={snapshot.unavailable_services}, "
            f"unknown={snapshot.unknown_services}, "
            f"not_configured={snapshot.not_configured_services}) "
            f"at {timezone.localtime(snapshot.created_at):%Y-%m-%d %H:%M:%S}"
        )

        if fail_on_critical and snapshot.overall_status in ("CRITICAL",):
            raise SystemExit(1)
