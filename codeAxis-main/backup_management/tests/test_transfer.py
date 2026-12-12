"""Transfer lifecycle, agent receipts and retry/backoff tests."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from backup_management.models import (
    BackupDestination,
    BackupRecord,
    BackupTransfer,
)
from backup_management.services import destination_service, transfer_service
from backup_management.services.transfer_service import TransferError

from .test_models import make_record


class TransferLifecycleTests(TestCase):
    def setUp(self):
        self.backup = make_record()
        self.destination = BackupDestination.objects.create(
            name="T Dest", config={"path": "/tmp/t"},
        )
        self.transfer = BackupTransfer.objects.create(
            backup=self.backup, destination=self.destination,
        )

    def test_claim_moves_to_transferring(self):
        claimed = transfer_service.claim_transfer(self.transfer)
        self.assertEqual(claimed.status, BackupTransfer.TransferStatus.TRANSFERRING)
        self.assertEqual(claimed.attempts, 1)
        self.assertIsNotNone(claimed.started_at)

    def test_claim_twice_rejected(self):
        transfer_service.claim_transfer(self.transfer)
        with self.assertRaises(TransferError):
            transfer_service.claim_transfer(self.transfer)

    def test_backoff_growth_capped(self):
        self.assertEqual(transfer_service.backoff_seconds(1), 60)
        self.assertEqual(transfer_service.backoff_seconds(2), 120)
        self.assertEqual(transfer_service.backoff_seconds(3), 240)
        self.assertEqual(transfer_service.backoff_seconds(50), 3600)

    def test_handle_failure_sets_backoff_and_alert(self):
        self.transfer.attempts = 2
        self.transfer.save(update_fields=["attempts"])
        transfer_service.handle_failure(self.transfer, "network drop")
        self.transfer.refresh_from_db()
        self.assertEqual(self.transfer.status, BackupTransfer.TransferStatus.FAILED)
        self.assertIsNotNone(self.transfer.next_attempt_at)
        from backup_management.models import BackupAlert

        self.assertTrue(
            BackupAlert.objects.filter(
                alert_type=BackupAlert.AlertType.TRANSFER_FAILED,
                dedup_key=f"TRANSFER_FAILED:{self.transfer.pk}",
            ).exists()
        )

    def test_receipt_success_marks_verified(self):
        transfer_service.claim_transfer(self.transfer)
        transfer_service.mark_transferred(self.transfer, bytes_sent=1024)
        verified = transfer_service.apply_agent_receipt(
            self.transfer,
            checksum=self.backup.sha256_encrypted,
            size_bytes=self.backup.final_size,
            nonce="n" * 24,
        )
        self.assertEqual(verified.status, BackupTransfer.TransferStatus.VERIFIED)
        self.assertTrue(verified.checksum_match)
        self.assertIsNotNone(verified.verified_at)
        self.destination.refresh_from_db()
        self.assertIsNotNone(self.destination.last_successful_transfer_at)
        self.backup.refresh_from_db()
        self.assertIsNotNone(self.backup.last_verified_at)

    def test_receipt_checksum_mismatch_fails(self):
        transfer_service.claim_transfer(self.transfer)
        with self.assertRaises(TransferError):
            transfer_service.apply_agent_receipt(
                self.transfer,
                checksum="b" * 64,
                size_bytes=self.backup.final_size,
                nonce="n" * 24,
            )
        self.transfer.refresh_from_db()
        self.assertEqual(self.transfer.status, BackupTransfer.TransferStatus.FAILED)
        self.assertFalse(self.transfer.checksum_match)

    def test_receipt_size_mismatch_fails(self):
        transfer_service.claim_transfer(self.transfer)
        with self.assertRaises(TransferError):
            transfer_service.apply_agent_receipt(
                self.transfer,
                checksum=self.backup.sha256_encrypted,
                size_bytes=999,
                nonce="n" * 24,
            )
        self.transfer.refresh_from_db()
        self.assertEqual(self.transfer.status, BackupTransfer.TransferStatus.FAILED)

    def test_replay_protection_same_nonce(self):
        transfer_service.claim_transfer(self.transfer)
        transfer_service.apply_agent_receipt(
            self.transfer,
            checksum=self.backup.sha256_encrypted,
            size_bytes=self.backup.final_size,
            nonce="replay-nonce-1234567890",
        )
        with self.assertRaises(TransferError):
            transfer_service.apply_agent_receipt(
                self.transfer,
                checksum=self.backup.sha256_encrypted,
                size_bytes=self.backup.final_size,
                nonce="replay-nonce-1234567890",
            )

    def test_stale_timestamp_rejected(self):
        transfer_service.claim_transfer(self.transfer)
        stale = (timezone.now() - timedelta(hours=2)).isoformat()
        with self.assertRaises(TransferError):
            transfer_service.apply_agent_receipt(
                self.transfer,
                checksum=self.backup.sha256_encrypted,
                size_bytes=self.backup.final_size,
                nonce="fresh-nonce-1234567890",
                received_at=stale,
            )

    def test_short_nonce_rejected(self):
        transfer_service.claim_transfer(self.transfer)
        with self.assertRaises(TransferError):
            transfer_service.apply_agent_receipt(
                self.transfer,
                checksum=self.backup.sha256_encrypted,
                size_bytes=self.backup.final_size,
                nonce="short",
            )

    def test_retry_after_failure(self):
        self.transfer.status = BackupTransfer.TransferStatus.FAILED
        self.transfer.save(update_fields=["status"])
        retried = transfer_service.retry_transfer(self.transfer)
        self.assertEqual(retried.status, BackupTransfer.TransferStatus.PENDING)
        self.assertIsNone(retried.next_attempt_at)

    def test_retry_verified_rejected(self):
        self.transfer.status = BackupTransfer.TransferStatus.VERIFIED
        self.transfer.save(update_fields=["status"])
        with self.assertRaises(TransferError):
            transfer_service.retry_transfer(self.transfer)

    def test_pending_transfers_filter(self):
        transfer_service.claim_transfer(self.transfer)
        # TRANSFERRING is not pending.
        self.assertEqual(transfer_service.pending_transfers().count(), 0)
        self.transfer.status = BackupTransfer.TransferStatus.PENDING
        self.transfer.save(update_fields=["status"])
        self.assertEqual(transfer_service.pending_transfers().count(), 1)
        # Future retry not yet due.
        self.transfer.next_attempt_at = timezone.now() + timedelta(hours=1)
        self.transfer.save(update_fields=["next_attempt_at"])
        self.assertEqual(transfer_service.pending_transfers().count(), 0)

    def test_transfer_summary(self):
        summary = transfer_service.transfer_summary(self.backup)
        self.assertEqual(summary["overall"], BackupTransfer.TransferStatus.PENDING)
        self.assertEqual(summary["total"], 1)


class AgentReceiptApiTests(TestCase):
    """End-to-end receipt submission through the HTTP API."""

    def setUp(self):
        from backup_management.services.destination_service import (
            register_destination,
        )

        self.destination, self.token = register_destination(name="API Receipt")
        self.backup = make_record()
        self.transfer = BackupTransfer.objects.create(
            backup=self.backup, destination=self.destination,
        )

    def _auth(self):
        return {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}

    def test_claim_then_receipt_flow(self):
        response = self.client.post(
            f"/system/backups/api/agent/transfers/{self.transfer.pk}/claim/",
            data="{}", content_type="application/json", **self._auth(),
        )
        self.assertEqual(response.status_code, 200)
        self.transfer.refresh_from_db()
        self.assertEqual(self.transfer.status, BackupTransfer.TransferStatus.TRANSFERRING)

        response = self.client.post(
            f"/system/backups/api/agent/transfers/{self.transfer.pk}/receipt/",
            data=(
                '{"checksum": "%s", "size_bytes": %d, '
                '"nonce": "api-nonce-1234567890", '
                '"received_at": "%s"}'
            ) % (
                self.backup.sha256_encrypted,
                self.backup.final_size,
                timezone.now().isoformat(),
            ),
            content_type="application/json",
            **self._auth(),
        )
        self.assertEqual(response.status_code, 200)
        self.transfer.refresh_from_db()
        self.assertEqual(self.transfer.status, BackupTransfer.TransferStatus.VERIFIED)

    def test_wrong_destination_transfer_rejected(self):
        other_backup = make_record(backup_id="BKP-OTHER")
        other_dest = BackupDestination.objects.create(name="Other", config={})
        other_transfer = BackupTransfer.objects.create(
            backup=other_backup, destination=other_dest,
        )
        response = self.client.post(
            f"/system/backups/api/agent/transfers/{other_transfer.pk}/receipt/",
            data=(
                '{"checksum": "%s", "size_bytes": 1, "nonce": "x"}'
            ) % (other_backup.sha256_encrypted,),
            content_type="application/json",
            **self._auth(),
        )
        # Destination mismatch -> 404 for this device.
        self.assertEqual(response.status_code, 404)

    def test_pending_listing_shape(self):
        response = self.client.get(
            "/system/backups/api/agent/backups/pending/", **self._auth(),
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("pending", payload)
        item = payload["pending"][0]
        for key in ("transfer_id", "filename", "size_bytes", "sha256"):
            self.assertIn(key, item)
        # Never leak storage internals beyond the chroot-relative path.
        self.assertNotIn("password", str(payload).lower())
