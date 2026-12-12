"""Diagnostics: safe admin actions, cooldowns and audit history."""
from __future__ import annotations

import hashlib
from pathlib import Path
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from audit.models import AuditLog
from backup_management.models import BackupRecord

from system_health.models import DiagnosticExecution
from system_health.services.diagnostics import (
    DiagnosticError,
    diag_send_test_email,
    run_diagnostic,
)
from .helpers import make_super_admin, make_user
from accounts.models import User


class DiagnosticExecutionTests(TestCase):
    def setUp(self):
        self.user = make_super_admin("shadmin")

    def test_test_database_diagnostic_succeeds(self):
        execution = run_diagnostic("test_database", user=self.user)
        self.assertEqual(execution.status, DiagnosticExecution.Status.SUCCESS)
        self.assertTrue(execution.result_summary["ok"])
        self.assertEqual(
            DiagnosticExecution.objects.filter(
                diagnostic_name="test_database"
            ).count(),
            1,
        )

    def test_unknown_diagnostic_raises(self):
        with self.assertRaises(DiagnosticError):
            run_diagnostic("format_disk", user=self.user)

    def test_diagnostic_never_writes_to_application_data(self):
        from backup_management.models import BackupRecord

        records_before = BackupRecord.objects.count()
        run_diagnostic("check_scheduled_jobs", user=self.user)
        self.assertEqual(BackupRecord.objects.count(), records_before)

    def test_run_application_reports_runtime_sections(self):
        execution = run_diagnostic("run_application", user=self.user)
        summary = execution.result_summary
        self.assertIn("sections", summary)
        names = {section["name"] for section in summary["sections"]}
        self.assertTrue(names)

    def test_verify_latest_backup_without_backups(self):
        execution = run_diagnostic("verify_latest_backup", user=self.user)
        summary = execution.result_summary
        self.assertFalse(summary["ok"])
        self.assertIn("No completed backup", summary["detail"])


class VerifyLatestBackupTests(TestCase):
    def setUp(self):
        self.user = make_super_admin("shadmin")
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        from django.test import override_settings

        self.override = override_settings(
            CODEAXIS_BACKUP_STORAGE_PATH=self._tmp.name
        )
        self.override.enable()
        self.addCleanup(self.override.disable)

    def _record(self, content: bytes, sha: str) -> BackupRecord:
        path = Path(self._tmp.name) / "verify.dump"
        path.write_bytes(content)
        path.with_name(path.name + ".manifest.json").write_text("{}")
        return BackupRecord.objects.create(
            backup_id="bk-verify",
            backup_type=BackupRecord.BackupType.DAILY,
            schedule_period="2026-01-01",
            filename="verify.dump",
            storage_path="verify.dump",
            final_size=len(content),
            sha256_encrypted=sha,
            creation_status=BackupRecord.CreationStatus.COMPLETED,
            completed_at="2026-01-01T02:00:00+00:00",
        )

    def test_matching_checksum_verifies(self):
        content = b"artifact-bytes"
        sha = hashlib.sha256(content).hexdigest()
        self._record(content, sha)
        execution = run_diagnostic("verify_latest_backup", user=self.user)
        summary = execution.result_summary
        self.assertTrue(summary["ok"])
        self.assertTrue(summary["checksum_match"])
        self.assertTrue(summary["manifest_present"])

    def test_mismatched_checksum_fails(self):
        content = b"artifact-bytes"
        self._record(content, "0" * 64)
        execution = run_diagnostic("verify_latest_backup", user=self.user)
        summary = execution.result_summary
        self.assertFalse(summary["ok"])
        self.assertTrue(
            any("checksum" in problem.lower() for problem in summary["problems"])
        )

    def test_missing_artifact_fails_fast(self):
        BackupRecord.objects.create(
            backup_id="bk-verify-missing",
            backup_type=BackupRecord.BackupType.DAILY,
            schedule_period="2026-01-02",
            filename="absent.dump",
            storage_path="absent.dump",
            final_size=10,
            creation_status=BackupRecord.CreationStatus.COMPLETED,
            completed_at="2026-01-02T02:00:00+00:00",
        )
        execution = run_diagnostic("verify_latest_backup", user=self.user)
        summary = execution.result_summary
        self.assertFalse(summary["ok"])
        self.assertIn("missing", summary["detail"].lower())


class TestEmailDiagnosticTests(TestCase):
    def setUp(self):
        self.user = make_super_admin("mailer")
        self.user.email = "mailer@example.com"
        self.user.save(update_fields=["email"])

    @mock.patch("django.core.mail.send_mail", return_value=1)
    def test_send_test_email_succeeds_and_audits(self, send_mail):
        summary = diag_send_test_email(user=self.user)
        self.assertTrue(summary["ok"])
        self.assertIn(self.user.email, summary["detail"])
        send_mail.assert_called_once()
        audit = AuditLog.objects.filter(action="HEALTH_TEST_EMAIL").first()
        self.assertIsNotNone(audit)
        self.assertEqual(audit.result_status, AuditLog.ResultStatus.SUCCESS)

    @mock.patch("django.core.mail.send_mail", return_value=1)
    def test_cooldown_blocks_second_send(self, send_mail):
        run_diagnostic("send_test_email", user=self.user)
        with self.assertRaises(DiagnosticError) as ctx:
            run_diagnostic("send_test_email", user=self.user)
        self.assertIn("cooldown", str(ctx.exception).lower())
        send_mail.assert_called_once()

    @mock.patch(
        "django.core.mail.send_mail",
        side_effect=RuntimeError("smtp down"),
    )
    def test_send_failure_is_reported_not_raised(self, _send_mail):
        summary = diag_send_test_email(user=self.user)
        self.assertFalse(summary["ok"])
        self.assertIn("failed", summary["detail"].lower())
        audit = AuditLog.objects.filter(action="HEALTH_TEST_EMAIL").first()
        self.assertEqual(audit.result_status, AuditLog.ResultStatus.FAILURE)


class DiagnosticViewTests(TestCase):
    def setUp(self):
        self.super_admin = make_super_admin("shadmin")
        self.student = make_user("student1", User.Role.STUDENT)

    def test_post_diagnostic_renders_result(self):
        self.client.force_login(self.super_admin)
        response = self.client.post(
            reverse("system_health:run_diagnostic", args=["test_database"]),
            {"next": "/system/health/diagnostics/"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "System Diagnostics")
        self.assertEqual(
            DiagnosticExecution.objects.filter(
                diagnostic_name="test_database"
            ).count(),
            1,
        )

    def test_student_cannot_run_diagnostics(self):
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("system_health:run_diagnostic", args=["test_database"])
        )
        self.assertEqual(response.status_code, 403)

    @mock.patch("django.core.mail.send_mail", return_value=1)
    def test_cooldown_shows_message_and_redirects(self, _send_mail):
        self.client.force_login(self.super_admin)
        url = reverse("system_health:run_diagnostic", args=["send_test_email"])
        first = self.client.post(url, {"next": "/system/health/diagnostics/"})
        self.assertEqual(first.status_code, 200)

        second = self.client.post(url, {"next": "/system/health/diagnostics/"})
        self.assertEqual(second.status_code, 302)
        self.assertIn("/system/health/diagnostics/", second["Location"])

        messages = list(second.wsgi_request._messages)
        self.assertTrue(any("cooldown" in str(m).lower() for m in messages))

    def test_diagnostics_page_shows_history(self):
        run_diagnostic("test_database", user=self.super_admin)
        self.client.force_login(self.super_admin)
        response = self.client.get(reverse("system_health:diagnostics"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "test_database")
