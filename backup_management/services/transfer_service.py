"""Per-destination transfer lifecycle with retries and receipts.

State machine (per BackupTransfer):

    PENDING -> TRANSFERRING -> TRANSFERRED -> VERIFIED
        \\__________ FAILED (retryable with exponential backoff) _____/

A backup is never marked Verified because an SFTP copy "looked fine":
only an authenticated agent receipt that matches the server-side checksum
and size transitions the transfer to VERIFIED.
"""
from __future__ import annotations

import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from audit.services import log_audit

from ..models import BackupDestination, BackupRecord, BackupTransfer
from .alert_service import raise_alert

# Receipts older than this are rejected (clock-skew tolerance).
RECEIPT_MAX_AGE_SECONDS = 300
BASE_BACKOFF_SECONDS = 60
MAX_BACKOFF_SECONDS = 3600


class TransferError(RuntimeError):
    """Receipt/transfer validation failure (message safe for clients)."""


def backoff_seconds(attempts: int) -> int:
    return min(BASE_BACKOFF_SECONDS * (2 ** max(attempts - 1, 0)), MAX_BACKOFF_SECONDS)


def pending_transfers(destination: BackupDestination | None = None):
    """Transfers eligible for agent pickup (PENDING and due for retry)."""
    from django.db.models import Q

    now = timezone.now()
    qs = BackupTransfer.objects.filter(
        status=BackupTransfer.TransferStatus.PENDING,
        backup__creation_status=BackupRecord.CreationStatus.COMPLETED,
    ).filter(
        Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now)
    ).select_related("backup", "destination")
    if destination is not None:
        qs = qs.filter(destination=destination)
    return qs


def claim_transfer(transfer: BackupTransfer) -> BackupTransfer:
    """Atomically move PENDING/FAILED -> TRANSFERRING (single worker)."""
    with transaction.atomic():
        locked = BackupTransfer.objects.select_for_update().get(pk=transfer.pk)
        if locked.status not in (
            BackupTransfer.TransferStatus.PENDING,
            BackupTransfer.TransferStatus.FAILED,
        ):
            raise TransferError(
                f"Transfer is not claimable (status={locked.status})."
            )
        locked.status = BackupTransfer.TransferStatus.TRANSFERRING
        locked.started_at = locked.started_at or timezone.now()
        locked.attempts += 1
        locked.failure_reason = ""
        locked.save(update_fields=["status", "started_at", "attempts", "failure_reason"])
        return locked


def mark_transferred(
    transfer: BackupTransfer, *, remote_identifier: str = "", bytes_sent: int = 0
) -> BackupTransfer:
    transfer.status = BackupTransfer.TransferStatus.TRANSFERRED
    transfer.completed_at = timezone.now()
    transfer.remote_identifier = remote_identifier or transfer.remote_identifier
    transfer.transferred_bytes = bytes_sent or transfer.transferred_bytes
    transfer.save(update_fields=[
        "status", "completed_at", "remote_identifier", "transferred_bytes",
    ])
    return transfer


def handle_failure(transfer: BackupTransfer, reason: str) -> BackupTransfer:
    """Record a retryable failure with exponential backoff."""
    from core.backups import scrub_error

    transfer.status = BackupTransfer.TransferStatus.FAILED
    transfer.failure_reason = scrub_error(reason)[:2000]
    transfer.next_attempt_at = timezone.now() + timedelta(
        seconds=backoff_seconds(transfer.attempts + 1)
    )
    transfer.save(update_fields=["status", "failure_reason", "next_attempt_at"])
    raise_alert(
        alert_type="TRANSFER_FAILED",
        severity="WARNING",
        message=(
            f"Transfer of {transfer.backup.backup_id} to "
            f"{transfer.destination.name} failed: {transfer.failure_reason[:300]}"
        ),
        backup=transfer.backup,
        destination=transfer.destination,
        dedup_key=f"TRANSFER_FAILED:{transfer.pk}",
    )
    log_audit(
        action="TRANSFER_FAILED",
        entity=transfer,
        description=(
            f"Transfer {transfer.pk} of {transfer.backup.backup_id} to "
            f"{transfer.destination.name} failed."
        ),
        new_value={"failure_reason": transfer.failure_reason[:400]},
        result_status="FAILURE",
    )
    return transfer


def apply_agent_receipt(
    transfer: BackupTransfer,
    *,
    checksum: str,
    size_bytes: int,
    nonce: str,
    received_at: str | None = None,
) -> BackupTransfer:
    """Validate an authenticated agent receipt and mark VERIFIED.

    The server independently checks: transfer state, checksum match,
    size match, timestamp freshness and nonce single-use (replay
    protection). The agent's claim alone is never trusted.
    """
    now = timezone.now()

    if transfer.status not in (
        BackupTransfer.TransferStatus.TRANSFERRING,
        BackupTransfer.TransferStatus.TRANSFERRED,
        BackupTransfer.TransferStatus.PENDING,
    ):
        raise TransferError(f"Transfer not awaiting verification ({transfer.status}).")

    if not nonce or len(nonce) < 16:
        raise TransferError("Receipt nonce is missing or too short.")

    if received_at:
        try:
            from django.utils.dateparse import parse_datetime

            stamp = parse_datetime(received_at)
            if stamp is not None and timezone.is_naive(stamp):
                stamp = timezone.make_aware(stamp)
            if stamp is not None:
                age = abs((now - stamp).total_seconds())
                if age > RECEIPT_MAX_AGE_SECONDS:
                    raise TransferError("Receipt timestamp is outside the accepted window.")
        except TransferError:
            raise
        except Exception:  # noqa: BLE001 - unparseable timestamp rejected
            raise TransferError("Receipt timestamp is not a valid datetime.") from None

    record = transfer.backup
    expected = (record.sha256_encrypted or "").lower()
    if not expected:
        raise TransferError("Server has no recorded checksum for this backup.")
    if (checksum or "").lower() != expected:
        transfer.checksum_match = False
        handle_failure(transfer, "Agent checksum does not match server checksum.")
        raise TransferError("Checksum mismatch; transfer marked failed.")
    if record.final_size is not None and int(size_bytes) != int(record.final_size):
        transfer.checksum_match = False
        handle_failure(transfer, "Agent file size does not match server record.")
        raise TransferError("Size mismatch; transfer marked failed.")

    with transaction.atomic():
        locked = BackupTransfer.objects.select_for_update().get(pk=transfer.pk)
        if locked.receipt_nonce:
            raise TransferError("Receipt already processed.")
        if locked.status == BackupTransfer.TransferStatus.VERIFIED:
            raise TransferError("Transfer already verified.")

        locked.status = BackupTransfer.TransferStatus.VERIFIED
        locked.verified_at = timezone.now()
        locked.completed_at = locked.completed_at or timezone.now()
        locked.checksum_match = True
        locked.receipt_nonce = nonce[:64]
        locked.agent_receipt_reference = secrets.token_hex(8)
        locked.transferred_bytes = int(size_bytes)
        locked.failure_reason = ""
        locked.save(update_fields=[
            "status", "verified_at", "completed_at", "checksum_match",
            "receipt_nonce", "agent_receipt_reference", "transferred_bytes",
            "failure_reason",
        ])

    # Update destination-level rollups.
    destination = transfer.destination
    destination.last_successful_transfer_at = timezone.now()
    destination.last_sync_at = timezone.now()
    destination.connection_status = BackupDestination.ConnectionStatus.ONLINE
    destination.last_connection_error = ""
    destination.save(update_fields=[
        "last_successful_transfer_at", "last_sync_at",
        "connection_status", "last_connection_error",
    ])

    # When every enabled destination has verified this backup, mark the
    # backup's last_verified_at (already set locally; refresh timestamp).
    remaining = record.transfers.exclude(
        status=BackupTransfer.TransferStatus.VERIFIED
    ).filter(destination__is_enabled=True).count()
    if remaining == 0:
        record.last_verified_at = timezone.now()
        record.save(update_fields=["last_verified_at"])

    log_audit(
        action="TRANSFER_VERIFIED",
        entity=locked,
        description=(
            f"Agent receipt verified {record.backup_id} on "
            f"{destination.name} (checksum match)."
        ),
        new_value={
            "destination": destination.name,
            "size_bytes": int(size_bytes),
        },
    )
    return locked


def retry_transfer(transfer: BackupTransfer, *, request=None) -> BackupTransfer:
    """Super-admin triggered retry: reset to PENDING immediately."""
    if transfer.status == BackupTransfer.TransferStatus.VERIFIED:
        raise TransferError("Verified transfers cannot be retried.")
    transfer.status = BackupTransfer.TransferStatus.PENDING
    transfer.next_attempt_at = None
    transfer.failure_reason = ""
    transfer.save(update_fields=["status", "next_attempt_at", "failure_reason"])
    log_audit(
        action="TRANSFER_RETRIED",
        request=request,
        entity=transfer,
        description=(
            f"Manual retry queued for {transfer.backup.backup_id} -> "
            f"{transfer.destination.name}."
        ),
    )
    return transfer


def transfer_summary(record: BackupRecord) -> dict:
    transfers = list(record.transfers.select_related("destination"))
    statuses = [t.status for t in transfers]
    if not transfers:
        overall = "NO_DESTINATION"
    elif all(s == BackupTransfer.TransferStatus.VERIFIED for s in statuses):
        overall = BackupTransfer.TransferStatus.VERIFIED
    elif any(s == BackupTransfer.TransferStatus.TRANSFERRING for s in statuses):
        overall = BackupTransfer.TransferStatus.TRANSFERRING
    elif any(s == BackupTransfer.TransferStatus.FAILED for s in statuses):
        overall = BackupTransfer.TransferStatus.FAILED
    elif any(s == BackupTransfer.TransferStatus.TRANSFERRED for s in statuses):
        overall = BackupTransfer.TransferStatus.TRANSFERRED
    else:
        overall = BackupTransfer.TransferStatus.PENDING
    return {
        "overall": overall,
        "total": len(transfers),
        "verified": statuses.count(BackupTransfer.TransferStatus.VERIFIED),
        "pending": statuses.count(BackupTransfer.TransferStatus.PENDING),
        "failed": statuses.count(BackupTransfer.TransferStatus.FAILED),
        "transfers": transfers,
    }
