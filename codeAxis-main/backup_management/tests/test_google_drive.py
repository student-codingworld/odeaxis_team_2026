"""Google Drive integration tests - spec section 16 scenarios (all mocked).

Every test uses patched Google API functions: no real credentials, no
network calls and no actual uploads or deletions ever run here.

Scenario map (drive_feature_implementation.md section 16):
  1  disabled: workflow unchanged           -> DisabledWorkflowTests
  2  enabled but not configured prompt      -> ScenarioTests
  3  OAuth connection success               -> OAuthFlowTests
  4  invalid OAuth state rejection          -> OAuthFlowTests
  5  OAuth connection failure               -> OAuthFlowTests
  6  secure token storage                   -> OAuthFlowTests
  7  token refresh                          -> OAuthFlowTests
  8  successful upload                      -> UploadPipelineTests
  9  interrupted resumable upload           -> UploadPipelineTests
 10  duplicate upload prevention            -> UploadPipelineTests
 11  verification success                   -> UploadPipelineTests
 12  verification failure                   -> UploadPipelineTests
 13  quota errors                           -> UploadPipelineTests
 14  retry behavior                         -> UploadPipelineTests
 15  destination disconnection              -> DisconnectTests
 16  Drive failure does not affect SFTP     -> IsolationTests
 17  SFTP failure does not corrupt Drive    -> IsolationTests
 18  backup retention safety                -> RetentionSafetyTests
 19  protected backup safety                -> RetentionSafetyTests
 20  Super Administrator-only access        -> AccessControlTests
 21  unauthorized user access rejection     -> AccessControlTests
 22  dashboard works when Drive unavailable -> DashboardResilienceTests
 23  existing backup tests continue passing -> full suite regression run
"""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from campaigns.tests import make_user

from backup_management.models import (
    BackupAlert,
    BackupDestination,
    BackupRecord,
    BackupTransfer,
    GoogleDriveConnection,
)
from backup_management.services import (
    destination_service,
    gdrive_client,
    gdrive_service,
    retention_service,
)
from backup_management.services.gdrive_client import DriveFile, GDriveError
from backup_management.services.gdrive_crypto import decrypt_secret, encrypt_secret

from .test_models import make_record

User = get_user_model()

GOOGLE_CONFIGURED = {
    "GOOGLE_DRIVE_CLIENT_ID": "unit-test-client.apps.googleusercontent.com",
    "GOOGLE_DRIVE_CLIENT_SECRET": "unit-test-secret",
    "GOOGLE_DRIVE_REDIRECT_URI": "http://testserver/system/backups/gdrive/callback/",
    "GOOGLE_DRIVE_UPLOAD_CHUNK_BYTES": 256 * 1024,
}

GOOGLE_UNCONFIGURED = {
    "GOOGLE_DRIVE_CLIENT_ID": "",
    "GOOGLE_DRIVE_CLIENT_SECRET": "",
    "GOOGLE_DRIVE_REDIRECT_URI": "",
}

SESSION_URL = (
    "https://www.googleapis.com/upload/drive/v3/files"
    "?uploadType=resumable&upload_id=test-session"
)
FILE_ID = "drive-file-unit-test"


class DriveTestMixin:
    """Temp storage root + ready-to-use connected Google Drive destination."""

    def setUp(self):
        super().setUp()
        self.storage = tempfile.mkdtemp(prefix="gdrive-tests-")
        self.addCleanup(shutil.rmtree, self.storage, ignore_errors=True)
        storage_override = override_settings(CODEAXIS_BACKUP_STORAGE_PATH=self.storage)
        storage_override.enable()
        self.addCleanup(storage_override.disable)

    def make_local_record(
        self, *, backup_id: str = "BKP-GD-1", content: bytes = b"backup-payload",
    ) -> tuple[BackupRecord, Path]:
        record = make_record(
            backup_id=backup_id,
            storage_path=f"{backup_id}.dump.enc",
            final_size=len(content),
            completed_at=timezone.now(),
        )
        path = Path(self.storage) / record.storage_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return record, path

    def connect(self) -> tuple[BackupDestination, GoogleDriveConnection]:
        destination = gdrive_service.ensure_destination()
        connection = gdrive_service.ensure_connection(destination)
        connection.access_token_encrypted = encrypt_secret("unit-access-token")
        connection.refresh_token_encrypted = encrypt_secret("unit-refresh-token")
        connection.token_expires_at = timezone.now() + timedelta(hours=1)
        connection.is_connected = True
        connection.connected_at = timezone.now()
        connection.account_email = "superadmin@example.com"
        connection.account_name = "Super Admin"
        connection.folder_id = "folder-unit-test"
        connection.folder_name = "CodeAxis_Backups"
        connection.last_error = ""
        connection.save()
        return destination, connection

    def enable_drive(self) -> tuple[BackupDestination, GoogleDriveConnection]:
        destination, connection = self.connect()
        result = gdrive_service.enable_destination(destination)
        self.assertTrue(result["ok"], result)
        destination.refresh_from_db()
        self.assertTrue(destination.is_enabled)
        self.assertIsNotNone(gdrive_service.upload_after(destination))
        return destination, connection

    def pending_upload(
        self, destination: BackupDestination, *, backup_id: str = "BKP-GD-1",
        content: bytes = b"backup-payload",
    ) -> tuple[BackupRecord, Path, BackupTransfer]:
        """A completed backup created *after* Drive was enabled."""
        record, path = self.make_local_record(backup_id=backup_id, content=content)
        transfer = BackupTransfer.objects.create(
            backup=record, destination=destination,
        )
        return record, path, transfer

    @staticmethod
    @contextmanager
    def mocked_upload(
        *, content: bytes, record: BackupRecord,
        existing: DriveFile | None = None,
        put_error: GDriveError | None = None,
        remote_md5: str | None = None,
        remote_size: int | None = None,
        file_id: str = FILE_ID,
    ):
        """Patch the Drive client for one worker pass."""
        digest = hashlib.md5(content).hexdigest()
        md5 = digest if remote_md5 is None else remote_md5
        size = len(content) if remote_size is None else remote_size
        put_kwargs = (
            {"side_effect": put_error}
            if put_error is not None
            else {
                "return_value": (
                    201, {}, json.dumps({"id": file_id}).encode("utf-8"),
                ),
            }
        )
        with (
            patch.object(
                gdrive_client, "find_backup_file", return_value=existing,
            ) as find_mock,
            patch.object(
                gdrive_client, "start_resumable_upload", return_value=SESSION_URL,
            ) as start_mock,
            patch.object(
                gdrive_client, "put_upload_chunk", **put_kwargs,
            ) as put_mock,
            patch.object(
                gdrive_client, "get_file",
                return_value=DriveFile(
                    id=file_id, name=record.filename, size=size, md5_checksum=md5,
                ),
            ) as get_mock,
        ):
            yield {
                "find": find_mock,
                "start": start_mock,
                "put": put_mock,
                "get": get_mock,
            }


# --------------------------------------------------------------------------- #
# 1 + 22: disabled / unavailable behaviour                                     #
# --------------------------------------------------------------------------- #
@override_settings(**GOOGLE_CONFIGURED)
class DisabledWorkflowTests(DriveTestMixin, TestCase):
    def test_dashboard_summary_without_destination(self):
        summary = gdrive_service.dashboard_summary()
        self.assertFalse(summary["exists"])
        self.assertFalse(summary["enabled"])

    def test_worker_reports_not_set_up(self):
        summary = gdrive_service.process_drive_uploads()
        self.assertIn("not set up", summary["reason"])

    def test_worker_reports_disabled(self):
        destination = gdrive_service.ensure_destination()
        destination.is_enabled = False
        destination.save(update_fields=["is_enabled", "updated_at"])
        summary = gdrive_service.process_drive_uploads()
        self.assertIn("disabled", summary["reason"])

    def test_sync_skips_disabled_drive_destination(self):
        gdrive_service.ensure_destination()  # exists but disabled
        record, _path = self.make_local_record()
        call_command("synchronize_destinations")
        self.assertFalse(
            BackupTransfer.objects.filter(
                backup=record,
                destination__destination_type=(
                    BackupDestination.DestinationType.GOOGLE_DRIVE
                ),
            ).exists(),
        )

    def test_destination_list_renders_drive_panel(self):
        user = make_user("dw_super", User.Role.SUPER_ADMINISTRATOR)
        self.client.force_login(user)
        response = self.client.get(
            reverse("backup_management:destination_list"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Google Drive Backup")
        self.assertContains(response, "optional second destination")


# --------------------------------------------------------------------------- #
# Scenario A-D: enable/disable lifecycle                                       #
# --------------------------------------------------------------------------- #
@override_settings(**GOOGLE_CONFIGURED)
class ScenarioTests(DriveTestMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.superadmin = make_user("sc_super", User.Role.SUPER_ADMINISTRATOR)

    def test_scenario_b_enable_without_credentials(self):
        """B: unconfigured environment refuses activation."""
        with override_settings(**GOOGLE_UNCONFIGURED):
            destination = gdrive_service.ensure_destination()
            result = gdrive_service.enable_destination(destination)
        self.assertFalse(result["ok"])
        self.assertIn("credentials are not configured", result["message"])
        destination.refresh_from_db()
        self.assertFalse(destination.is_enabled)

    def test_scenario_b_enable_without_connection_exact_message(self):
        destination = gdrive_service.ensure_destination()
        result = gdrive_service.enable_destination(destination)
        self.assertFalse(result["ok"])
        self.assertEqual(
            result["message"],
            "Google Drive is not configured. Please connect your Google "
            "account to enable cloud backups.",
        )
        destination.refresh_from_db()
        self.assertFalse(destination.is_enabled)

    def test_scenario_b_view_shows_prompt_and_stays_disabled(self):
        self.client.force_login(self.superadmin)
        response = self.client.post(
            reverse("backup_management:gdrive_toggle"),
            {"action": "enable"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Google Drive is not configured. Please connect your Google "
            "account to enable cloud backups.",
        )
        destination = gdrive_service.get_drive_destination()
        if destination is not None:
            self.assertFalse(destination.is_enabled)

    def test_scenario_c_enable_after_connect(self):
        destination, connection = self.connect()
        result = gdrive_service.enable_destination(destination)
        self.assertTrue(result["ok"])
        destination.refresh_from_db()
        self.assertTrue(destination.is_enabled)
        self.assertIsNotNone(gdrive_service.upload_after(destination))
        self.assertTrue(
            AuditLog.objects.filter(
                action="GDRIVE_ENABLED", entity_id=str(destination.pk),
            ).exists()
            or AuditLog.objects.filter(action="GDRIVE_ENABLED").exists(),
        )

    def test_scenario_a_disabled_uploads_never_scheduled(self):
        destination, _connection = self.connect()  # connected, never enabled
        record, _path = self.make_local_record()
        BackupTransfer.objects.create(backup=record, destination=destination)
        summary = gdrive_service.process_drive_uploads()
        self.assertIn("disabled", summary["reason"])
        transfer = BackupTransfer.objects.get(backup=record, destination=destination)
        self.assertEqual(transfer.status, BackupTransfer.TransferStatus.PENDING)

    def test_scenario_d_disable_keeps_files_credentials_and_sftp(self):
        destination, connection = self.enable_drive()
        sftp, _token = destination_service.register_destination(name="Ubuntu DR")
        record, _path, drive_transfer = self.pending_upload(destination)
        BackupTransfer.objects.create(
            backup=record, destination=sftp,
            status=BackupTransfer.TransferStatus.VERIFIED,
            remote_identifier="remote/file",
        )
        # Pending Drive uploads require the UI confirmation dialog (confirm=True).
        result = gdrive_service.disable_destination(destination, confirm=True)
        self.assertTrue(result["ok"])
        destination.refresh_from_db()
        self.assertFalse(destination.is_enabled)
        connection.refresh_from_db()
        self.assertTrue(connection.is_connected)
        self.assertTrue(connection.has_tokens)  # credentials kept
        drive_transfer.refresh_from_db()
        self.assertEqual(
            drive_transfer.status, BackupTransfer.TransferStatus.PENDING,
        )
        sftp.refresh_from_db()
        self.assertTrue(sftp.is_enabled)  # SFTP untouched
        self.assertEqual(
            BackupTransfer.objects.filter(
                status=BackupTransfer.TransferStatus.VERIFIED,
            ).count(),
            1,
        )

    def test_disable_with_pending_requires_confirmation(self):
        destination, _connection = self.enable_drive()
        self.pending_upload(destination)
        result = gdrive_service.disable_destination(destination)
        self.assertFalse(result["ok"])
        self.assertIn("pending", result["warning"].lower())
        destination.refresh_from_db()
        self.assertTrue(destination.is_enabled)
        # Explicit confirmation (from the UI dialog) pauses pending uploads.
        result = gdrive_service.disable_destination(destination, confirm=True)
        self.assertTrue(result["ok"])
        destination.refresh_from_db()
        self.assertFalse(destination.is_enabled)

    def test_sync_never_backfills_history_for_drive(self):
        destination, _connection = self.enable_drive()
        old_record, _old_path = self.make_local_record(
            backup_id="BKP-GD-OLD",
            content=b"old",
        )
        BackupRecord.objects.filter(pk=old_record.pk).update(
            completed_at=gdrive_service.upload_after(destination) - timedelta(days=5),
        )
        new_record, _new_path = self.make_local_record(
            backup_id="BKP-GD-NEW", content=b"new",
        )
        call_command("synchronize_destinations")
        self.assertFalse(
            BackupTransfer.objects.filter(
                backup=old_record, destination=destination,
            ).exists(),
        )
        self.assertTrue(
            BackupTransfer.objects.filter(
                backup=new_record, destination=destination,
            ).exists(),
        )


# --------------------------------------------------------------------------- #
# 3, 4, 5, 6, 7: OAuth flow                                                    #
# --------------------------------------------------------------------------- #
@override_settings(**GOOGLE_CONFIGURED)
class OAuthFlowTests(DriveTestMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.factory = RequestFactory()
        self.superadmin = make_user("oa_super", User.Role.SUPER_ADMINISTRATOR)

    def _request_with_state(self, state="state-unit", verifier="verifier-unit"):
        request = self.factory.get("/system/backups/gdrive/callback/")
        session = self.client.session
        session[gdrive_service.OAUTH_SESSION_KEY] = {
            "state": state,
            "verifier": verifier,
            "created_at": timezone.now().isoformat(),
        }
        session.save()
        request.session = session
        return request

    def test_start_connection_builds_google_url_and_stores_state(self):
        request = self.factory.get("/system/backups/gdrive/connect/")
        request.session = self.client.session
        url = gdrive_service.start_connection(request)
        self.assertIn("accounts.google.com", url)
        self.assertIn("code_challenge=", url)
        saved = request.session[gdrive_service.OAUTH_SESSION_KEY]
        self.assertIn(saved["state"], url)

    def test_finish_connection_success_stores_encrypted_tokens(self):
        """3 + 6: success stores tokens encrypted at rest."""
        request = self._request_with_state()
        payload = {
            "access_token": "plain-access-token",
            "refresh_token": "plain-refresh-token",
            "expires_in": 3600,
            "scope": "openid email drive.file",
            "claims": {"email": "admin@example.com", "name": "Admin"},
        }
        with (
            patch.object(gdrive_client, "exchange_code", return_value=payload),
            patch.object(
                gdrive_client, "find_folder",
                return_value=DriveFile(id="fld-1", name="CodeAxis_Backups"),
            ),
        ):
            connection = gdrive_service.finish_connection(
                request, code="auth-code", state="state-unit",
            )
        connection.refresh_from_db()
        self.assertTrue(connection.is_connected)
        self.assertEqual(connection.account_email, "admin@example.com")
        self.assertEqual(connection.folder_id, "fld-1")
        # Raw columns must never contain plaintext (6: secure storage).
        raw = GoogleDriveConnection.objects.values(
            "access_token_encrypted", "refresh_token_encrypted",
        ).get(pk=connection.pk)
        self.assertNotIn("plain-access-token", raw["access_token_encrypted"])
        self.assertNotIn("plain-refresh-token", raw["refresh_token_encrypted"])
        self.assertEqual(
            decrypt_secret(connection.access_token_encrypted),
            "plain-access-token",
        )
        self.assertEqual(
            decrypt_secret(connection.refresh_token_encrypted),
            "plain-refresh-token",
        )
        self.assertTrue(
            AuditLog.objects.filter(action="GDRIVE_CONNECTED").exists(),
        )

    def test_invalid_oauth_state_rejected(self):
        """4: state mismatch never exchanges the code."""
        request = self._request_with_state(state="expected-state")
        with patch.object(gdrive_client, "exchange_code") as exchange:
            with self.assertRaises(gdrive_service.GDriveServiceError) as ctx:
                gdrive_service.finish_connection(
                    request, code="auth-code", state="tampered-state",
                )
        exchange.assert_not_called()
        self.assertIn("invalid or expired OAuth state", str(ctx.exception))

    def test_callback_view_rejects_missing_state(self):
        self.client.force_login(self.superadmin)
        response = self.client.get(
            reverse("backup_management:gdrive_callback"),
            {"code": "auth-code", "state": "no-session"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "invalid or expired OAuth state")

    def test_oauth_exchange_failure_raises_user_facing_error(self):
        """5: Google refusing the code becomes a safe message."""
        request = self._request_with_state()
        with patch.object(
            gdrive_client, "exchange_code",
            side_effect=GDriveError("authorization denied", auth_error=True),
        ):
            with self.assertRaises(gdrive_service.GDriveServiceError) as ctx:
                gdrive_service.finish_connection(
                    request, code="auth-code", state="state-unit",
                )
        self.assertIn("authorization denied", str(ctx.exception))
        self.assertTrue(
            AuditLog.objects.filter(
                action="GDRIVE_CONNECT_FAILED",
            ).exists(),
        )

    def test_token_refresh_when_access_expired(self):
        """7: expired access token is refreshed and re-encrypted."""
        _destination, connection = self.connect()
        GoogleDriveConnection.objects.filter(pk=connection.pk).update(
            token_expires_at=timezone.now() - timedelta(minutes=5),
        )
        connection.refresh_from_db()
        with patch.object(
            gdrive_client, "refresh_access_token",
            return_value={"access_token": "rotated-access", "expires_in": 1800},
        ) as refresh_mock:
            token = gdrive_service.get_valid_access_token(connection)
        self.assertEqual(token, "rotated-access")
        refresh_mock.assert_called_once()
        connection.refresh_from_db()
        self.assertNotIn("rotated-access", connection.access_token_encrypted)
        self.assertEqual(
            decrypt_secret(connection.access_token_encrypted),
            "rotated-access",
        )
        self.assertGreater(connection.token_expires_at, timezone.now())

    def test_unconnected_refresh_raises_auth_error(self):
        destination = gdrive_service.ensure_destination()
        connection = gdrive_service.ensure_connection(destination)
        with self.assertRaises(GDriveError) as ctx:
            gdrive_service.get_valid_access_token(connection)
        self.assertTrue(ctx.exception.auth_error)

    def test_connect_view_redirects_to_google(self):
        self.client.force_login(self.superadmin)
        response = self.client.get(
            reverse("backup_management:gdrive_connect"),
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("accounts.google.com", response["Location"])

    def test_test_connection_records_result(self):
        destination, _connection = self.connect()
        with patch.object(
            gdrive_client, "test_ping", return_value="OK: unit test",
        ):
            result = gdrive_service.test_connection(destination)
        self.assertTrue(result["ok"])
        connection = gdrive_service.get_connection(destination)
        self.assertTrue(connection.last_test_ok)
        self.assertIn("unit test", connection.last_test_detail)

    def test_test_connection_failure_is_recorded(self):
        destination, _connection = self.connect()
        with patch.object(
            gdrive_client, "test_ping",
            side_effect=GDriveError("network down", retryable=True),
        ):
            with self.assertRaises(gdrive_service.GDriveServiceError):
                gdrive_service.test_connection(destination)
        connection = gdrive_service.get_connection(destination)
        self.assertFalse(connection.last_test_ok)
        self.assertIn("network down", connection.last_test_detail)


# --------------------------------------------------------------------------- #
# 8-14: upload pipeline                                                        #
# --------------------------------------------------------------------------- #
@override_settings(**GOOGLE_CONFIGURED)
class UploadPipelineTests(DriveTestMixin, TestCase):
    def test_successful_upload_verifies_by_size_and_md5(self):
        """8 + 11: upload completes and verifies (size + MD5)."""
        destination, _connection = self.enable_drive()
        content = b"successful-upload-payload"
        record, _path, transfer = self.pending_upload(
            destination, content=content,
        )
        with self.mocked_upload(content=content, record=record) as mocks:
            summary = gdrive_service.process_drive_uploads(limit=10)
        self.assertEqual(summary["verified"], 1)
        mocks["start"].assert_called_once()
        mocks["put"].assert_called_once()
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, BackupTransfer.TransferStatus.VERIFIED)
        self.assertTrue(transfer.checksum_match)
        self.assertEqual(transfer.remote_identifier, FILE_ID)
        self.assertEqual(transfer.transferred_bytes, len(content))
        # Resume state cleaned up after success.
        self.assertFalse(
            any(str(k).startswith("gdrive_") for k in transfer.transfer_metadata),
        )
        self.assertTrue(
            AuditLog.objects.filter(action="GDRIVE_UPLOAD_VERIFIED").exists(),
        )

    def test_interrupted_upload_resumes_without_restart(self):
        """9: session survives the failure; next run resumes via offset."""
        destination, _connection = self.enable_drive()
        content = b"interrupted-upload-payload-0123456789"
        record, _path, transfer = self.pending_upload(
            destination, content=content,
        )
        with self.mocked_upload(
            content=content, record=record,
            put_error=GDriveError("connection reset", retryable=True),
        ) as first:
            summary = gdrive_service.process_drive_uploads(limit=10)
        self.assertEqual(summary["failed"], 1)
        first["start"].assert_called_once()
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, BackupTransfer.TransferStatus.FAILED)
        self.assertEqual(
            transfer.transfer_metadata.get("gdrive_session_url"), SESSION_URL,
        )
        # Make the retry due now.
        BackupTransfer.objects.filter(pk=transfer.pk).update(
            next_attempt_at=timezone.now() - timedelta(seconds=1),
        )
        with (
            patch.object(
                gdrive_client, "find_backup_file", return_value=None,
            ),
            patch.object(
                gdrive_client, "upload_offset",
                return_value=len(content) // 2,
            ) as offset_mock,
            patch.object(
                gdrive_client, "start_resumable_upload",
                return_value=SESSION_URL,
            ) as start_mock,
            patch.object(
                gdrive_client, "put_upload_chunk",
                return_value=(201, {}, json.dumps({"id": FILE_ID}).encode()),
            ),
            patch.object(
                gdrive_client, "get_file",
                return_value=DriveFile(
                    id=FILE_ID, name=record.filename, size=len(content),
                    md5_checksum=hashlib.md5(content).hexdigest(),
                ),
            ),
        ):
            summary = gdrive_service.process_drive_uploads(limit=10)
        self.assertEqual(summary["verified"], 1)
        # Resumed - the session was reused, not restarted.
        offset_mock.assert_called_once()
        start_mock.assert_not_called()
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, BackupTransfer.TransferStatus.VERIFIED)

    def test_duplicate_upload_prevented_by_existing_copy(self):
        """10: a complete existing copy is reused instead of re-uploaded."""
        destination, _connection = self.enable_drive()
        content = b"duplicate-guard-payload"
        record, _path, transfer = self.pending_upload(
            destination, content=content,
        )
        existing = DriveFile(
            id="existing-file", name=record.filename, size=len(content),
            md5_checksum=hashlib.md5(content).hexdigest(),
        )
        with self.mocked_upload(
            content=content, record=record, existing=existing,
            file_id="existing-file",
        ) as mocks:
            summary = gdrive_service.process_drive_uploads(limit=10)
        self.assertEqual(summary["verified"], 1)
        mocks["start"].assert_not_called()
        mocks["put"].assert_not_called()
        transfer.refresh_from_db()
        self.assertEqual(transfer.remote_identifier, "existing-file")
        self.assertEqual(transfer.status, BackupTransfer.TransferStatus.VERIFIED)

    def test_verification_failure_marks_transfer_failed(self):
        """12: MD5 mismatch never records a verified copy."""
        destination, _connection = self.enable_drive()
        content = b"corrupted-remote-payload"
        record, _path, transfer = self.pending_upload(
            destination, content=content,
        )
        with self.mocked_upload(
            content=content, record=record, remote_md5="0" * 32,
        ):
            summary = gdrive_service.process_drive_uploads(limit=10)
        self.assertEqual(summary["failed"], 1)
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, BackupTransfer.TransferStatus.FAILED)
        self.assertFalse(transfer.checksum_match)
        self.assertIn("MD5 checksum mismatch", transfer.failure_reason)
        self.assertNotEqual(transfer.status, BackupTransfer.TransferStatus.VERIFIED)

    def test_deep_verify_compares_remote_sha256(self):
        destination, _connection = self.enable_drive()
        content = b"deep-verify-payload"
        record, _path, transfer = self.pending_upload(
            destination, content=content,
        )
        with (
            self.mocked_upload(content=content, record=record),
            patch.object(
                gdrive_client, "sha256_of_remote",
                return_value=record.sha256_encrypted.lower(),
            ),
        ):
            summary = gdrive_service.process_drive_uploads(
                deep_verify=True, limit=10,
            )
        self.assertEqual(summary["verified"], 1)
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, BackupTransfer.TransferStatus.VERIFIED)
        # Mismatching remote digest fails the deep check.
        BackupTransfer.objects.filter(pk=transfer.pk).update(
            status=BackupTransfer.TransferStatus.PENDING,
            next_attempt_at=None, checksum_match=None,
        )
        with (
            self.mocked_upload(content=content, record=record),
            patch.object(
                gdrive_client, "sha256_of_remote", return_value="f" * 64,
            ),
        ):
            summary = gdrive_service.process_drive_uploads(
                deep_verify=True, limit=10,
            )
        self.assertEqual(summary["failed"], 1)
        transfer.refresh_from_db()
        self.assertIn("SHA-256 mismatch", transfer.failure_reason)

    def test_quota_error_creates_quota_alert(self):
        """13: quota/rate-limit failures raise a critical alert."""
        destination, _connection = self.enable_drive()
        content = b"quota-hit-payload"
        record, _path, transfer = self.pending_upload(
            destination, content=content,
        )
        with self.mocked_upload(
            content=content, record=record,
            put_error=GDriveError(
                "quota exceeded for this user", quota_error=True,
            ),
        ):
            summary = gdrive_service.process_drive_uploads(limit=10)
        self.assertEqual(summary["failed"], 1)
        self.assertTrue(
            BackupAlert.objects.filter(
                alert_type=BackupAlert.AlertType.DESTINATION_QUOTA,
                destination=destination, is_resolved=False,
            ).exists(),
        )
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, BackupTransfer.TransferStatus.FAILED)
        self.assertIn("quota", transfer.failure_reason.lower())

    def test_retry_backoff_and_due_window(self):
        """14: failures back off; retries only run once due."""
        destination, _connection = self.enable_drive()
        content = b"retry-payload"
        record, _path, transfer = self.pending_upload(
            destination, content=content,
        )
        with self.mocked_upload(
            content=content, record=record,
            put_error=GDriveError("temporary", retryable=True),
        ):
            gdrive_service.process_drive_uploads(limit=10)
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, BackupTransfer.TransferStatus.FAILED)
        self.assertIsNotNone(transfer.next_attempt_at)
        self.assertGreater(transfer.next_attempt_at, timezone.now())
        # Not due yet -> excluded.
        self.assertNotIn(
            transfer.pk,
            {t.pk for t in gdrive_service._due_transfers(destination, limit=10)},
        )
        # Past due -> included again.
        BackupTransfer.objects.filter(pk=transfer.pk).update(
            next_attempt_at=timezone.now() - timedelta(seconds=1),
        )
        self.assertIn(
            transfer.pk,
            {t.pk for t in gdrive_service._due_transfers(destination, limit=10)},
        )

    def test_gives_up_after_max_retries_with_alert(self):
        destination, _connection = self.enable_drive()
        content = b"give-up-payload"
        record, _path, transfer = self.pending_upload(
            destination, content=content,
        )
        max_retries = settings.CODEAXIS_BACKUP_MAX_RETRIES
        BackupTransfer.objects.filter(pk=transfer.pk).update(
            status=BackupTransfer.TransferStatus.FAILED,
            attempts=max_retries - 1,
            next_attempt_at=timezone.now() - timedelta(seconds=1),
        )
        with self.mocked_upload(
            content=content, record=record,
            put_error=GDriveError("still failing", retryable=True),
        ):
            summary = gdrive_service.process_drive_uploads(limit=10)
        self.assertEqual(summary["failed"], 1)
        transfer.refresh_from_db()
        self.assertEqual(transfer.attempts, max_retries)
        self.assertTrue(
            BackupAlert.objects.filter(
                alert_type=BackupAlert.AlertType.TRANSFER_FAILED,
                dedup_key=f"GDRIVE_GIVE_UP:{transfer.pk}",
                is_resolved=False,
            ).exists(),
        )
        # Exhausted transfer is no longer eligible for automatic retries.
        self.assertNotIn(
            transfer.pk,
            {t.pk for t in gdrive_service._due_transfers(destination, limit=10)},
        )

    def test_stale_crashed_upload_is_reclaimed(self):
        destination, _connection = self.enable_drive()
        content = b"stall-payload"
        record, _path, transfer = self.pending_upload(
            destination, content=content,
        )
        BackupTransfer.objects.filter(pk=transfer.pk).update(
            status=BackupTransfer.TransferStatus.TRANSFERRING,
            started_at=timezone.now() - timedelta(hours=2),
        )
        reclaimed = gdrive_service._reclaim_stale(destination)
        self.assertEqual(reclaimed, 1)
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, BackupTransfer.TransferStatus.PENDING)
        self.assertTrue(
            AuditLog.objects.filter(action="GDRIVE_UPLOAD_RESUMED").exists(),
        )

    def test_auth_failure_pauses_uploads_and_alerts(self):
        destination, connection = self.enable_drive()
        record, _path, _transfer = self.pending_upload(destination)
        with patch.object(
            gdrive_service, "get_valid_access_token",
            side_effect=GDriveError("token revoked", auth_error=True),
        ):
            summary = gdrive_service.process_drive_uploads(limit=10)
        self.assertIn("revoked", summary["reason"])
        connection.refresh_from_db()
        self.assertFalse(connection.is_connected)
        self.assertTrue(
            BackupAlert.objects.filter(
                alert_type=BackupAlert.AlertType.DESTINATION_AUTH_FAILED,
                destination=destination, is_resolved=False,
            ).exists(),
        )

    def test_worker_skips_when_not_connected(self):
        destination = gdrive_service.ensure_destination()
        result = gdrive_service.enable_destination(destination)
        self.assertFalse(result["ok"])  # not connected -> cannot enable
        destination.is_enabled = True
        destination.save(update_fields=["is_enabled", "updated_at"])
        summary = gdrive_service.process_drive_uploads()
        self.assertIn("not connected", summary["reason"])

    def test_worker_requires_environment_configuration(self):
        destination = gdrive_service.ensure_destination()
        destination.is_enabled = True
        destination.save(update_fields=["is_enabled", "updated_at"])
        with override_settings(**GOOGLE_UNCONFIGURED):
            summary = gdrive_service.process_drive_uploads()
        self.assertIn("not configured", summary["reason"])


# --------------------------------------------------------------------------- #
# 15: disconnection                                                            #
# --------------------------------------------------------------------------- #
@override_settings(**GOOGLE_CONFIGURED)
class DisconnectTests(DriveTestMixin, TestCase):
    def test_disconnect_clears_tokens_but_never_deletes_files(self):
        destination, _connection = self.enable_drive()
        sftp, _token = destination_service.register_destination(name="Ubuntu DR keep")
        record, path, drive_transfer = self.pending_upload(destination)
        drive_transfer.status = BackupTransfer.TransferStatus.VERIFIED
        drive_transfer.remote_identifier = FILE_ID
        drive_transfer.verified_at = timezone.now()
        drive_transfer.checksum_match = True
        drive_transfer.save()
        with patch.object(
            gdrive_client, "revoke_token", return_value=True,
        ) as revoke_mock:
            result = gdrive_service.disconnect(destination)
        self.assertTrue(result["ok"])
        self.assertTrue(result["revoked"])
        revoke_mock.assert_called_once()
        connection = gdrive_service.get_connection(destination)
        self.assertFalse(connection.is_connected)
        self.assertEqual(connection.access_token_encrypted, "")
        self.assertEqual(connection.refresh_token_encrypted, "")
        destination.refresh_from_db()
        self.assertFalse(destination.is_enabled)  # disconnect pauses uploads
        drive_transfer.refresh_from_db()
        self.assertEqual(
            drive_transfer.status, BackupTransfer.TransferStatus.VERIFIED,
        )
        self.assertTrue(path.is_file())  # local file untouched
        sftp.refresh_from_db()
        self.assertTrue(sftp.is_enabled)  # SFTP untouched
        self.assertTrue(
            AuditLog.objects.filter(action="GDRIVE_DISCONNECTED").exists(),
        )

    def test_disconnect_view_requires_confirmation_flow(self):
        superadmin = make_user("dc_super", User.Role.SUPER_ADMINISTRATOR)
        self.connect()
        self.client.force_login(superadmin)
        with patch.object(gdrive_client, "revoke_token", return_value=True):
            response = self.client.post(
                reverse("backup_management:gdrive_disconnect"), follow=True,
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Google Drive disconnected")


# --------------------------------------------------------------------------- #
# 16, 17: cross-destination isolation                                          #
# --------------------------------------------------------------------------- #
@override_settings(**GOOGLE_CONFIGURED)
class IsolationTests(DriveTestMixin, TestCase):
    def test_drive_failure_does_not_affect_sftp(self):
        """16: a failing Drive upload leaves SFTP state untouched."""
        destination, _connection = self.enable_drive()
        sftp, _token = destination_service.register_destination(name="Ubuntu DR")
        content = b"cross-destination-payload"
        record, _path, drive_transfer = self.pending_upload(
            destination, content=content,
        )
        sftp_transfer = BackupTransfer.objects.create(
            backup=record, destination=sftp,
            status=BackupTransfer.TransferStatus.VERIFIED,
            remote_identifier="remote/copy",
            checksum_match=True,
            verified_at=timezone.now(),
        )
        with self.mocked_upload(
            content=content, record=record,
            put_error=GDriveError("drive down", retryable=True),
        ):
            summary = gdrive_service.process_drive_uploads(limit=10)
        self.assertEqual(summary["failed"], 1)
        drive_transfer.refresh_from_db()
        sftp_transfer.refresh_from_db()
        record.refresh_from_db()
        self.assertEqual(
            drive_transfer.status, BackupTransfer.TransferStatus.FAILED,
        )
        self.assertEqual(
            sftp_transfer.status, BackupTransfer.TransferStatus.VERIFIED,
        )
        self.assertEqual(sftp_transfer.remote_identifier, "remote/copy")
        self.assertIsNotNone(record.storage_path)

    def test_sftp_failure_does_not_corrupt_drive_records(self):
        """17: an SFTP failure leaves Drive transfer rows intact."""
        destination, _connection = self.enable_drive()
        sftp, _token = destination_service.register_destination(name="Ubuntu DR")
        content = b"drive-survives-sftp-payload"
        record, _path, drive_transfer = self.pending_upload(
            destination, content=content,
        )
        sftp_transfer = BackupTransfer.objects.create(
            backup=record, destination=sftp,
            status=BackupTransfer.TransferStatus.FAILED,
            failure_reason="agent offline",
            next_attempt_at=timezone.now() + timedelta(hours=1),
        )
        with self.mocked_upload(content=content, record=record):
            summary = gdrive_service.process_drive_uploads(limit=10)
        self.assertEqual(summary["verified"], 1)
        drive_transfer.refresh_from_db()
        sftp_transfer.refresh_from_db()
        self.assertEqual(
            drive_transfer.status, BackupTransfer.TransferStatus.VERIFIED,
        )
        self.assertEqual(
            sftp_transfer.status, BackupTransfer.TransferStatus.FAILED,
        )
        self.assertEqual(sftp_transfer.failure_reason, "agent offline")


# --------------------------------------------------------------------------- #
# 18, 19: retention + protection safety                                        #
# --------------------------------------------------------------------------- #
@override_settings(**GOOGLE_CONFIGURED)
class RetentionSafetyTests(DriveTestMixin, TestCase):
    def test_verified_drive_copy_satisfies_external_copy_rule(self):
        destination, _connection = self.enable_drive()
        record = self._expired_with_drive(destination, "BKP-GD-RET1")
        decision = retention_service.can_delete(record)
        self.assertTrue(decision.deletable)
        self.assertIn("Google Drive", decision.reason)

    def test_pending_drive_copy_blocks_local_deletion(self):
        destination, _connection = self.enable_drive()
        record, _path, transfer = self.pending_upload(
            destination, backup_id="BKP-GD-RET2", content=b"keep-me",
        )
        BackupRecord.objects.filter(pk=record.pk).update(
            created_at=timezone.now() - timedelta(days=30),
            backup_type=BackupRecord.BackupType.DAILY,
            schedule_period="2026-01-01",
        )
        record.refresh_from_db()
        decision = retention_service.can_delete(record)
        self.assertFalse(decision.deletable)
        self.assertIn("no verified external recovery copy", decision.reason.lower())
        transfer.refresh_from_db()
        self.assertEqual(
            transfer.status, BackupTransfer.TransferStatus.PENDING,
        )

    def test_failed_drive_copy_does_not_count_as_external_copy(self):
        destination, _connection = self.enable_drive()
        record, _path, transfer = self.pending_upload(
            destination, backup_id="BKP-GD-RET3", content=b"keep-me-2",
        )
        BackupRecord.objects.filter(pk=record.pk).update(
            created_at=timezone.now() - timedelta(days=30),
            backup_type=BackupRecord.BackupType.DAILY,
            schedule_period="2026-01-01",
        )
        record.refresh_from_db()
        transfer.status = BackupTransfer.TransferStatus.FAILED
        transfer.failure_reason = "upload failed"
        transfer.save()
        decision = retention_service.can_delete(record)
        self.assertFalse(decision.deletable)

    def test_protected_backup_never_deleted_even_with_verified_drive_copy(self):
        """19: protection outranks every external-copy condition."""
        destination, _connection = self.enable_drive()
        record = self._expired_with_drive(destination, "BKP-GD-RET4")
        record.mark_protected(reason="legal hold")
        decision = retention_service.can_delete(record)
        self.assertFalse(decision.deletable)
        self.assertIn("protected", decision.reason.lower())
        # And the local file is still on disk.
        self.assertTrue(
            Path(self.storage, record.storage_path).is_file(),
        )

    def _expired_with_drive(
        self, destination: BackupDestination, backup_id: str,
    ) -> BackupRecord:
        record, _path, transfer = self.pending_upload(
            destination, backup_id=backup_id, content=b"expired-copy",
        )
        BackupRecord.objects.filter(pk=record.pk).update(
            created_at=timezone.now() - timedelta(days=30),
            backup_type=BackupRecord.BackupType.DAILY,
            schedule_period="2026-01-01",
        )
        transfer.status = BackupTransfer.TransferStatus.VERIFIED
        transfer.verified_at = timezone.now()
        transfer.checksum_match = True
        transfer.remote_identifier = FILE_ID
        transfer.save()
        record.refresh_from_db()
        return record


# --------------------------------------------------------------------------- #
# 20, 21: access control                                                       #
# --------------------------------------------------------------------------- #
@override_settings(**GOOGLE_CONFIGURED)
class AccessControlTests(DriveTestMixin, TestCase):
    GET_NAMES = [
        "backup_management:gdrive_connect",
        "backup_management:gdrive_callback",
        "backup_management:gdrive_folder",
    ]
    POST_NAMES = [
        "backup_management:gdrive_toggle",
        "backup_management:gdrive_disconnect",
        "backup_management:gdrive_test",
        "backup_management:gdrive_folder_save",
    ]

    def test_student_get_rejected(self):
        student = make_user("ac_stu", User.Role.STUDENT)
        self.client.force_login(student)
        for name in self.GET_NAMES:
            with self.subTest(url=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 403)

    def test_student_post_rejected(self):
        student = make_user("ac_stu2", User.Role.STUDENT)
        self.client.force_login(student)
        for name in self.POST_NAMES:
            with self.subTest(url=name):
                response = self.client.post(reverse(name), {"action": "enable"})
                self.assertEqual(response.status_code, 403)

    def test_administrator_role_rejected(self):
        """20: only SUPER_ADMINISTRATOR may manage Google Drive."""
        admin = make_user("ac_admin", User.Role.ADMINISTRATOR)
        self.client.force_login(admin)
        for name in self.GET_NAMES + self.POST_NAMES:
            with self.subTest(url=name):
                method = self.client.get if name in self.GET_NAMES else self.client.post
                response = method(reverse(name), {"action": "enable"})
                self.assertEqual(response.status_code, 403)

    def test_anonymous_redirected_to_login(self):
        """21: unauthenticated users never reach the Drive endpoints."""
        for name in self.GET_NAMES + self.POST_NAMES:
            with self.subTest(url=name):
                method = self.client.get if name in self.GET_NAMES else self.client.post
                response = method(reverse(name), {"action": "enable"})
                self.assertEqual(response.status_code, 302)
                self.assertIn("login", response["Location"].lower())

    def test_super_administrator_allowed(self):
        superadmin = make_user("ac_super", User.Role.SUPER_ADMINISTRATOR)
        self.client.force_login(superadmin)
        response = self.client.get(
            reverse("backup_management:gdrive_connect"),
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("accounts.google.com", response["Location"])


# --------------------------------------------------------------------------- #
# 1 + 22: dashboard resilience / zero Google calls while rendering            #
# --------------------------------------------------------------------------- #
@override_settings(**GOOGLE_CONFIGURED)
class DashboardResilienceTests(DriveTestMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.superadmin = make_user("dr_super", User.Role.SUPER_ADMINISTRATOR)
        self.client.force_login(self.superadmin)

    def _assert_no_network(self):
        return patch.object(
            gdrive_client, "_http",
            side_effect=AssertionError("Google API call during page render!"),
        )

    def test_dashboard_renders_without_google_calls(self):
        with self._assert_no_network():
            response = self.client.get(
                reverse("backup_management:dashboard"),
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Google Drive")

    def test_destination_list_renders_without_google_calls(self):
        self.connect()
        with self._assert_no_network():
            response = self.client.get(
                reverse("backup_management:destination_list"),
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Google Drive Backup")
        self.assertContains(response, "superadmin@example.com")

    def test_dashboard_renders_when_environment_unconfigured(self):
        with override_settings(**GOOGLE_UNCONFIGURED):
            with self._assert_no_network():
                response = self.client.get(
                    reverse("backup_management:dashboard"),
                )
                destinations = self.client.get(
                    reverse("backup_management:destination_list"),
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(destinations.status_code, 200)
        self.assertContains(
            destinations, "GOOGLE_DRIVE_CLIENT_ID",
        )

    def test_dashboard_renders_when_connection_is_broken(self):
        destination, connection = self.connect()
        connection.is_connected = False
        connection.last_error = "authorization expired"
        connection.save()
        destination.is_enabled = True
        destination.save(update_fields=["is_enabled", "updated_at"])
        with self._assert_no_network():
            response = self.client.get(
                reverse("backup_management:dashboard"),
            )
        self.assertEqual(response.status_code, 200)

    def test_gdrive_stats_never_call_google(self):
        self.connect()
        with self._assert_no_network():
            stats = gdrive_service.dashboard_summary()
        self.assertTrue(stats["exists"])
