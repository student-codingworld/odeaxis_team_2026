"""Backup engine tests: queueing, execution, scheduling, failures.

Subprocess execution is mocked - tests never shell out to pg_dump or
touch real infrastructure.
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import timezone

from backup_management.models import (
    BackupDestination,
    BackupRecord,
    BackupTransfer,
)
from backup_management.services import backup_service, backup_scheduler
from backup_management.services.backup_service import (
    BackupEngineError,
    process_queued_backups,
    queue_backup,
    run_backup_job,
)


def fake_dump(dest_path: Path, *, timeout_seconds: int) -> dict:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_bytes(b"PGDMP" + b"\x00fake-archive-payload" * 10)
    return {"pg_version": "pg_dump (PostgreSQL) 18.6", "extensions": [], "roles": []}


def empty_dump(dest_path: Path, *, timeout_seconds: int) -> dict:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_bytes(b"")
    return {}


def failing_dump(dest_path: Path, *, timeout_seconds: int) -> dict:
    dest_path.unlink(missing_ok=True)
    raise backup_service.BackupEngineError("pg_dump exited 1: simulated failure")


class BackupEngineBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.storage = tempfile.mkdtemp(prefix="bm-storage-")
        cls.temp = tempfile.mkdtemp(prefix="bm-temp-")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.storage, ignore_errors=True)
        shutil.rmtree(cls.temp, ignore_errors=True)

    def settings_ctx(self):
        return override_settings(
            CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage),
            CODEAXIS_BACKUP_TEMP_PATH=Path(self.temp),
            CODEAXIS_BACKUP_ENCRYPTION_ENABLED=False,
        )


class QueueBackupTests(BackupEngineBase):
    def test_queue_creates_queued_record_with_transfers(self):
        with self.settings_ctx():
            destination = BackupDestination.objects.create(
                name="Q Dest", config={"path": "/tmp/q"},
            )
            record = queue_backup(BackupRecord.BackupType.MANUAL)
            self.assertEqual(record.creation_status, BackupRecord.CreationStatus.QUEUED)
            self.assertTrue(record.backup_id.startswith("BKP-"))
            self.assertIn(".dump", record.filename)
            self.assertEqual(record.compression_method, "pg_dump-custom(zlib)")
            # Transfer rows pre-created for enabled destinations.
            self.assertEqual(record.transfers.count(), 1)
            transfer = record.transfers.first()
            self.assertEqual(transfer.destination, destination)
            self.assertEqual(transfer.status, BackupTransfer.TransferStatus.PENDING)

    def test_queue_disabled_raises(self):
        with override_settings(CODEAXIS_BACKUP_ENABLED=False):
            with self.assertRaises(BackupEngineError):
                queue_backup(BackupRecord.BackupType.MANUAL)

    def test_manual_expiry_none(self):
        with self.settings_ctx():
            record = queue_backup(BackupRecord.BackupType.MANUAL)
            self.assertIsNone(record.expiry)

    def test_daily_expiry_set(self):
        with self.settings_ctx():
            record = queue_backup(BackupRecord.BackupType.DAILY, schedule_period="2026-01-01")
            self.assertIsNotNone(record.expiry)


class RunBackupJobTests(BackupEngineBase):
    def test_successful_database_backup(self):
        with self.settings_ctx():
            record = queue_backup(BackupRecord.BackupType.MANUAL)
            with patch.object(backup_service, "dump_database", side_effect=fake_dump):
                record = run_backup_job(record)
            record.refresh_from_db()
            self.assertEqual(record.creation_status, BackupRecord.CreationStatus.COMPLETED)
            self.assertIsNotNone(record.sha256_encrypted)
            self.assertIsNotNone(record.sha256_archive)
            self.assertGreater(record.final_size, 0)
            self.assertTrue(record.last_verified_at)
            stored = Path(self.storage) / record.storage_path
            self.assertTrue(stored.is_file())
            # Recovery manifest written alongside.
            self.assertTrue(stored.with_name(stored.name + ".manifest.json").is_file())

    def test_failed_dump_marks_failed_and_alerts(self):
        with self.settings_ctx():
            record = queue_backup(BackupRecord.BackupType.MANUAL)
            with patch.object(backup_service, "dump_database", side_effect=failing_dump):
                with self.assertRaises(BackupEngineError):
                    run_backup_job(record)
            record.refresh_from_db()
            self.assertEqual(record.creation_status, BackupRecord.CreationStatus.FAILED)
            self.assertIn("simulated failure", record.failure_reason)
            from backup_management.models import BackupAlert

            self.assertTrue(
                BackupAlert.objects.filter(
                    alert_type=BackupAlert.AlertType.BACKUP_FAILED,
                    backup=record, is_resolved=False,
                ).exists()
            )

    def test_empty_archive_fails(self):
        with self.settings_ctx():
            record = queue_backup(BackupRecord.BackupType.MANUAL)
            with patch.object(backup_service, "dump_database", side_effect=empty_dump):
                with self.assertRaises(BackupEngineError):
                    run_backup_job(record)
            record.refresh_from_db()
            self.assertEqual(record.creation_status, BackupRecord.CreationStatus.FAILED)

    def test_idempotent_rerun_of_completed_job(self):
        with self.settings_ctx():
            record = queue_backup(BackupRecord.BackupType.MANUAL)
            with patch.object(backup_service, "dump_database", side_effect=fake_dump):
                first = run_backup_job(record)
                second = run_backup_job(first)
            self.assertEqual(first.pk, second.pk)
            self.assertEqual(
                BackupRecord.objects.filter(pk=record.pk).count(), 1,
            )

    def test_media_backup(self):
        media_root = tempfile.mkdtemp(prefix="bm-media-")
        try:
            Path(media_root, "hello.txt").write_text("hi")
            with self.settings_ctx(), override_settings(MEDIA_ROOT=Path(media_root)):
                record = queue_backup(
                    BackupRecord.BackupType.MANUAL,
                    BackupRecord.ContentKind.MEDIA,
                )
                record = run_backup_job(record)
            record.refresh_from_db()
            self.assertEqual(record.creation_status, BackupRecord.CreationStatus.COMPLETED)
            self.assertEqual(record.compression_method, "tar.gz")
            self.assertIn(".tar.gz", record.filename)
        finally:
            shutil.rmtree(media_root, ignore_errors=True)

    def test_process_queued_backups(self):
        with self.settings_ctx():
            queue_backup(BackupRecord.BackupType.MANUAL)
            queue_backup(BackupRecord.BackupType.MANUAL)
            with patch.object(backup_service, "dump_database", side_effect=fake_dump):
                done = process_queued_backups()
            self.assertEqual(len(done), 2)
            self.assertEqual(BackupRecord.objects.filter(
                creation_status=BackupRecord.CreationStatus.COMPLETED,
            ).count(), 2)


class SchedulerTests(BackupEngineBase):
    def test_daily_due_once(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        now = datetime(2026, 11, 22, 1, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        due = backup_scheduler.due_backup_types(now)
        types = [t for t, _ in due]
        self.assertIn(BackupRecord.BackupType.DAILY, types)
        # Second evaluation same day: no duplicate (no records created yet,
        # so still due - idempotency is enforced by the unique constraint
        # once a record exists).
        record = queue_backup(
            BackupRecord.BackupType.DAILY, schedule_period="2026-11-22",
        )
        due_again = backup_scheduler.due_backup_types(now)
        self.assertNotIn(
            (BackupRecord.BackupType.DAILY, "2026-11-22"), due_again,
        )
        self.assertEqual(record.schedule_period, "2026-11-22")

    def test_weekly_due_only_on_configured_day(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        monday = datetime(2026, 11, 23, 3, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        tuesday = datetime(2026, 11, 24, 3, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        with override_settings(CODEAXIS_BACKUP_SCHEDULE_WEEKLY_DAY=0):
            self.assertIn(
                BackupRecord.BackupType.WEEKLY,
                [t for t, _ in backup_scheduler.due_backup_types(monday)],
            )
            self.assertNotIn(
                BackupRecord.BackupType.WEEKLY,
                [t for t, _ in backup_scheduler.due_backup_types(tuesday)],
            )

    def test_monthly_due_on_first_day(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        first = datetime(2026, 12, 1, 3, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        second = datetime(2026, 12, 2, 3, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        with override_settings(CODEAXIS_BACKUP_SCHEDULE_MONTHLY_DAY=1):
            self.assertIn(
                BackupRecord.BackupType.MONTHLY,
                [t for t, _ in backup_scheduler.due_backup_types(first)],
            )
            self.assertNotIn(
                BackupRecord.BackupType.MONTHLY,
                [t for t, _ in backup_scheduler.due_backup_types(second)],
            )

    def test_create_due_is_idempotent(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        now = datetime(2026, 11, 22, 1, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        created1 = backup_scheduler.create_due_scheduled_backups(now=now)
        created2 = backup_scheduler.create_due_scheduled_backups(now=now)
        self.assertGreaterEqual(len(created1), 1)
        self.assertEqual(len(created2), 0)

    def test_next_run_info(self):
        info = backup_scheduler.next_scheduled_run()
        self.assertIn("daily", info)
        self.assertEqual(info["timezone"], settings.CODEAXIS_BACKUP_TIMEZONE)


class DiskSpaceTests(TestCase):
    def test_check_disk_space_passes_with_zero_requirement(self):
        backup_service.check_disk_space(0)  # should not raise
