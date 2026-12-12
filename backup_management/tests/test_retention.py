"""Retention safety tests - the server copy is only deleted when the
full 10-check gate approves. The only-usable-copy rule is absolute.
"""
from __future__ import annotations

import shutil
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from backup_management.models import (
    BackupAlert,
    BackupRecord,
    BackupRetentionPolicy,
    BackupRestoreJob,
    BackupTransfer,
)
from backup_management.services import retention_service

from .test_models import make_destination, make_record


def make_expired_daily(**kwargs) -> BackupRecord:
    """A completed daily backup older than the default 7-day window."""
    record = make_record(
        backup_id=kwargs.pop("backup_id", "BKP-EXP-1"),
        backup_type=BackupRecord.BackupType.DAILY,
        schedule_period="2026-01-01",
        **kwargs,
    )
    BackupRecord.objects.filter(pk=record.pk).update(
        created_at=timezone.now() - timedelta(days=30),
    )
    record.refresh_from_db()
    return record


def add_verified_copy(record: BackupRecord) -> BackupDestination:
    destination = make_destination("Retention DR")
    transfer = BackupTransfer.objects.create(
        backup=record, destination=destination,
        status=BackupTransfer.TransferStatus.VERIFIED,
        checksum_match=True,
        verified_at=timezone.now(),
        transferred_bytes=record.final_size or 0,
        remote_identifier="remote/" + record.filename,
    )
    return transfer.destination


class CanDeleteGateTests(TestCase):
    def test_completed_but_not_expired_retained(self):
        record = make_record()  # manual, never expires
        decision = retention_service.can_delete(record)
        self.assertFalse(decision.deletable)
        self.assertIn("not expired", decision.reason.lower())
        # daily inside the retention window also retained
        fresh_daily = make_record(
            backup_id="BKP-FRESH-D",
            backup_type=BackupRecord.BackupType.DAILY,
            schedule_period="2026-11-22",
        )
        decision_fresh = retention_service.can_delete(fresh_daily)
        self.assertFalse(decision_fresh.deletable)
        self.assertIn("not expired", decision_fresh.reason.lower())

    def test_not_completed_retained(self):
        record = make_record(creation_status=BackupRecord.CreationStatus.FAILED)
        decision = retention_service.can_delete(record)
        self.assertFalse(decision.deletable)
        self.assertIn("not completed", decision.reason.lower())

    def test_protected_never_deleted(self):
        record = make_expired_daily()
        record.mark_protected(reason="legal hold")
        decision = retention_service.can_delete(record)
        self.assertFalse(decision.deletable)
        self.assertIn("protected", decision.reason.lower())

    def test_active_restore_blocks(self):
        record = make_expired_daily()
        add_verified_copy(record)
        user = record  # placeholder
        from accounts.models import User

        superadmin = User.objects.create_user(
            username="ret_user", email="r@x.com", password="x",
            role=User.Role.SUPER_ADMINISTRATOR,
        )
        BackupRestoreJob.objects.create(
            backup=record, initiated_by=superadmin,
            status=BackupRestoreJob.Status.INITIATED,
            target_database="codeaxis_recovery_x",
        )
        decision = retention_service.can_delete(record)
        self.assertFalse(decision.deletable)
        self.assertIn("restore", decision.reason.lower())

    def test_in_flight_transfer_blocks(self):
        record = make_expired_daily()
        add_verified_copy(record)
        # Second transfer currently running.
        dest2 = make_destination("Busy Dest")
        BackupTransfer.objects.create(
            backup=record, destination=dest2,
            status=BackupTransfer.TransferStatus.TRANSFERRING,
        )
        decision = retention_service.can_delete(record)
        self.assertFalse(decision.deletable)
        self.assertIn("transferred", decision.reason.lower())

    def test_no_external_copy_blocks_and_alerts(self):
        """THE ONLY-USABLE-COPY RULE: never delete the server's last copy."""
        record = make_expired_daily()
        decision = retention_service.can_delete(record)
        self.assertFalse(decision.deletable)
        self.assertIn("no verified external", decision.reason.lower())
        self.assertTrue(
            BackupAlert.objects.filter(
                alert_type="RETENTION_BLOCKED", backup=record,
            ).exists()
        )

    def test_unverified_external_copy_blocks(self):
        record = make_expired_daily()
        destination = make_destination("Pending DR")
        BackupTransfer.objects.create(
            backup=record, destination=destination,
            status=BackupTransfer.TransferStatus.PENDING,
        )
        decision = retention_service.can_delete(record)
        self.assertFalse(decision.deletable)

    def test_disabled_destination_blocks(self):
        record = make_expired_daily()
        destination = make_destination("Disabled DR")
        BackupTransfer.objects.create(
            backup=record, destination=destination,
            status=BackupTransfer.TransferStatus.VERIFIED,
            checksum_match=True, verified_at=timezone.now(),
        )
        destination.is_enabled = False
        destination.save(update_fields=["is_enabled"])
        decision = retention_service.can_delete(record)
        self.assertFalse(decision.deletable)

    def test_verified_copy_allows_deletion(self):
        record = make_expired_daily()
        add_verified_copy(record)
        decision = retention_service.can_delete(record)
        self.assertTrue(decision.deletable)

    def test_key_missing_blocks(self):
        record = make_expired_daily(
            encryption_method="aes-256-gcm",
            encryption_key_id="primary",
        )
        add_verified_copy(record)
        with patch(
            "backup_management.services.backup_encryption.load_key",
            side_effect=__import__(
                "backup_management.services.backup_encryption",
                fromlist=["EncryptionError"],
            ).EncryptionError("missing"),
        ):
            decision = retention_service.can_delete(record)
        self.assertFalse(decision.deletable)
        self.assertIn("key", decision.reason.lower())
        self.assertTrue(
            BackupAlert.objects.filter(alert_type="KEY_UNAVAILABLE").exists()
        )


class DeleteBackupFileTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.storage = tempfile.mkdtemp(prefix="bm-ret-")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.storage, ignore_errors=True)

    def _stored_record(self, **kwargs) -> BackupRecord:
        record = make_expired_daily(**kwargs)
        path = Path(self.storage) / record.storage_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"PGDMP-real-bytes")
        BackupRecord.objects.filter(pk=record.pk).update(storage_path=record.storage_path)
        return record

    def test_blocked_deletion_keeps_file(self):
        record = self._stored_record()
        with override_settings(CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage)):
            decision = retention_service.delete_backup_file(record)
        self.assertFalse(decision.deletable)
        self.assertTrue((Path(self.storage) / record.storage_path).is_file())
        # Metadata row preserved.
        record.refresh_from_db()
        self.assertIsNotNone(record.pk)

    def test_eligible_deletion_removes_file_keeps_metadata(self):
        record = self._stored_record()
        add_verified_copy(record)
        with override_settings(CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage)):
            decision = retention_service.delete_backup_file(record)
        self.assertTrue(decision.deletable)
        self.assertFalse((Path(self.storage) / record.storage_path).exists())
        record.refresh_from_db()
        self.assertIsNotNone(record.backup_id)
        self.assertEqual(
            record.creation_status, BackupRecord.CreationStatus.COMPLETED,
        )
        self.assertIn("file_deleted_at", record.metadata)
        # Audit written.
        from audit.models import AuditLog

        self.assertTrue(
            AuditLog.objects.filter(
                action="RETENTION_DELETED", entity_id=str(record.pk),
            ).exists()
        )

    def test_unprotect_never_deletes(self):
        record = self._stored_record()
        add_verified_copy(record)
        record.mark_protected(reason="hold")
        with override_settings(CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage)):
            retention_service.delete_backup_file(record)
        record.unprotect()
        # Unprotect only re-enables future evaluation - no file action here.
        self.assertTrue((Path(self.storage) / record.storage_path).is_file())


class RunRetentionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.storage = tempfile.mkdtemp(prefix="bm-ret2-")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.storage, ignore_errors=True)

    def test_dry_run_never_deletes(self):
        record = make_expired_daily()
        path = Path(self.storage) / record.storage_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"data")
        with override_settings(CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage)):
            summary = retention_service.run_retention(dry_run=True)
        self.assertTrue(summary["dry_run"])
        self.assertTrue(path.is_file())

    def test_run_retention_keeps_only_copy(self):
        record = make_expired_daily()
        path = Path(self.storage) / record.storage_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"data")
        with override_settings(CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage)):
            summary = retention_service.run_retention()
        self.assertIn(record.backup_id, [r["backup_id"] for r in summary["retained"]])
        self.assertTrue(path.is_file())

    def test_disabled_policy_skips(self):
        policy = BackupRetentionPolicy.get_solo()
        policy.is_enabled = False
        policy.save(update_fields=["is_enabled", "updated_at"])
        summary = retention_service.run_retention()
        self.assertTrue(summary["skipped"])


class ProtectUnprotectServiceTests(TestCase):
    def test_protect_service(self):
        from accounts.models import User

        record = make_record()
        user = User.objects.create_user(
            username="p_user", email="p@x.com", password="x",
            role=User.Role.SUPER_ADMINISTRATOR,
        )
        retention_service.protect_backup(record, reason="quarterly audit", user=user)
        record.refresh_from_db()
        self.assertTrue(record.is_protected)
        retention_service.unprotect_backup(record, user=user)
        record.refresh_from_db()
        self.assertFalse(record.is_protected)

    def test_stats_shape(self):
        make_record()
        stats = retention_service.retention_stats()
        for key in ("policy", "completed_count", "expired_count",
                    "blocked_count", "protected_count"):
            self.assertIn(key, stats)
