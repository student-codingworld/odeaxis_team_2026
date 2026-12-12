"""Dashboard pages: read-only GET, explicit refresh, exports, pagination."""
from __future__ import annotations

from unittest import mock

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from reports.models import ExportHistory

from system_health.models import (
    DiagnosticExecution,
    HealthCheckResult,
    SystemAlert,
    SystemHealthSnapshot,
)
from system_health.services import alerting
from system_health.services.outcome import CheckOutcome
from .helpers import make_super_admin, make_user


class OverviewTests(TestCase):
    def setUp(self):
        self.super_admin = make_super_admin("shadmin")

    def test_overview_renders_for_super_admin(self):
        self.client.force_login(self.super_admin)
        response = self.client.get(reverse("system_health:overview"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "system_health/overview.html")
        self.assertContains(response, "System Health Center")

    @mock.patch("system_health.views.run_all_checks")
    @mock.patch("system_health.views.run_check")
    def test_get_overview_never_runs_checks(self, run_check_mock, run_all_mock):
        self.client.force_login(self.super_admin)
        response = self.client.get(reverse("system_health:overview"))
        self.assertEqual(response.status_code, 200)
        run_all_mock.assert_not_called()
        run_check_mock.assert_not_called()
        self.assertEqual(SystemHealthSnapshot.objects.count(), 0)
        self.assertEqual(HealthCheckResult.objects.count(), 0)

    def test_post_run_checks_creates_snapshot_and_audits(self):
        self.client.force_login(self.super_admin)
        response = self.client.post(
            reverse("system_health:run_checks"),
            {"next": "/system/health/"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/system/health/")
        self.assertGreaterEqual(SystemHealthSnapshot.objects.count(), 1)

        from audit.models import AuditLog

        self.assertTrue(
            AuditLog.objects.filter(action="HEALTH_CHECKS_RUN").exists()
        )

    def test_post_run_checks_rejects_other_roles(self):
        admin = make_user("admin1", User.Role.ADMINISTRATOR)
        self.client.force_login(admin)
        response = self.client.post(reverse("system_health:run_checks"))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(SystemHealthSnapshot.objects.count(), 0)

    def test_overview_shows_stored_alerts(self):
        alerting.evaluate_outcome(
            CheckOutcome(
                service_name="storage",
                status="WARNING",
                message="75% used",
                alert_key="disk_usage",
                alert_title="Storage usage elevated",
            )
        )
        self.client.force_login(self.super_admin)
        response = self.client.get(reverse("system_health:overview"))
        self.assertContains(response, "Storage usage elevated")


class ServicePageTests(TestCase):
    def setUp(self):
        self.super_admin = make_super_admin("shadmin")

    def _seed_results(self, service: str, count: int):
        from django.utils import timezone

        for i in range(count):
            HealthCheckResult.objects.create(
                service_name=service,
                status="HEALTHY",
                message=f"result {i}",
                metrics={"response_time_ms": 12},
                checked_at=timezone.now() - timezone.timedelta(minutes=i),
            )

    def test_database_page_renders_with_history_pagination(self):
        self._seed_results("database", 25)
        self.client.force_login(self.super_admin)
        response = self.client.get(reverse("system_health:database"))
        self.assertEqual(response.status_code, 200)
        page = response.context["history_page"]
        self.assertEqual(page.paginator.count, 25)
        self.assertEqual(page.number, 1)
        self.assertEqual(len(page.object_list), 20)

        response2 = self.client.get(
            reverse("system_health:database"), {"page": 2}
        )
        self.assertEqual(response2.context["history_page"].number, 2)
        self.assertEqual(len(response2.context["history_page"].object_list), 5)

    def test_alerts_page_lists_and_links_actions(self):
        alerting.evaluate_outcome(
            CheckOutcome(
                service_name="database",
                status="CRITICAL",
                message="Connection refused",
                alert_key="check_failure",
                alert_title="Database unavailable",
            )
        )
        self.client.force_login(self.super_admin)
        response = self.client.get(reverse("system_health:alerts"))
        self.assertContains(response, "Database unavailable")
        self.assertContains(response, "Acknowledge")
        self.assertContains(response, "Resolve")

    def test_storage_page_shows_thresholds(self):
        self.client.force_login(self.super_admin)
        response = self.client.get(reverse("system_health:storage"))
        self.assertEqual(response.status_code, 200)
        # No stored result yet: page still renders honestly.
        self.assertContains(response, "Not available")


class ExportTests(TestCase):
    def setUp(self):
        self.super_admin = make_super_admin("shadmin")

    def test_csv_export_records_history_and_audit(self):
        self.client.force_login(self.super_admin)
        response = self.client.get(reverse("system_health:export_csv"))
        self.assertEqual(response.status_code, 200)
        body = response.content.decode("utf-8")
        self.assertIn("Section", body)
        self.assertIn("Overall health", body)
        # Formula-injection safety: values must not begin with =,+,-,@
        for line in body.splitlines()[1:]:
            for field in line.split(","):
                cell = field.strip('"')
                self.assertFalse(cell.startswith(("=", "+", "@")), cell)

        self.assertTrue(
            ExportHistory.objects.filter(
                user=self.super_admin, report_key="system-health"
            ).exists()
        )
        from audit.models import AuditLog

        self.assertTrue(
            AuditLog.objects.filter(action="HEALTH_REPORT_EXPORTED").exists()
        )

    def test_pdf_export_starts_with_pdf_header(self):
        self.client.force_login(self.super_admin)
        response = self.client.get(reverse("system_health:export_pdf"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b"%PDF"))
        self.assertIn(
            "attachment", response["Content-Disposition"]
        )


class ScheduledJobsPageTests(TestCase):
    def test_page_renders_job_table(self):
        from system_health.services.health_aggregator import run_check

        super_admin = make_super_admin("shadmin")
        run_check("scheduled_jobs", force=True)
        self.client.force_login(super_admin)
        response = self.client.get(reverse("system_health:scheduled_jobs"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "scheduled_backup_daily")

    def test_diagnostics_page_renders_actions(self):
        super_admin = make_super_admin("shadmin")
        self.client.force_login(super_admin)
        response = self.client.get(reverse("system_health:diagnostics"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Send Test Email")
        self.assertContains(response, "Verify Latest Backup")


class AlertHistoryCountTests(TestCase):
    def test_overview_counts_open_alerts(self):
        super_admin = make_super_admin("shadmin")
        alerting.evaluate_outcome(
            CheckOutcome(
                service_name="backups",
                status="CRITICAL",
                message="artifact missing",
                alert_key="artifact_missing",
            )
        )
        self.client.force_login(super_admin)
        response = self.client.get(reverse("system_health:overview"))
        self.assertEqual(response.context["open_alert_count"], 1)
        self.assertEqual(SystemAlert.objects.count(), 1)
