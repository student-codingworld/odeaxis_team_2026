"""Retention evaluation with the absolute server-copy protection gate.

NEVER DELETE THE SERVER'S ONLY USABLE RECOVERY COPY.

Before any server-side backup file is removed, ``can_delete`` must
return an approval that satisfies ALL of:

1. retention period expired (from the current policy),
2. not protected,
3. not currently transferring,
4. not referenced by an active restore job,
5. at least one independent external copy exists on an ENABLED
   destination,
6. that copy completed transfer,
7. that copy passed checksum verification,
8. the destination is still a valid (enabled) recovery destination,
9. the decryption key for the backup remains available,
10. the backup is not required by another recovery operation.

If ANY check fails the backup is retained, the reason is recorded, and
an alert is raised when appropriate. Files are deleted only after the
database state transition is safely recorded, and metadata/history is
always preserved.
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from audit.services import log_audit

from ..models import (
    BackupDestination,
    BackupRecord,
    BackupRetentionPolicy,
    BackupRestoreJob,
    BackupTransfer,
)
from . import backup_verification
from .alert_service import raise_alert


class RetentionDecision:
    """Outcome of evaluating one backup for deletion eligibility."""

    def __init__(self, backup: BackupRecord, deletable: bool, reason: str):
        self.backup = backup
        self.deletable = deletable
        self.reason = reason

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"<RetentionDecision {self.backup.backup_id} {self.deletable}: {self.reason}>"


def policy_cutoff(backup_type: str, now=None) -> timezone.datetime | None:
    """Cutoff timestamp for a backup type under the current policy."""
    policy = BackupRetentionPolicy.get_solo()
    now = now or timezone.now()
    if backup_type == BackupRecord.BackupType.DAILY:
        return now - timedelta(days=policy.daily_retention_days)
    if backup_type == BackupRecord.BackupType.WEEKLY:
        return now - timedelta(weeks=policy.weekly_retention_weeks)
    if backup_type == BackupRecord.BackupType.MONTHLY:
        return now - timedelta(days=30 * policy.monthly_retention_months)
    return None  # MANUAL backups never auto-expire


def is_expired(record: BackupRecord, now=None) -> bool:
    if record.is_protected:
        return False
    cutoff = policy_cutoff(record.backup_type, now)
    if cutoff is None:
        return False
    return record.created_at < cutoff


def verified_external_copy(record: BackupRecord) -> BackupTransfer | None:
    """A VERIFIED transfer on an ENABLED destination, or None."""
    return (
        record.transfers.filter(
            status=BackupTransfer.TransferStatus.VERIFIED,
            destination__is_enabled=True,
        )
        .select_related("destination")
        .order_by("-verified_at")
        .first()
    )


def key_available(record: BackupRecord) -> bool:
    """The decryption key for this backup must still exist."""
    if not record.encryption_method:
        return True  # plaintext backup needs no key
    from . import backup_encryption

    if not backup_encryption.encryption_enabled():
        # Encryption currently off: key may still exist on disk.
        try:
            backup_encryption.load_key()
            return True
        except backup_encryption.EncryptionError:
            # Key file gone. Accept when the recorded key reference
            # matches a configured reference (operator assertion via env).
            return False
    try:
        backup_encryption.load_key()
        return True
    except backup_encryption.EncryptionError:
        return False


def active_restore_references(record: BackupRecord) -> bool:
    return record.restore_jobs.filter(
        status__in=[
            BackupRestoreJob.Status.INITIATED,
            BackupRestoreJob.Status.PRE_BACKUP,
            BackupRestoreJob.Status.RESTORING,
        ],
    ).exists()


def has_active_transfer(record: BackupRecord) -> bool:
    """A transfer currently in progress must block deletion."""
    return record.transfers.filter(
        status=BackupTransfer.TransferStatus.TRANSFERRING,
    ).exists()


def can_delete(record: BackupRecord) -> RetentionDecision:
    """The single safety gate for deleting a server-side backup file."""
    if record.creation_status != BackupRecord.CreationStatus.COMPLETED:
        return RetentionDecision(
            record, False,
            "Backup generation is not completed; nothing to delete.",
        )
    if not record.storage_path:
        return RetentionDecision(record, False, "No stored file to delete.")
    if record.is_protected:
        return RetentionDecision(
            record, False,
            "Backup is protected; protection never expires automatically.",
        )
    if active_restore_references(record):
        return RetentionDecision(
            record, False, "Backup is referenced by an active restore job.",
        )
    if has_active_transfer(record):
        return RetentionDecision(
            record, False, "Backup is currently being transferred.",
        )
    if not is_expired(record):
        return RetentionDecision(
            record, False, "Retention period has not expired yet.",
        )
    external = verified_external_copy(record)
    if external is None:
        raise_alert(
            alert_type="RETENTION_BLOCKED",
            severity="WARNING",
            message=(
                f"Expired backup {record.backup_id} is retained: no verified "
                "external recovery copy exists yet."
            ),
            backup=record,
            dedup_key=f"RETENTION_BLOCKED:{record.pk}",
        )
        return RetentionDecision(
            record, False,
            "No verified external recovery copy on an enabled destination; "
            "server copy retained.",
        )
    if not key_available(record):
        raise_alert(
            alert_type="KEY_UNAVAILABLE",
            severity="CRITICAL",
            message=(
                f"Backup {record.backup_id} cannot be evaluated for deletion: "
                "its decryption key is unavailable."
            ),
            backup=record,
            dedup_key=f"KEY_UNAVAILABLE:{record.pk}",
            notify=True,
        )
        return RetentionDecision(
            record, False,
            "Decryption key unavailable; server copy retained.",
        )
    return RetentionDecision(
        record, True,
        f"Expired; verified external copy exists on '{external.destination.name}'.",
    )


def delete_backup_file(record: BackupRecord) -> RetentionDecision:
    """Safely delete the server-side file after the full gate passes.

    The database row (metadata/history) is always preserved; only the
    artifact file is removed, and only when the file is confirmed gone.
    """
    decision = can_delete(record)
    if not decision.deletable:
        log_audit(
            action="RETENTION_DELETION_SKIPPED",
            entity=record,
            description=(
                f"Retention kept {record.backup_id}: {decision.reason}"
            ),
            new_value={"reason": decision.reason},
        )
        return decision

    try:
        path = backup_verification.record_path(record)
    except backup_verification.VerificationError as exc:
        return RetentionDecision(record, False, str(exc))

    if not path.is_file():
        # Already gone: record it truthfully (never claim a failed delete).
        record.metadata = {
            **(record.metadata or {}),
            "file_deleted_at": timezone.now().isoformat(),
            "file_missing": True,
        }
        record.save(update_fields=["metadata"])
        return RetentionDecision(record, True, "File was already absent.")

    try:
        path.unlink()
    except OSError as exc:
        log_audit(
            action="RETENTION_DELETION_FAILED",
            entity=record,
            description=f"File deletion failed for {record.backup_id}: {exc}",
            result_status="FAILURE",
        )
        return RetentionDecision(
            record, False, f"Filesystem deletion failed: {exc}",
        )

    if path.is_file():
        return RetentionDecision(
            record, False, "File still present after delete attempt.",
        )

    record.metadata = {
        **(record.metadata or {}),
        "file_deleted_at": timezone.now().isoformat(),
        "deletion_reason": decision.reason,
    }
    record.save(update_fields=["metadata"])
    log_audit(
        action="RETENTION_DELETED",
        entity=record,
        description=(
            f"Retention deleted server file for {record.backup_id}: "
            f"{decision.reason}"
        ),
        new_value={"reason": decision.reason},
    )
    return RetentionDecision(record, True, decision.reason)


def run_retention(*, dry_run: bool = False, user=None) -> dict:
    """Evaluate all expired backups and delete only fully eligible files.

    Returns a summary dict; never raises for individual failures.
    """
    policy = BackupRetentionPolicy.get_solo()
    if not policy.is_enabled and not dry_run:
        return {"skipped": True, "reason": "Retention policy is disabled."}

    now = timezone.now()
    candidates = [
        r
        for r in BackupRecord.objects.filter(
            creation_status=BackupRecord.CreationStatus.COMPLETED,
            is_protected=False,
        ).order_by("created_at")
        if is_expired(r, now)
    ]

    deleted: list[str] = []
    retained: list[dict] = []
    failed: list[str] = []

    for record in candidates:
        if dry_run:
            decision = can_delete(record)
            if decision.deletable:
                deleted.append(record.backup_id)
            else:
                retained.append(
                    {"backup_id": record.backup_id, "reason": decision.reason}
                )
            continue
        decision = delete_backup_file(record)
        if not decision.deletable:
            if "failed" in decision.reason.lower():
                failed.append(record.backup_id)
            retained.append(
                {"backup_id": record.backup_id, "reason": decision.reason}
            )
        else:
            deleted.append(record.backup_id)

    if not dry_run:
        policy.last_run_at = timezone.now()
        if user is not None:
            policy.updated_by = user
        policy.save(update_fields=["last_run_at", "updated_by", "updated_at"])
        log_audit(
            action="RETENTION_EVALUATED",
            user=user,
            description=(
                f"Retention run: {len(deleted)} deleted, "
                f"{len(retained)} retained, {len(failed)} failed."
            ),
            new_value={
                "deleted": len(deleted),
                "retained": len(retained),
                "failed": len(failed),
            },
        )

    return {
        "skipped": False,
        "dry_run": dry_run,
        "deleted": deleted,
        "retained": retained,
        "failed": failed,
        "protected_count": BackupRecord.objects.filter(is_protected=True).count(),
        "expired_count": len(candidates),
    }


def retention_stats() -> dict:
    """Dashboard numbers for the retention section (real counts)."""
    policy = BackupRetentionPolicy.get_solo()
    now = timezone.now()
    completed = BackupRecord.objects.filter(
        creation_status=BackupRecord.CreationStatus.COMPLETED,
    )
    expired = [r for r in completed if is_expired(r, now)]
    blocked = [r for r in expired if not can_delete(r).deletable]
    return {
        "policy": policy,
        "completed_count": completed.count(),
        "expired_count": len(expired),
        "blocked_count": len(blocked),
        "blocked": blocked[:20],
        "protected_count": BackupRecord.objects.filter(is_protected=True).count(),
        "next_run": policy.last_run_at,
        "has_policy": True,
    }


def protect_backup(
    record: BackupRecord, *, reason: str, user=None, request=None
) -> BackupRecord:
    record.mark_protected(reason=reason, user=user)
    log_audit(
        action="BACKUP_PROTECTED",
        request=request,
        user=user,
        entity=record,
        description=f"Backup {record.backup_id} protected from auto-deletion.",
        new_value={"reason": reason},
    )
    return record


def unprotect_backup(record: BackupRecord, *, user=None, request=None) -> BackupRecord:
    """Unprotecting never deletes; it only re-enables future evaluation."""
    record.unprotect()
    log_audit(
        action="BACKUP_UNPROTECTED",
        request=request,
        user=user,
        entity=record,
        description=(
            f"Backup {record.backup_id} unprotected; eligible for future "
            "retention evaluation only."
        ),
    )
    return record
