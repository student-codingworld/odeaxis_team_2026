"""Report the last successful and last failed backup per kind.

Output contains filenames, timestamps, sizes and scrubbed errors only -
never hosts, tokens or connection details.
"""
import json

from django.core.management.base import BaseCommand

from core.backups import status_report


class Command(BaseCommand):
    help = "Show last successful/failed database and media backup status."

    def add_arguments(self, parser):
        parser.add_argument(
            "--json", action="store_true", dest="as_json", help="Emit JSON."
        )

    def handle(self, *args, **options):
        report = status_report()
        if options["as_json"]:
            self.stdout.write(json.dumps(report, indent=2))
            return
        for kind, info in report.items():
            self.stdout.write(self.style.HTTP_INFO(f"{kind}:"))
            for label, key in (("last success", "last_success"), ("last failure", "last_failed")):
                entry = info[key]
                if entry is None:
                    self.stdout.write(f"  {label}: none on record")
                    continue
                line = (
                    f"  {label}: {entry['filename']} at {entry['finished_at']} "
                    f"({entry['size_display']})"
                )
                if key == "last_failed" and entry.get("error"):
                    line += f"\n    error: {entry['error']}"
                self.stdout.write(line)
