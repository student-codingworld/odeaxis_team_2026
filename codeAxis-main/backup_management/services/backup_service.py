"""PostgreSQL/media backup engine.

Lifecycle (creation only - transfer, verification and protection are
tracked separately):

    queue_backup()  ->  QUEUED record (unique id, no long work in HTTP)
    run_backup_job() ->  RUNNING -> COMPLETED (+ PENDING transfers)
                              \\-> FAILED (+ alert + audit)

Execution happens in the ``create_backup`` management command (spawned
detached from the HTTP request, or run by a systemd timer). Long-running
backup work never runs inside a Django HTTP request.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from zoneinfo import ZoneInfo

from audit.services import log_audit

from ..models import (
    BackupDestination,
    BackupRecord,
    BackupRetentionPolicy,
    BackupTransfer,
)
from . import backup_compression, backup_encryption, backup_verification
from .alert_service import raise_alert
from .locking_service import job_lock

Dumper = Callable[[Path], None]


class BackupEngineError(RuntimeError):
    """Backup engine failure; message is scrubbed of secrets."""


def _now_tz():
    tz = ZoneInfo(settings.CODEAXIS_BACKUP_TIMEZONE)
    return timezone.now().astimezone(tz)


def compute_expiry(backup_type: str) -> datetime | None:
    """Expiry for a new backup of ``backup_type`` under the current policy.

    MANUAL backups have no automatic expiry (only explicit deletion or a
    future retention decision may remove them). Protected backups are
    re-evaluated as never-expiring at retention time.
    """
    if backup_type == BackupRecord.BackupType.MANUAL:
        return None
    policy = BackupRetentionPolicy.get_solo()
    now = timezone.now()
    if backup_type == BackupRecord.BackupType.DAILY:
        return now + timedelta(days=policy.daily_retention_days)
    if backup_type == BackupRecord.BackupType.WEEKLY:
        return now + timedelta(weeks=policy.weekly_retention_weeks)
    if backup_type == BackupRecord.BackupType.MONTHLY:
        # Calendar-month approximation: 30-day months keep this dependency-
        # free; exactness is not required because the retention service
        # re-evaluates eligibility from the policy, not just this field.
        return now + timedelta(days=30 * policy.monthly_retention_months)
    return None


def _next_backup_id() -> str:
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M%S")
    return f"BKP-{stamp}-{os.urandom(2).hex().upper()}"


def _artifact_extension(content_kind: str) -> str:
    if content_kind == BackupRecord.ContentKind.DATABASE:
        return ".dump"
    return ".tar.gz"


def _disk_free_bytes() -> int:
    root = Path(settings.CODEAXIS_BACKUP_STORAGE_PATH)
    root.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(root)
    return usage.free


def check_disk_space(required_bytes: int = 0) -> None:
    free = _disk_free_bytes()
    if required_bytes and free < required_bytes:
        raise BackupEngineError(
            f"Insufficient disk space: need {required_bytes} bytes, "
            f"{free} available."
        )
    if free <= 0:
        raise BackupEngineError("No disk space available for backups.")


def queue_backup(
    backup_type: str,
    content_kind: str = BackupRecord.ContentKind.DATABASE,
    *,
    created_by=None,
    request=None,
    schedule_period: str = "",
    metadata: dict | None = None,
) -> BackupRecord:
    """Create a QUEUED backup record. Cheap; safe to call from a view."""
    if not settings.CODEAXIS_BACKUP_ENABLED:
        raise BackupEngineError("Backup management is disabled.")
    database_name = settings.DATABASES["default"].get("NAME", "") or ""
    ext = _artifact_extension(content_kind)
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M%S-%f")
    filename = (
        f"codeaxis-{content_kind.lower()}-{backup_type.lower()}-{stamp}{ext}.enc"
        if backup_encryption.encryption_enabled()
        else f"codeaxis-{content_kind.lower()}-{backup_type.lower()}-{stamp}{ext}"
    )
    with transaction.atomic():
        record = BackupRecord.objects.create(
            backup_id=_next_backup_id(),
            backup_type=backup_type,
            content_kind=content_kind,
            schedule_period=schedule_period,
            database_name=database_name if content_kind == BackupRecord.ContentKind.DATABASE else "",
            filename=filename,
            storage_path=filename,
            creation_status=BackupRecord.CreationStatus.QUEUED,
            expiry=compute_expiry(backup_type),
            created_by=created_by,
            metadata=metadata or {},
            compression_method=backup_compression.compression_for(content_kind),
        )
        for destination in BackupDestination.objects.filter(is_enabled=True):
            BackupTransfer.objects.get_or_create(
                backup=record, destination=destination,
                defaults={"status": BackupTransfer.TransferStatus.PENDING},
            )
    log_audit(
        action="BACKUP_QUEUED",
        request=request,
        user=created_by,
        entity=record,
        description=(
            f"Backup {record.backup_id} queued "
            f"({record.get_backup_type_display()}, {record.get_content_kind_display()})."
        ),
        new_value={
            "backup_type": backup_type,
            "content_kind": content_kind,
            "schedule_period": schedule_period,
        },
    )
    return record


def spawn_detached_job(record: BackupRecord) -> bool:
    """Start ``create_backup`` in a detached process.

    Returns False when spawning fails; the record stays QUEUED and the
    scheduled ``process_pending_backups`` command will pick it up.
    """
    manage = Path(settings.BASE_DIR) / "manage.py"
    # Use the interpreter running Django (venv-safe) unless overridden.
    python = os.environ.get("CODEAXIS_PYTHON") or sys.executable or "python3"
    try:
        subprocess.Popen(
            [python, str(manage), "create_backup", "--job", str(record.pk)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            cwd=str(settings.BASE_DIR),
        )
        return True
    except OSError:
        return False


def _pg_env(db: dict) -> dict:
    env = {
        "PGHOST": str(db.get("HOST") or ""),
        "PGPORT": str(db.get("PORT") or ""),
        "PGUSER": str(db.get("USER") or ""),
        "PGPASSWORD": str(db.get("PASSWORD") or ""),
        "PGDATABASE": str(db.get("NAME") or ""),
        "PGSSLMODE": str((db.get("OPTIONS") or {}).get("sslmode", "")),
    }
    return {k: v for k, v in env.items() if v}


def dump_database(dest_path: Path, *, timeout_seconds: int) -> dict:
    """Run ``pg_dump -Fc`` (custom format) into ``dest_path``.

    Credentials travel only through the child environment - never argv,
    never logs. Uses safe subprocess invocation without shell=True.
    Returns metadata captured from the dump (server version, extensions).
    """
    from core.backups import scrub_error

    db = settings.DATABASES["default"]
    if db.get("ENGINE") != "django.db.backends.postgresql":
        raise BackupEngineError("Backups require the PostgreSQL engine.")
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "pg_dump",
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        "--file", str(dest_path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            env={**os.environ, **_pg_env(db)},
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
    except FileNotFoundError as exc:
        raise BackupEngineError("pg_dump client tool is not installed.") from exc
    except subprocess.TimeoutExpired as exc:
        dest_path.unlink(missing_ok=True)
        raise BackupEngineError("pg_dump timed out.") from exc
    if proc.returncode != 0:
        dest_path.unlink(missing_ok=True)
        stderr = (proc.stderr or b"").decode("utf-8", "replace")
        raise BackupEngineError(scrub_error(stderr or f"pg_dump exited {proc.returncode}"))
    if not dest_path.is_file() or dest_path.stat().st_size == 0:
        dest_path.unlink(missing_ok=True)
        raise BackupEngineError("pg_dump produced an empty archive.")
    return _collect_pg_metadata()


def _collect_pg_metadata() -> dict:
    """Best-effort capture of server version and extensions for recovery docs."""
    meta: dict = {"pg_version": "", "extensions": [], "roles": []}
    try:
        db = settings.DATABASES["default"]
        result = subprocess.run(
            ["pg_dump", "--version"],
            capture_output=True, timeout=15, check=False, text=True,
        )
        if result.returncode == 0:
            meta["pg_version"] = (result.stdout or "").strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return meta


def archive_media(dest_path: Path, media_root: Path) -> None:
    """Create a deterministic tar.gz of the media tree with exclusions."""
    if not media_root.exists():
        raise BackupEngineError(f"MEDIA_ROOT does not exist: {media_root}")
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    excluded_dirs = {".git", "__pycache__", "node_modules", ".tmp"}
    excluded_names = {".env", ".env.local", "id_rsa", "id_ed25519"}

    def _filter(tarinfo: tarfile.TarInfo):
        name = Path(tarinfo.name).name
        parts = Path(tarinfo.name).parts
        if name in excluded_names or any(p in excluded_dirs for p in parts):
            return None
        if name.endswith((".pyc", ".log")):
            return None
        return tarinfo

    tmp = dest_path.with_name(dest_path.name + ".part")
    try:
        with tarfile.open(tmp, "w:gz") as tar:
            tar.add(media_root, arcname="media", filter=_filter)
        tmp.replace(dest_path)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise BackupEngineError(f"Media archive failed: {exc}") from exc


def run_backup_job(record: BackupRecord) -> BackupRecord:
    """Execute one queued/failed backup job end to end.

    Steps: lock -> RUNNING -> dump/archive -> encrypt -> checksum ->
    store -> COMPLETED -> ensure PENDING transfers -> audit.
    On any failure: FAILED + scrubbed reason + alert + audit.
    """
    from core.backups import scrub_error

    started = timezone.now()
    storage = Path(settings.CODEAXIS_BACKUP_STORAGE_PATH)
    temp = Path(settings.CODEAXIS_BACKUP_TEMP_PATH)
    timeout = settings.CODEAXIS_BACKUP_PROCESS_TIMEOUT

    try:
        lock = job_lock(f"backup-create-{record.pk}", ttl_seconds=timeout + 60)
    except Exception as exc:  # LockUnavailable
        raise BackupEngineError(str(exc)) from exc

    with lock:
        # Re-read inside the lock; another worker may have run it.
        record.refresh_from_db()
        if record.creation_status == BackupRecord.CreationStatus.COMPLETED:
            return record
        if record.creation_status == BackupRecord.CreationStatus.RUNNING:
            # Stale RUNNING from a crashed process: take it over.
            pass

        record.creation_status = BackupRecord.CreationStatus.RUNNING
        record.started_at = started
        record.failure_reason = ""
        record.save(update_fields=["creation_status", "started_at", "failure_reason"])

        storage.mkdir(parents=True, exist_ok=True)
        temp.mkdir(parents=True, exist_ok=True)
        plaintext = temp / (record.filename.replace(".enc", ""))
        stored = storage / record.filename

        def _fail(message: str) -> BackupRecord:
            reason = scrub_error(message)
            record.creation_status = BackupRecord.CreationStatus.FAILED
            record.completed_at = timezone.now()
            record.failure_reason = reason[:2000]
            record.save(update_fields=[
                "creation_status", "completed_at", "failure_reason",
            ])
            raise_alert(
                alert_type="BACKUP_FAILED",
                severity="CRITICAL",
                message=f"Backup {record.backup_id} failed: {reason[:400]}",
                backup=record,
                dedup_key=f"BACKUP_FAILED:{record.pk}",
                notify=True,
            )
            log_audit(
                action="BACKUP_FAILED",
                entity=record,
                description=f"Backup {record.backup_id} failed.",
                new_value={"failure_reason": reason[:500]},
                result_status="FAILURE",
            )
            raise BackupEngineError(reason)

        try:
            check_disk_space()
            if record.content_kind == BackupRecord.ContentKind.DATABASE:
                dump_database(plaintext, timeout_seconds=timeout)
            else:
                archive_media(plaintext, Path(settings.MEDIA_ROOT))

            original_size = plaintext.stat().st_size
            if original_size == 0:
                _fail("Generated archive is empty.")

            final_path = stored
            sha_archive = backup_verification.sha256_of(plaintext)
            if backup_encryption.encryption_enabled():
                try:
                    backup_encryption.encrypt_file(plaintext, stored)
                except backup_encryption.EncryptionError as exc:
                    _fail(str(exc))
                record.encryption_method = "AES-256-GCM"
                record.encryption_key_id = backup_encryption.key_reference()
            else:
                # Store plaintext (dev only when encryption disabled).
                tmp = stored.with_name(stored.name + ".part")
                shutil.move(str(plaintext), str(tmp))
                tmp.replace(stored)
                record.encryption_method = ""
                record.encryption_key_id = ""
            final_size = final_path.stat().st_size
            sha_stored = backup_verification.sha256_of(final_path)
        except BackupEngineError as exc:
            # Re-raise failures already marked by _fail(); otherwise mark
            # this one failed before propagating (e.g. dump engine errors).
            if record.creation_status != BackupRecord.CreationStatus.FAILED:
                _fail(str(exc))
            raise
        except Exception as exc:  # noqa: BLE001
            _fail(f"{type(exc).__name__}: {exc}")
        finally:
            plaintext.unlink(missing_ok=True)

        record.original_size = original_size
        record.final_size = final_size
        record.sha256_encrypted = sha_stored
        record.sha256_archive = sha_archive
        record.creation_status = BackupRecord.CreationStatus.COMPLETED
        record.completed_at = timezone.now()
        record.save(update_fields=[
            "original_size", "final_size", "sha256_encrypted",
            "sha256_archive", "creation_status", "completed_at",
            "encryption_method", "encryption_key_id", "compression_method",
        ])

        # Local structural verification immediately after creation.
        problems = backup_verification.verify_record(record)
        if problems:
            raise_alert(
                alert_type="VERIFICATION_FAILED",
                severity="CRITICAL",
                message=(
                    f"Local verification failed for {record.backup_id}: "
                    f"{problems[0][:300]}"
                ),
                backup=record,
                dedup_key=f"LOCAL_VERIFY:{record.pk}",
                notify=True,
            )
        else:
            backup_verification.mark_record_verified(record)
            backup_verification.write_recovery_manifest(record)

        # Ensure transfers exist for every enabled destination.
        for destination in BackupDestination.objects.filter(is_enabled=True):
            BackupTransfer.objects.get_or_create(
                backup=record, destination=destination,
                defaults={"status": BackupTransfer.TransferStatus.PENDING},
            )

        log_audit(
            action="BACKUP_COMPLETED",
            entity=record,
            description=(
                f"Backup {record.backup_id} completed "
                f"({record.size_display}, {record.encryption_method or 'plaintext'})."
            ),
            new_value={
                "final_size": final_size,
                "sha256_encrypted": sha_stored[:16] + "…",
                "encryption": record.encryption_method or "none",
            },
        )
        return record


def process_queued_backups(*, limit: int = 10) -> list[BackupRecord]:
    """Run up to ``limit`` QUEUED jobs (used by the scheduled command)."""
    done: list[BackupRecord] = []
    pending = BackupRecord.objects.filter(
        creation_status=BackupRecord.CreationStatus.QUEUED,
    ).order_by("created_at")[:limit]
    for record in pending:
        try:
            done.append(run_backup_job(record))
        except BackupEngineError:
            continue  # failure already recorded on the record
    return done
