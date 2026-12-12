"""Restoration safeguards: no automatic restore, full confirmation flow,
pre-restoration backup, production typed confirmation.
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from campaigns.tests import make_user

from backup_management.models import BackupRecord, BackupRestoreJob
from backup_management.services import restoration_service

from .test_models import make_record


class EligibilityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.storage = tempfile.mkdtemp(prefix="bm-elig-")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.storage, ignore_errors=True)

    def _materialize(self, record: BackupRecord) -> None:
        import hashlib

        path = Path(self.storage) / record.storage_path
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = b"PGDMP" + b"\x00" * 100
        path.write_bytes(payload)
        BackupRecord.objects.filter(pk=record.pk).update(
            sha256_encrypted=hashlib.sha256(payload).hexdigest(),
            final_size=len(payload),
        )
        record.refresh_from_db()

    def test_completed_backup_eligible(self):
        record = make_record()
        self._materialize(record)
        with override_settings(CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage)):
            result = restoration_service.evaluate_recovery_eligibility(record)
        # Local-only copy still passes eligibility (external is advisory).
        self.assertTrue(result["eligible"])
        names = [c["name"] for c in result["checks"]]
        self.assertIn("generation", names)
        self.assertIn("file", names)
        self.assertIn("checksum", names)
        self.assertIn("encryption_key", names)

    def test_failed_backup_not_eligible(self):
        record = make_record(creation_status=BackupRecord.CreationStatus.FAILED)
        with override_settings(CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage)):
            result = restoration_service.evaluate_recovery_eligibility(record)
        self.assertFalse(result["eligible"])


class InitiateRestoreTests(TestCase):
    def setUp(self):
        self.superadmin = make_user("rs_super", User.Role.SUPER_ADMINISTRATOR)
        self.record = make_record()

    def test_initiate_creates_job(self):
        job = restoration_service.initiate_restore(
            self.record,
            target_mode=BackupRestoreJob.TargetMode.RECOVERY_DB,
            target_database="codeaxis_recovery_test1",
            initiated_by=self.superadmin,
        )
        self.assertEqual(job.status, BackupRestoreJob.Status.INITIATED)
        self.assertEqual(job.initiated_by, self.superadmin)
        from audit.models import AuditLog

        self.assertTrue(
            AuditLog.objects.filter(action="RESTORE_INITIATED").exists()
        )

    def test_initiate_rejects_incomplete(self):
        bad = make_record(
            backup_id="BKP-BAD", creation_status=BackupRecord.CreationStatus.QUEUED,
        )
        with self.assertRaises(restoration_service.RestoreError):
            restoration_service.initiate_restore(
                bad,
                target_mode=BackupRestoreJob.TargetMode.RECOVERY_DB,
                target_database="codeaxis_recovery_x",
                initiated_by=self.superadmin,
            )

    def test_cancel_pending_job(self):
        job = restoration_service.initiate_restore(
            self.record,
            target_mode=BackupRestoreJob.TargetMode.RECOVERY_DB,
            target_database="codeaxis_recovery_c",
            initiated_by=self.superadmin,
        )
        cancelled = restoration_service.cancel_restore(job, user=self.superadmin)
        self.assertEqual(cancelled.status, BackupRestoreJob.Status.CANCELLED)

    def test_cancel_completed_rejected(self):
        job = restoration_service.initiate_restore(
            self.record,
            target_mode=BackupRestoreJob.TargetMode.RECOVERY_DB,
            target_database="codeaxis_recovery_d",
            initiated_by=self.superadmin,
        )
        job.status = BackupRestoreJob.Status.COMPLETED
        job.save(update_fields=["status"])
        with self.assertRaises(restoration_service.RestoreError):
            restoration_service.cancel_restore(job)


class ExecuteRestoreTests(TestCase):
    """Execution tests with subprocess fully mocked."""

    @classmethod
    def setUpTestData(cls):
        cls.storage = tempfile.mkdtemp(prefix="bm-restore-")
        cls.temp = tempfile.mkdtemp(prefix="bm-rtmp-")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.storage, ignore_errors=True)
        shutil.rmtree(cls.temp, ignore_errors=True)

    def setUp(self):
        self.superadmin = make_user("rs_exec", User.Role.SUPER_ADMINISTRATOR)
        self.record = make_record()

    def _completed_file(self) -> Path:
        import hashlib

        path = Path(self.storage) / self.record.storage_path
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = b"PGDMP" + b"\x00" * 200
        path.write_bytes(payload)
        BackupRecord.objects.filter(pk=self.record.pk).update(
            sha256_encrypted=hashlib.sha256(payload).hexdigest(),
            final_size=len(payload),
        )
        self.record.refresh_from_db()
        return path

    def test_production_requires_typed_confirmation(self):
        self._completed_file()
        job = restoration_service.initiate_restore(
            self.record,
            target_mode=BackupRestoreJob.TargetMode.PRODUCTION,
            target_database="codeaxis",
            initiated_by=self.superadmin,
        )
        with override_settings(
            CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage),
            CODEAXIS_BACKUP_TEMP_PATH=Path(self.temp),
            CODEAXIS_BACKUP_ENCRYPTION_ENABLED=False,
        ):
            with patch.object(
                restoration_service, "_validate_archive",
            ), patch.object(restoration_service, "_run_pg_restore"):
                with self.assertRaises(restoration_service.RestoreError):
                    restoration_service.execute_restore(
                        job, production_confirmation="wrong-name",
                    )
        job.refresh_from_db()
        self.assertEqual(job.status, BackupRestoreJob.Status.FAILED)

    def test_production_success_with_confirmation(self):
        self._completed_file()
        job = restoration_service.initiate_restore(
            self.record,
            target_mode=BackupRestoreJob.TargetMode.PRODUCTION,
            target_database="codeaxis",
            initiated_by=self.superadmin,
        )
        db_name = settings.DATABASES["default"].get("NAME")
        with override_settings(
            CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage),
            CODEAXIS_BACKUP_TEMP_PATH=Path(self.temp),
            CODEAXIS_BACKUP_ENCRYPTION_ENABLED=False,
        ):
            with patch.object(restoration_service, "_validate_archive"), \
                    patch.object(restoration_service, "_run_pg_restore") as run:
                job = restoration_service.execute_restore(
                    job, production_confirmation=db_name,
                )
        self.assertEqual(job.status, BackupRestoreJob.Status.COMPLETED)
        self.assertEqual(job.result_status, "SUCCESS")
        # Production path uses --clean --if-exists.
        self.assertTrue(run.call_args.kwargs.get("production"))

    def test_recovery_db_creates_database(self):
        self._completed_file()
        job = restoration_service.initiate_restore(
            self.record,
            target_mode=BackupRestoreJob.TargetMode.RECOVERY_DB,
            target_database="",
            initiated_by=self.superadmin,
        )
        with override_settings(
            CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage),
            CODEAXIS_BACKUP_TEMP_PATH=Path(self.temp),
            CODEAXIS_BACKUP_ENCRYPTION_ENABLED=False,
        ):
            with patch.object(restoration_service, "_validate_archive"), \
                    patch.object(restoration_service, "_run_pg_restore"), \
                    patch.object(restoration_service, "_create_recovery_database") as create:
                job = restoration_service.execute_restore(job)
        self.assertEqual(job.status, BackupRestoreJob.Status.COMPLETED)
        create.assert_called_once()
        self.assertTrue(job.target_database.startswith("codeaxis_recovery_"))

    def test_verification_failure_blocks_restore(self):
        # Record completed but file missing on disk.
        job = restoration_service.initiate_restore(
            self.record,
            target_mode=BackupRestoreJob.TargetMode.RECOVERY_DB,
            target_database="codeaxis_recovery_z",
            initiated_by=self.superadmin,
        )
        with override_settings(
            CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage),
            CODEAXIS_BACKUP_TEMP_PATH=Path(self.temp),
        ):
            with self.assertRaises(restoration_service.RestoreError):
                restoration_service.execute_restore(job)
        job.refresh_from_db()
        self.assertEqual(job.status, BackupRestoreJob.Status.FAILED)

    def test_media_archive_rejected_by_engine(self):
        media_record = make_record(
            backup_id="BKP-MEDIA",
            content_kind=BackupRecord.ContentKind.MEDIA,
            filename="media.tar.gz",
            storage_path="media.tar.gz",
            compression_method="tar.gz",
        )
        import tarfile

        buf_path = Path(self.storage) / "media.tar.gz"
        buf_path.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(buf_path, "w:gz") as tar:
            info_path = Path(self.temp) / "f.txt"
            info_path.write_text("x")
            tar.add(info_path, arcname="f.txt")
        BackupRecord.objects.filter(pk=media_record.pk).update(
            sha256_encrypted=__import__("hashlib").sha256(buf_path.read_bytes()).hexdigest(),
            final_size=buf_path.stat().st_size,
        )
        media_record.refresh_from_db()
        job = restoration_service.initiate_restore(
            media_record,
            target_mode=BackupRestoreJob.TargetMode.RECOVERY_DB,
            target_database="codeaxis_recovery_m",
            initiated_by=self.superadmin,
        )
        with override_settings(
            CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage),
            CODEAXIS_BACKUP_TEMP_PATH=Path(self.temp),
        ):
            with self.assertRaises(restoration_service.RestoreError) as ctx:
                restoration_service.execute_restore(job)
        self.assertIn("manual", str(ctx.exception).lower())
        job.refresh_from_db()
        self.assertEqual(job.status, BackupRestoreJob.Status.FAILED)


class RestoreViewFlowTests(TestCase):
    """HTTP flow: request -> confirmation (password) -> execute mocked."""

    def setUp(self):
        self.superadmin = make_user("rs_view", User.Role.SUPER_ADMINISTRATOR)
        self.student = make_user("rs_stu", User.Role.STUDENT)
        self.record = make_record()

    def test_recovery_center_renders(self):
        self.client.force_login(self.superadmin)
        response = self.client.get(reverse("backup_management:recovery_center"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.record.backup_id)

    def test_restore_request_creates_job(self):
        self.client.force_login(self.superadmin)
        with patch(
            "backup_management.views.restoration_service."
            "evaluate_recovery_eligibility",
            return_value={"eligible": True, "checks": [], "backup": self.record},
        ):
            response = self.client.post(
                reverse("backup_management:restore_request", kwargs={"pk": self.record.pk}),
                {"target_mode": BackupRestoreJob.TargetMode.RECOVERY_DB},
            )
        self.assertEqual(response.status_code, 302)
        job = BackupRestoreJob.objects.get(backup=self.record)
        self.assertEqual(job.status, BackupRestoreJob.Status.INITIATED)
        self.assertEqual(job.initiated_by, self.superadmin)

    def test_restore_request_blocked_for_student(self):
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("backup_management:restore_request", kwargs={"pk": self.record.pk}),
            {"target_mode": BackupRestoreJob.TargetMode.RECOVERY_DB},
        )
        self.assertEqual(response.status_code, 403)

    def _confirm_data(self, password: str) -> dict:
        return {
            "password": password,
            "confirmation": self.record.backup_id,
            "acknowledge_pre_backup": "on",
        }

    def test_confirmation_requires_correct_password(self):
        job = restoration_service.initiate_restore(
            self.record,
            target_mode=BackupRestoreJob.TargetMode.RECOVERY_DB,
            target_database="codeaxis_recovery_v",
            initiated_by=self.superadmin,
        )
        self.client.force_login(self.superadmin)
        url = reverse(
            "backup_management:restore_confirmation", kwargs={"pk": job.pk},
        )
        # Wrong password -> stays on page with error, no execution.
        with patch(
            "backup_management.views.restoration_service.execute_restore",
        ) as execute, patch(
            "backup_management.views.restoration_service.create_pre_restore_backup",
        ) as pre:
            response = self.client.post(
                url, self._confirm_data("definitely-wrong"),
            )
        execute.assert_not_called()
        pre.assert_not_called()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Password is incorrect")

    def test_incorrect_confirmation_token_rejected(self):
        job = restoration_service.initiate_restore(
            self.record,
            target_mode=BackupRestoreJob.TargetMode.RECOVERY_DB,
            target_database="codeaxis_recovery_t",
            initiated_by=self.superadmin,
        )
        self.client.force_login(self.superadmin)
        url = reverse(
            "backup_management:restore_confirmation", kwargs={"pk": job.pk},
        )
        data = self._confirm_data("S3cure!TestPassw0rd")
        data["confirmation"] = "BKP-WRONG-ID"
        with patch(
            "backup_management.views.restoration_service.execute_restore",
        ) as execute:
            response = self.client.post(url, data)
        execute.assert_not_called()
        self.assertEqual(response.status_code, 200)

    def test_confirmation_with_password_executes(self):
        job = restoration_service.initiate_restore(
            self.record,
            target_mode=BackupRestoreJob.TargetMode.RECOVERY_DB,
            target_database="codeaxis_recovery_w",
            initiated_by=self.superadmin,
        )
        self.client.force_login(self.superadmin)
        url = reverse(
            "backup_management:restore_confirmation", kwargs={"pk": job.pk},
        )
        with patch(
            "backup_management.views.restoration_service.execute_restore",
            return_value=job,
        ) as execute, patch(
            "backup_management.views.restoration_service.create_pre_restore_backup",
            return_value=self.record,
        ) as pre:
            response = self.client.post(
                url, self._confirm_data("S3cure!TestPassw0rd"),
            )
        pre.assert_called_once()
        execute.assert_called_once()
        self.assertEqual(response.status_code, 302)

    def test_cancel_action_never_executes(self):
        job = restoration_service.initiate_restore(
            self.record,
            target_mode=BackupRestoreJob.TargetMode.RECOVERY_DB,
            target_database="codeaxis_recovery_x",
            initiated_by=self.superadmin,
        )
        self.client.force_login(self.superadmin)
        url = reverse(
            "backup_management:restore_confirmation", kwargs={"pk": job.pk},
        )
        with patch(
            "backup_management.views.restoration_service.execute_restore",
        ) as execute:
            response = self.client.post(url, {"action": "cancel"})
        execute.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.status, BackupRestoreJob.Status.CANCELLED)
        self.assertEqual(response.status_code, 302)
