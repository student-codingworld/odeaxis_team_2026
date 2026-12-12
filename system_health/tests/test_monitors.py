"""Monitor unit tests: each health monitor reports honest, safe results."""
from __future__ import annotations

import tempfile
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import timezone

from audit.models import AuditLog
from backup_management.models import BackupRecord
from notifications.models import EmailDeliveryLog

from system_health.models import HealthCheckResult, SystemHealthSnapshot
from system_health.services import (
    background_task_monitor,
    backup_monitor,
    database_monitor,
    email_monitor,
    google_drive_monitor,
    performance_monitor,
    scheduled_job_monitor,
    security_monitor,
    storage_monitor,
)
from system_health.services.constants import (
    BACKUPS,
    DATABASE,
    EMAIL,
    STORAGE,
)
from system_health.services.health_aggregator import run_all_checks, run_check


class DatabaseMonitorTests(TestCase):
    def test_check_database_reports_healthy_against_test_db(self):
        outcome = database_monitor.check_database()
        self.assertEqual(outcome.status, "HEALTHY")
        self.assertGreater(outcome.metrics["db_size_bytes"], 0)
        self.assertGreaterEqual(outcome.metrics["active_connections"], 1)
        version = outcome.metrics["server_version"]
        self.assertTrue(version and version[0].isdigit(), version)
        self.assertEqual(outcome.service_name, DATABASE)

    def test_connection_failure_becomes_unavailable(self):
        broken = mock.MagicMock()
        broken.cursor.side_effect = RuntimeError("connection refused")
        with mock.patch(
            "system_health.services.database_monitor.connection", broken
        ):
            outcome = database_monitor.check_database()
        self.assertEqual(outcome.status, "UNAVAILABLE")
        self.assertIn("connection refused", outcome.message)
        # The error must never contain SQL text or credentials.
        self.assertNotIn("password", outcome.message.lower())


class StorageMonitorTests(TestCase):
    def _disk_usage(self, used_pct: float):
        total = 1000
        used = int(total * used_pct / 100)
        return SimpleNamespace(total=total, used=used, free=total - used)

    def _run_with_usage(self, used_pct: float):
        with mock.patch.object(
            storage_monitor.shutil, "disk_usage",
            side_effect=lambda _p: self._disk_usage(used_pct),
        ):
            return storage_monitor.check_storage(force_logical=True)

    def test_healthy_below_warning_threshold(self):
        outcome = self._run_with_usage(50.0)
        self.assertEqual(outcome.status, "HEALTHY")
        self.assertEqual(outcome.metrics["primary_used_pct"], 50.0)

    def test_warning_threshold(self):
        outcome = self._run_with_usage(75.0)
        self.assertEqual(outcome.status, "WARNING")

    def test_critical_threshold(self):
        outcome = self._run_with_usage(90.0)
        self.assertEqual(outcome.status, "CRITICAL")

    def test_emergency_threshold_escalates_severity(self):
        outcome = self._run_with_usage(97.0)
        self.assertEqual(outcome.status, "CRITICAL")
        self.assertEqual(outcome.alert_severity, "EMERGENCY")

    def test_missing_primary_path_is_unavailable(self):
        missing = Path("/nonexistent-codeaxis-health-test")
        with mock.patch.object(
            storage_monitor, "_paths", return_value={"application": missing}
        ):
            outcome = storage_monitor.check_storage()
        self.assertEqual(outcome.status, "UNAVAILABLE")
        self.assertIn("missing", outcome.message.lower())

    def test_logical_sizes_reused_from_recent_result(self):
        now = timezone.now()
        HealthCheckResult.objects.create(
            service_name=STORAGE,
            status="HEALTHY",
            metrics={
                "logical": {"media_bytes": 42, "media_files": 7, "cached": False},
                "logical_computed_at": now.isoformat(),
            },
            checked_at=now,
        )
        with mock.patch.object(
            storage_monitor.shutil, "disk_usage",
            side_effect=lambda _p: self._disk_usage(10.0),
        ):
            outcome = storage_monitor.check_storage()
        self.assertTrue(outcome.metrics["logical"]["cached"])
        self.assertEqual(outcome.metrics["logical"]["media_bytes"], 42)


class EmailMonitorTests(TestCase):
    def test_local_backend_is_healthy_without_network(self):
        outcome = email_monitor.check_email()
        self.assertEqual(outcome.status, "HEALTHY")
        self.assertIn("Local email backend", str(outcome.message))

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.backend",
        EMAIL_HOST="smtp.example.com",
        EMAIL_PORT=2587,
    )
    def test_smtp_reachable_without_recent_failures_is_healthy(self):
        with mock.patch.object(
            email_monitor, "smtp_reachable", return_value=(True, "TCP ok")
        ):
            outcome = email_monitor.check_email()
        self.assertEqual(outcome.status, "HEALTHY")
        self.assertTrue(outcome.metrics["smtp_reachable"])

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.backend",
        EMAIL_HOST="smtp.example.com",
        EMAIL_PORT=2587,
    )
    def test_smtp_unreachable_is_critical(self):
        with mock.patch.object(
            email_monitor, "smtp_reachable",
            return_value=(False, "TCP connection failed: timeout"),
        ):
            outcome = email_monitor.check_email()
        self.assertEqual(outcome.status, "CRITICAL")
        self.assertEqual(outcome.alert_key, "connectivity")

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.backend",
        EMAIL_HOST="",
        EMAIL_PORT=2587,
    )
    def test_smtp_without_host_is_not_configured(self):
        outcome = email_monitor.check_email()
        self.assertEqual(outcome.status, "NOT_CONFIGURED")

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.backend",
        EMAIL_HOST="smtp.example.com",
        EMAIL_PORT=2587,
    )
    def test_recent_delivery_failures_raise_warning(self):
        EmailDeliveryLog.objects.create(
            event="ENROLLMENT_ACTIVATED",
            recipient="student@example.com",
            subject="Welcome",
            status=EmailDeliveryLog.Status.FAILED,
            attempts=3,
            last_error="SMTP 421",
        )
        with mock.patch.object(
            email_monitor, "smtp_reachable", return_value=(True, "TCP ok")
        ):
            outcome = email_monitor.check_email()
        self.assertEqual(outcome.status, "WARNING")
        self.assertEqual(outcome.metrics["recent_failed_24h"], 1)

    def test_delivery_stats_never_expose_passwords(self):
        metrics = email_monitor.check_email().metrics
        self.assertNotIn("password", " ".join(metrics.keys()).lower())


class BackupMonitorTests(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.override = override_settings(CODEAXIS_BACKUP_STORAGE_PATH=self._tmp.name)
        self.override.enable()
        self.addCleanup(self.override.disable)

    def _completed_record(self, filename: str, content: bytes = b"backup-bytes",
                          **kwargs) -> BackupRecord:
        path = Path(self._tmp.name) / filename
        path.write_bytes(content)
        return BackupRecord.objects.create(
            backup_id=kwargs.pop("backup_id", "bk-test-001"),
            backup_type=kwargs.pop("backup_type", BackupRecord.BackupType.DAILY),
            schedule_period=kwargs.pop("schedule_period", timezone.localdate().isoformat()),
            filename=filename,
            storage_path=filename,
            final_size=len(content),
            creation_status=BackupRecord.CreationStatus.COMPLETED,
            completed_at=kwargs.pop("completed_at", timezone.now()),
            **kwargs,
        )

    def test_no_backups_yet_is_warning(self):
        outcome = backup_monitor.check_backups()
        self.assertEqual(outcome.status, "WARNING")
        self.assertEqual(outcome.alert_key, "no_backups")

    def test_recent_verified_backup_is_healthy(self):
        self._completed_record(
            "daily.dump", last_verified_at=timezone.now()
        )
        outcome = backup_monitor.check_backups()
        self.assertEqual(outcome.status, "HEALTHY")
        self.assertTrue(outcome.metrics["artifact"]["exists"])

    def test_missing_artifact_is_critical(self):
        record = BackupRecord.objects.create(
            backup_id="bk-missing",
            backup_type=BackupRecord.BackupType.DAILY,
            schedule_period=timezone.localdate().isoformat(),
            filename="gone.dump",
            storage_path="gone.dump",
            final_size=10,
            creation_status=BackupRecord.CreationStatus.COMPLETED,
            completed_at=timezone.now(),
        )
        self.assertFalse((Path(self._tmp.name) / record.storage_path).exists())
        outcome = backup_monitor.check_backups()
        self.assertEqual(outcome.status, "CRITICAL")
        self.assertEqual(outcome.alert_key, "artifact_missing")

    def test_recent_failure_is_critical(self):
        BackupRecord.objects.create(
            backup_id="bk-failed",
            backup_type=BackupRecord.BackupType.DAILY,
            filename="failed.dump",
            storage_path="failed.dump",
            creation_status=BackupRecord.CreationStatus.FAILED,
            completed_at=timezone.now(),
            failure_reason="pg_dump exited 1",
        )
        outcome = backup_monitor.check_backups()
        self.assertEqual(outcome.status, "CRITICAL")
        self.assertEqual(outcome.alert_key, "recent_failures")

    @override_settings(CODEAXIS_BACKUP_ENABLED=False)
    def test_disabled_backups_are_not_configured(self):
        outcome = backup_monitor.check_backups()
        self.assertEqual(outcome.status, "NOT_CONFIGURED")

    def test_monitor_never_creates_or_deletes_records(self):
        before = BackupRecord.objects.count()
        backup_monitor.check_backups()
        self.assertEqual(BackupRecord.objects.count(), before)


class GoogleDriveMonitorTests(TestCase):
    @override_settings(GOOGLE_DRIVE_CLIENT_ID="")
    def test_missing_client_id_is_not_configured(self):
        outcome = google_drive_monitor.check_google_drive()
        self.assertEqual(outcome.status, "NOT_CONFIGURED")
        self.assertFalse(outcome.metrics.get("env_configured"))


class ScheduledJobMonitorTests(TestCase):
    def test_daily_job_success_when_record_exists(self):
        from system_health.services.scheduled_job_monitor import (
            _period_daily,
            collect_jobs,
        )

        now = timezone.now()
        BackupRecord.objects.create(
            backup_id="bk-daily",
            backup_type=BackupRecord.BackupType.DAILY,
            schedule_period=_period_daily(now),
            filename="d.dump",
            storage_path="d.dump",
            creation_status=BackupRecord.CreationStatus.COMPLETED,
            completed_at=now,
        )
        jobs = {job["name"]: job for job in collect_jobs(now)}
        self.assertEqual(jobs["scheduled_backup_daily"]["status"], "SUCCESS")

    def test_daily_job_pending_or_missed_without_record_is_time_safe(self):
        from system_health.services.scheduled_job_monitor import collect_jobs

        jobs = {job["name"]: job for job in collect_jobs(timezone.now())}
        self.assertIn(
            jobs["scheduled_backup_daily"]["status"], {"PENDING", "MISSED"}
        )

    def test_stale_queued_backup_marks_worker_failed(self):
        from system_health.services.scheduled_job_monitor import collect_jobs

        record = BackupRecord.objects.create(
            backup_id="bk-stuck",
            backup_type=BackupRecord.BackupType.DAILY,
            filename="s.dump",
            storage_path="s.dump",
            creation_status=BackupRecord.CreationStatus.QUEUED,
        )
        # created_at is auto_now_add; backdate with an explicit UPDATE.
        BackupRecord.objects.filter(pk=record.pk).update(
            created_at=timezone.now() - timedelta(hours=2)
        )
        jobs = {job["name"]: job for job in collect_jobs(timezone.now())}
        self.assertEqual(jobs["process_pending_backups"]["status"], "FAILED")
        self.assertIn("queued for over 30 minutes", jobs["process_pending_backups"]["evidence"])

    def test_retention_never_run_is_unknown(self):
        from system_health.services.scheduled_job_monitor import collect_jobs
        from backup_management.models import BackupRetentionPolicy

        policy = BackupRetentionPolicy.get_solo()
        policy.last_run_at = None
        policy.save(update_fields=["last_run_at"])
        jobs = {job["name"]: job for job in collect_jobs(timezone.now())}
        self.assertEqual(jobs["apply_retention"]["status"], "UNKNOWN")

    def test_check_persists_observations_without_touching_jobs(self):
        outcome = scheduled_job_monitor.check_scheduled_jobs()
        self.assertIn(outcome.status, {"HEALTHY", "WARNING", "UNKNOWN"})
        self.assertTrue(outcome.metrics["jobs"])
        self.assertIn(
            "scheduled_backup_daily",
            {job["name"] for job in outcome.metrics["jobs"]},
        )


class PerformanceMonitorTests(TestCase):
    def test_performance_status_is_honest_about_data(self):
        outcome = performance_monitor.check_performance()
        self.assertIn(outcome.status, {"HEALTHY", "WARNING"})
        self.assertTrue(outcome.metrics["application_available"])
        # Request-level metrics are not instrumented and must stay null.
        self.assertIsNone(outcome.metrics["response_time_ms"])
        self.assertIn("not instrumented", outcome.metrics["notes"])


class BackgroundTaskMonitorTests(TestCase):
    def test_no_queue_framework_reports_not_configured(self):
        outcome = background_task_monitor.check_background_tasks()
        self.assertEqual(outcome.status, "NOT_CONFIGURED")
        self.assertIsNone(outcome.metrics["framework"])


class SecurityMonitorTests(TestCase):
    def test_quiet_period_is_healthy(self):
        outcome = security_monitor.check_security()
        self.assertEqual(outcome.status, "HEALTHY")
        self.assertEqual(outcome.metrics["failed_logins"], 0)

    def test_failed_login_storm_raises_warning(self):
        now = timezone.now()
        for i in range(security_monitor.FAILED_LOGIN_THRESHOLD):
            AuditLog.objects.create(
                action="LOGIN_FAILED",
                user_role="STUDENT",
                description=f"attempt {i}",
                timestamp=now,
                result_status=AuditLog.ResultStatus.FAILURE,
            )
        outcome = security_monitor.check_security()
        self.assertEqual(outcome.status, "WARNING")
        self.assertEqual(
            outcome.metrics["failed_logins"],
            security_monitor.FAILED_LOGIN_THRESHOLD,
        )


class AggregatorTests(TestCase):
    def test_run_single_check_persists_result(self):
        run_check("database", force=True)
        self.assertTrue(
            HealthCheckResult.objects.filter(service_name=DATABASE).exists()
        )

    def test_fresh_result_is_reused_without_new_row(self):
        run_check("security", force=True)
        before = HealthCheckResult.objects.filter(service_name="security").count()
        outcome = run_check("security", force=False)
        after = HealthCheckResult.objects.filter(service_name="security").count()
        self.assertEqual(before, after)
        self.assertIsNotNone(outcome)

    def test_unknown_service_returns_none(self):
        self.assertIsNone(run_check("nope", force=True))

    def test_run_all_checks_builds_snapshot(self):
        snapshot, ran = run_all_checks(force=True)
        self.assertTrue(ran)
        self.assertIsNotNone(snapshot)
        self.assertEqual(SystemHealthSnapshot.objects.count(), 1)
        total = (
            snapshot.healthy_services
            + snapshot.warning_services
            + snapshot.critical_services
            + snapshot.unavailable_services
            + snapshot.unknown_services
            + snapshot.not_configured_services
        )
        self.assertGreater(total, 0)

    def test_concurrent_run_is_skipped_via_cache_lock(self):
        from django.core.cache import cache

        from system_health.services.constants import CHECK_LOCK_KEY

        cache.add(CHECK_LOCK_KEY, timezone.now().isoformat(), 30)
        try:
            snapshot, ran = run_all_checks(force=True)
            self.assertFalse(ran)
        finally:
            cache.delete(CHECK_LOCK_KEY)

    def test_monitor_crash_is_captured_as_unavailable(self):
        with mock.patch(
            "system_health.services.security_monitor.security_summary",
            side_effect=RuntimeError("boom"),
        ):
            outcome = run_check("security", force=True)
        self.assertEqual(outcome.status, "UNAVAILABLE")
        self.assertIn("boom", outcome.message)
