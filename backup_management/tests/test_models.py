"""Model-level tests for Backup & Recovery Management."""
from __future__ import annotations

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import User

from backup_management.models import (
    BackupAlert,
    BackupDestination,
    BackupDeviceCredential,
    BackupRecord,
    BackupRetentionPolicy,
    BackupRestoreJob,
    BackupTransfer,
)


def make_record(**kwargs) -> BackupRecord:
    defaults = {
        "backup_id": kwargs.pop("backup_id", "BKP-TEST-0001"),
        "backup_type": BackupRecord.BackupType.MANUAL,
        "content_kind": BackupRecord.ContentKind.DATABASE,
        "filename": "codeaxis-database-manual-test.dump.enc",
        "storage_path": "codeaxis-database-manual-test.dump.enc",
        "creation_status": BackupRecord.CreationStatus.COMPLETED,
        "final_size": 1024,
        "sha256_encrypted": "a" * 64,
    }
    defaults.update(kwargs)
    return BackupRecord.objects.create(**defaults)


def make_destination(name: str = "Test DR device") -> BackupDestination:
    return BackupDestination.objects.create(name=name, config={"path": "/tmp/x"})


class BackupRecordTests(TestCase):
    def test_create_and_str(self):
        record = make_record()
        self.assertEqual(str(record), f"{record.backup_id} (Manual)")
        self.assertTrue(record.is_usable)

    def test_size_display(self):
        record = make_record(final_size=1536)
        self.assertEqual(record.size_display, "1.5 KB")

    def test_protect_and_unprotect(self):
        record = make_record()
        user = User.objects.create_user(
            username="protuser", email="p@x.com", password="x", role=User.Role.SUPER_ADMINISTRATOR,
        )
        record.mark_protected(reason="audit hold", user=user)
        record.refresh_from_db()
        self.assertTrue(record.is_protected)
        self.assertEqual(record.protected_reason, "audit hold")
        self.assertIsNotNone(record.protected_at)
        record.unprotect()
        record.refresh_from_db()
        self.assertFalse(record.is_protected)
        self.assertEqual(record.protected_reason, "")

    def test_unique_scheduled_period_constraint(self):
        make_record(
            backup_id="BKP-D1",
            backup_type=BackupRecord.BackupType.DAILY,
            schedule_period="2026-11-22",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                make_record(
                    backup_id="BKP-D2",
                    backup_type=BackupRecord.BackupType.DAILY,
                    schedule_period="2026-11-22",
                )

    def test_manual_backups_have_no_schedule_period(self):
        a = make_record(backup_id="BKP-M1", schedule_period="")
        b = make_record(backup_id="BKP-M2", schedule_period="")
        # Two manual backups with blank period are allowed.
        self.assertTrue(BackupRecord.objects.filter(pk__in=[a.pk, b.pk]).exists())

    def test_ordering_newest_first(self):
        old = make_record(backup_id="BKP-OLD")
        BackupRecord.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timezone.timedelta(days=1)
        )
        make_record(backup_id="BKP-NEW")
        self.assertEqual(BackupRecord.objects.first().backup_id, "BKP-NEW")


class DestinationTests(TestCase):
    def test_create_destination(self):
        destination = make_destination("Ubuntu DR")
        self.assertEqual(destination.connection_status, BackupDestination.ConnectionStatus.UNKNOWN)
        self.assertTrue(destination.is_enabled)
        self.assertIsNone(destination.heartbeat_age_seconds())

    def test_unique_name(self):
        make_destination("OnlyOne")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                make_destination("OnlyOne")

    def test_device_credential_one_to_one(self):
        destination = make_destination()
        BackupDeviceCredential.objects.create(
            destination=destination, token_hash="h", token_prefix="abcd1234",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                BackupDeviceCredential.objects.create(
                    destination=destination, token_hash="h2", token_prefix="zzz",
                )

    def test_credential_usability(self):
        destination = make_destination()
        credential = BackupDeviceCredential.objects.create(
            destination=destination, token_hash="h", token_prefix="abcd",
        )
        self.assertTrue(credential.is_usable)
        credential.is_active = False
        credential.revoked_at = timezone.now()
        credential.save()
        credential.refresh_from_db()
        self.assertFalse(credential.is_usable)


class TransferTests(TestCase):
    def test_unique_backup_destination(self):
        backup = make_record()
        destination = make_destination()
        BackupTransfer.objects.create(backup=backup, destination=destination)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                BackupTransfer.objects.create(backup=backup, destination=destination)

    def test_default_status_pending(self):
        transfer = BackupTransfer.objects.create(
            backup=make_record(), destination=make_destination(),
        )
        self.assertEqual(transfer.status, BackupTransfer.TransferStatus.PENDING)
        self.assertEqual(transfer.attempts, 0)

    def test_receipt_nonce_unique(self):
        backup_a = make_record(backup_id="BKP-A")
        backup_b = make_record(backup_id="BKP-B")
        dest_a = make_destination("D1")
        dest_b = make_destination("D2")
        t1 = BackupTransfer.objects.create(backup=backup_a, destination=dest_a)
        t2 = BackupTransfer.objects.create(backup=backup_b, destination=dest_b)
        t1.receipt_nonce = "shared-nonce-value-123"
        t1.save()
        t2.receipt_nonce = "shared-nonce-value-123"
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                t2.save()


class RetentionPolicyTests(TestCase):
    def test_solo_policy_defaults(self):
        policy = BackupRetentionPolicy.get_solo()
        self.assertEqual(policy.daily_retention_days, 7)
        self.assertEqual(policy.weekly_retention_weeks, 4)
        self.assertEqual(policy.monthly_retention_months, 3)
        self.assertTrue(policy.is_enabled)
        # Same row every time.
        self.assertEqual(policy.pk, BackupRetentionPolicy.get_solo().pk)


class AlertAndRestoreTests(TestCase):
    def test_alert_defaults(self):
        alert = BackupAlert.objects.create(
            alert_type=BackupAlert.AlertType.BACKUP_FAILED,
            message="boom",
            dedup_key="k1",
        )
        self.assertFalse(alert.is_resolved)
        self.assertEqual(alert.severity, BackupAlert.Severity.WARNING)

    def test_restore_job_defaults(self):
        backup = make_record()
        user = User.objects.create_user(
            username="restuser", email="r@x.com", password="x",
            role=User.Role.SUPER_ADMINISTRATOR,
        )
        job = BackupRestoreJob.objects.create(
            backup=backup, initiated_by=user,
            target_mode=BackupRestoreJob.TargetMode.RECOVERY_DB,
        )
        self.assertEqual(job.status, BackupRestoreJob.Status.INITIATED)
