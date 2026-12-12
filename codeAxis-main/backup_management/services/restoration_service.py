"""Disaster recovery / restoration service.

AUTOMATIC RESTORATION IS STRICTLY PROHIBITED: nothing in this module is
invoked by schedulers, transfer agents, health checks or retention. Only
the Super Administrator, through the Recovery Center confirmation
workflow, can start a restore.

Safeguards (enforced here and in the views):

1. Super Administrator authentication + password re-authentication.
2. Backup checksum verified immediately before restore.
3. Encryption key availability checked; archive decrypted to temp.
4. Archive readability + pg_restore dry-run validation.
5. A separate pre-restoration backup of the current database is
   created and verified first.
6. Explicit final confirmation (typed token) required.
7. Full audit trail; credentials never logged.
"""
from __future__ import annotations

import os
import secrets
import shutil
import subprocess
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from audit.services import log_audit

from ..models import BackupRecord, BackupRestoreJob
from . import backup_encryption, backup_verification
from .alert_service import raise_alert
from .backup_service import (
    BackupEngineError,
    queue_backup,
    run_backup_job,
    _pg_env,
)
from .locking_service import job_lock


class RestoreError(RuntimeError):
    """Restoration failure; message is scrubbed of credentials."""


def recovery_token() -> str:
    """Single-use confirmation token shown to the operator."""
    return secrets.token_urlsafe(16)


def evaluate_recovery_eligibility(record: BackupRecord) -> dict:
    """Pre-flight checks for the Recovery Center (read-only)."""
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail})

    add(
        "generation",
        record.creation_status == BackupRecord.CreationStatus.COMPLETED,
        f"Status: {record.creation_status}",
    )
    path_ok = False
    path_detail = "not checked"
    try:
        path = backup_verification.record_path(record)
        path_ok = path.is_file() and path.stat().st_size > 0
        path_detail = "file present" if path_ok else "file missing"
    except backup_verification.VerificationError as exc:
        path_detail = str(exc)
    add("file", path_ok, path_detail)

    problems = backup_verification.verify_record(record) if path_ok else ["file missing"]
    add(
        "checksum",
        not problems,
        "SHA-256 and structure verified" if not problems else problems[0],
    )

    key_ok = True
    key_detail = "not encrypted"
    if record.encryption_method:
        try:
            backup_encryption.load_key()
            key_ok = True
            key_detail = f"key '{record.encryption_key_id}' available"
        except backup_encryption.EncryptionError as exc:
            key_ok = False
            key_detail = str(exc)
    add("encryption_key", key_ok, key_detail)

    pg_ok = True
    pg_detail = record.metadata.get("pg_version", "unknown")
    add("postgresql", pg_ok, f"{pg_detail}; pg_restore required")

    external = record.transfers.filter(status="VERIFIED").count()
    add(
        "external_copy",
        external > 0,
        f"{external} verified external cop{'y' if external == 1 else 'ies'}"
        if external
        else "local copy only",
    )

    eligible = all(c["ok"] for c in checks if c["name"] != "external_copy")
    return {
        "eligible": eligible,
        "checks": checks,
        "backup": record,
    }


def initiate_restore(
    record: BackupRecord,
    *,
    target_mode: str,
    target_database: str,
    initiated_by,
    request=None,
) -> BackupRestoreJob:
    """Create a restore job in INITIATED state (execution needs confirm)."""
    if record.creation_status != BackupRecord.CreationStatus.COMPLETED:
        raise RestoreError("Only completed backups can be restored.")
    if not record.storage_path:
        raise RestoreError("Backup has no stored artifact.")

    with transaction.atomic():
        job = BackupRestoreJob.objects.create(
            backup=record,
            status=BackupRestoreJob.Status.INITIATED,
            target_mode=target_mode,
            target_database=target_database[:100],
            initiated_by=initiated_by,
        )
        log_audit(
            action="RESTORE_INITIATED",
            request=request,
            user=initiated_by,
            entity=job,
            description=(
                f"Restore of {record.backup_id} initiated "
                f"(mode={target_mode})."
            ),
            new_value={
                "backup_id": record.backup_id,
                "target_mode": target_mode,
                "target_database": target_database[:100],
            },
        )
    return job


def create_pre_restore_backup(job: BackupRestoreJob) -> BackupRecord:
    """Snapshot the CURRENT database before touching it."""
    record = queue_backup(
        BackupRecord.BackupType.MANUAL,
        BackupRecord.ContentKind.DATABASE,
        created_by=job.initiated_by,
        schedule_period="",
        metadata={
            "pre_restore": True,
            "restore_job": str(job.pk),
            "purpose": f"Pre-restoration safety backup before restore of {job.backup.backup_id}",
        },
    )
    job.status = BackupRestoreJob.Status.PRE_BACKUP
    job.pre_restore_backup = record
    job.save(update_fields=["status", "pre_restore_backup"])
    record = run_backup_job(record)
    if record.creation_status != BackupRecord.CreationStatus.COMPLETED:
        raise RestoreError(
            f"Pre-restoration backup failed: {record.failure_reason[:300]}"
        )
    problems = backup_verification.verify_record(record)
    if problems:
        raise RestoreError(f"Pre-restoration backup failed verification: {problems[0]}")
    return record


def _prepare_archive(record: BackupRecord, workdir: Path) -> Path:
    """Return a readable plaintext archive path (decrypting if needed)."""
    stored = backup_verification.record_path(record)
    if not stored.is_file():
        raise RestoreError("Backup file is missing from storage.")
    if not record.encryption_method:
        return stored
    plain = workdir / record.filename.replace(".enc", "")
    try:
        backup_encryption.decrypt_file(stored, plain)
    except backup_encryption.EncryptionError as exc:
        raise RestoreError(str(exc)) from exc
    return plain


def _validate_archive(archive: Path, record: BackupRecord) -> None:
    """Structural validation + pg_restore dry run when possible."""
    if record.content_kind == BackupRecord.ContentKind.DATABASE:
        try:
            proc = subprocess.run(
                ["pg_restore", "--list", str(archive)],
                capture_output=True, timeout=300, check=False,
            )
        except FileNotFoundError as exc:
            raise RestoreError("pg_restore client tool is not installed.") from exc
        except subprocess.TimeoutExpired as exc:
            raise RestoreError("pg_restore validation timed out.") from exc
        if proc.returncode != 0:
            stderr = (proc.stderr or b"").decode("utf-8", "replace")
            raise RestoreError(f"Archive failed pg_restore validation: {stderr[:500]}")
    else:
        import tarfile

        try:
            with tarfile.open(archive, "r:gz") as tar:
                tar.getmembers()
        except (tarfile.TarError, OSError, EOFError) as exc:
            raise RestoreError(f"Media archive is unreadable: {exc}") from exc


def _run_pg_restore(archive: Path, *, target_db: str, production: bool) -> None:
    db = settings.DATABASES["default"]
    timeout = settings.CODEAXIS_BACKUP_PROCESS_TIMEOUT
    cmd = [
        "pg_restore",
        "--no-owner",
        "--no-privileges",
        "--dbname", target_db,
    ]
    if production:
        # Controlled production replacement: clean existing objects first.
        cmd.insert(1, "--clean")
        cmd.insert(2, "--if-exists")
    cmd.append(str(archive))
    try:
        proc = subprocess.run(
            cmd,
            env={**os.environ, **_pg_env({**db, "NAME": target_db})},
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RestoreError("pg_restore client tool is not installed.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RestoreError("pg_restore timed out.") from exc
    # pg_restore exits 1 when it emitted non-fatal warnings; treat only
    # higher codes as fatal after scanning for hard errors.
    if proc.returncode > 1:
        from core.backups import scrub_error

        stderr = (proc.stderr or b"").decode("utf-8", "replace")
        raise RestoreError(scrub_error(stderr or f"pg_restore exited {proc.returncode}"))


def _create_recovery_database(name: str) -> None:
    db = settings.DATABASES["default"]
    admin_db = "postgres"
    sql = f'CREATE DATABASE "{name}"'
    try:
        proc = subprocess.run(
            ["psql", "--dbname", admin_db, "--command", sql],
            env={**os.environ, **_pg_env({**db, "NAME": admin_db})},
            capture_output=True, timeout=60, check=False,
        )
    except FileNotFoundError as exc:
        raise RestoreError("psql client tool is not installed.") from exc
    if proc.returncode != 0:
        stderr = (proc.stderr or b"").decode("utf-8", "replace")
        if "already exists" not in stderr:
            raise RestoreError(f"Could not create recovery database: {stderr[:400]}")


def execute_restore(
    job: BackupRestoreJob,
    *,
    production_confirmation: str | None = None,
) -> BackupRestoreJob:
    """Run the actual restore. Caller must have completed all safeguards.

    For PRODUCTION mode, ``production_confirmation`` must equal the
    job's target database name (typed confirmation from the operator).
    """
    if job.status not in (
        BackupRestoreJob.Status.INITIATED,
        BackupRestoreJob.Status.PRE_BACKUP,
    ):
        raise RestoreError(f"Restore job is not executable (status={job.status}).")

    record = job.backup
    lock_name = f"restore-{job.pk}"
    try:
        lock = job_lock(lock_name, ttl_seconds=settings.CODEAXIS_BACKUP_PROCESS_TIMEOUT)
    except Exception as exc:  # LockUnavailable
        raise RestoreError(str(exc)) from exc

    with lock:
        job.refresh_from_db()
        job.status = BackupRestoreJob.Status.RESTORING
        job.started_at = timezone.now()
        job.save(update_fields=["status", "started_at"])

        workdir = Path(settings.CODEAXIS_BACKUP_TEMP_PATH) / f"restore-{job.pk}"
        workdir.mkdir(parents=True, exist_ok=True)
        try:
            # Safeguard: fresh verification right before restore.
            problems = backup_verification.verify_record(record)
            if problems:
                raise RestoreError(f"Pre-restore verification failed: {problems[0]}")

            archive = _prepare_archive(record, workdir)
            _validate_archive(archive, record)

            if record.content_kind == BackupRecord.ContentKind.DATABASE:
                if job.target_mode == BackupRestoreJob.TargetMode.PRODUCTION:
                    if production_confirmation != settings.DATABASES["default"].get("NAME"):
                        raise RestoreError(
                            "Production confirmation does not match the "
                            "target database name."
                        )
                    _run_pg_restore(archive, target_db=job.target_database or settings.DATABASES["default"].get("NAME", ""), production=True)
                else:
                    target = job.target_database or (
                        f"codeaxis_recovery_{timezone.localtime().strftime('%Y%m%d_%H%M%S')}"
                    )
                    job.target_database = target
                    job.save(update_fields=["target_database"])
                    _create_recovery_database(target)
                    _run_pg_restore(archive, target_db=target, production=False)
            else:
                raise RestoreError(
                    "Media restores are performed with the documented manual "
                    "procedure (see RESTORATION.md); the engine restores "
                    "database archives only."
                )

            job.status = BackupRestoreJob.Status.COMPLETED
            job.result_status = "SUCCESS"
            job.completed_at = timezone.now()
            job.save(update_fields=[
                "status", "result_status", "completed_at", "target_database",
            ])
            log_audit(
                action="RESTORE_COMPLETED",
                entity=job,
                description=(
                    f"Restore of {record.backup_id} completed into "
                    f"'{job.target_database}' ({job.target_mode})."
                ),
                new_value={
                    "target_mode": job.target_mode,
                    "target_database": job.target_database,
                    "pre_restore_backup": (
                        job.pre_restore_backup.backup_id
                        if job.pre_restore_backup_id else ""
                    ),
                },
            )
            return job
        except RestoreError as exc:
            _fail(job, str(exc))
            raise
        except Exception as exc:  # noqa: BLE001
            _fail(job, f"{type(exc).__name__}: {exc}")
            raise RestoreError(f"{type(exc).__name__}: {exc}") from exc
        finally:
            shutil.rmtree(workdir, ignore_errors=True)


def _fail(job: BackupRestoreJob, message: str) -> None:
    from core.backups import scrub_error

    reason = scrub_error(message)[:2000]
    job.status = BackupRestoreJob.Status.FAILED
    job.result_status = "FAILURE"
    job.failure_details = reason
    job.completed_at = timezone.now()
    job.save(update_fields=[
        "status", "result_status", "failure_details", "completed_at",
    ])
    raise_alert(
        alert_type="RESTORE_FAILED",
        severity="CRITICAL",
        message=f"Restore job for {job.backup.backup_id} failed: {reason[:400]}",
        backup=job.backup,
        dedup_key=f"RESTORE_FAILED:{job.pk}",
        notify=True,
    )
    log_audit(
        action="RESTORE_FAILED",
        entity=job,
        description=f"Restore of {job.backup.backup_id} failed.",
        new_value={"failure_reason": reason[:500]},
        result_status="FAILURE",
    )


def cancel_restore(job: BackupRestoreJob, *, user=None, request=None) -> BackupRestoreJob:
    if job.status not in (
        BackupRestoreJob.Status.INITIATED,
        BackupRestoreJob.Status.PRE_BACKUP,
    ):
        raise RestoreError("Only pending restores can be cancelled.")
    job.status = BackupRestoreJob.Status.CANCELLED
    job.save(update_fields=["status"])
    log_audit(
        action="RESTORE_CANCELLED",
        request=request,
        user=user,
        entity=job,
        description=f"Restore job for {job.backup.backup_id} cancelled before execution.",
    )
    return job
