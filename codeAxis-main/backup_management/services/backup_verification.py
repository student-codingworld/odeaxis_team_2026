"""Backup integrity verification.

Verification proves file integrity (existence, size, SHA-256, archive
structure, decryption) - it does NOT prove that a database restore would
succeed. Those concepts are kept separate everywhere in this app.
"""
from __future__ import annotations

import hashlib
import json
import tarfile
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from ..models import BackupRecord, BackupTransfer
from . import backup_encryption


class VerificationError(RuntimeError):
    pass


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def storage_root() -> Path:
    return Path(settings.CODEAXIS_BACKUP_STORAGE_PATH)


def record_path(record: BackupRecord) -> Path:
    """Resolve the stored artifact path with a traversal guard."""
    root = storage_root().resolve()
    candidate = (root / record.storage_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise VerificationError("Backup path escapes the storage root.") from exc
    return candidate


def _check_archive(path: Path, record: BackupRecord) -> list[str]:
    """Structural check of the decrypted archive."""
    problems: list[str] = []
    try:
        if record.content_kind == BackupRecord.ContentKind.DATABASE:
            # pg_dump custom format: verify the FMAG magic header.
            with path.open("rb") as handle:
                magic = handle.read(5)
            if magic != b"PGDMP":
                problems.append("File is not a pg_dump custom-format archive.")
        elif record.content_kind == BackupRecord.ContentKind.MEDIA:
            with tarfile.open(path, "r:gz") as tar:
                tar.getmembers()
    except (OSError, tarfile.TarError, EOFError) as exc:
        problems.append(f"Archive structure check failed: {type(exc).__name__}: {exc}")
    return problems


def verify_record(record: BackupRecord) -> list[str]:
    """Full local verification; returns a list of problems (empty = OK)."""
    problems: list[str] = []
    if record.creation_status != BackupRecord.CreationStatus.COMPLETED:
        return [f"Backup is not completed (status={record.creation_status})."]

    try:
        path = record_path(record)
    except VerificationError as exc:
        return [str(exc)]

    if not path.is_file():
        return [f"Backup file missing from storage: {record.filename}"]
    size = path.stat().st_size
    if size == 0:
        return ["Backup file is empty."]
    if record.final_size is not None and size != record.final_size:
        problems.append(
            f"Size mismatch: recorded {record.final_size}, file has {size}."
        )
    if record.sha256_encrypted:
        digest = sha256_of(path)
        if digest != record.sha256_encrypted:
            problems.append("SHA-256 of the stored file does not match the record.")
    if problems:
        return problems

    # Structural check: decrypt to a temp file when encrypted.
    if record.encryption_method:
        tmp_dir = Path(settings.CODEAXIS_BACKUP_TEMP_PATH)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        plain = tmp_dir / f"verify-{record.backup_id}.bin"
        try:
            backup_encryption.decrypt_file(path, plain)
            problems.extend(_check_archive(plain, record))
        except backup_encryption.EncryptionError as exc:
            problems.append(str(exc))
        finally:
            plain.unlink(missing_ok=True)
    else:
        problems.extend(_check_archive(path, record))
    return problems


def mark_record_verified(record: BackupRecord) -> None:
    record.last_verified_at = timezone.now()
    record.save(update_fields=["last_verified_at"])


def verify_transfers_for(record: BackupRecord) -> bool:
    """True when at least one destination transfer is VERIFIED."""
    return record.transfers.filter(
        status=BackupTransfer.TransferStatus.VERIFIED
    ).exists()


def recovery_metadata(record: BackupRecord) -> dict:
    """Manifest-style metadata for the recovery operator (no secrets)."""
    return {
        "backup_id": record.backup_id,
        "backup_type": record.backup_type,
        "content_kind": record.content_kind,
        "database_name": record.database_name,
        "created_at": record.created_at.isoformat(),
        "filename": record.filename,
        "final_size": record.final_size,
        "compression_method": record.compression_method,
        "encryption_method": record.encryption_method or "none",
        "encryption_key_id": record.encryption_key_id or "",
        "sha256_encrypted": record.sha256_encrypted,
        "sha256_archive": record.sha256_archive,
        "postgres_version_required": record.metadata.get("pg_version", ""),
        "extensions": record.metadata.get("extensions", []),
        "roles": record.metadata.get("roles", []),
        "verified_at": record.last_verified_at.isoformat()
        if record.last_verified_at else None,
        "restoration_notes": (
            "Restore with pg_restore into a dedicated database. "
            "Confirm the encryption key for encryption_key_id is available "
            "before starting. Application media must be restored separately "
            "when content_kind is DATABASE."
        ),
    }


def write_recovery_manifest(record: BackupRecord) -> Path:
    """Persist a sidecar manifest next to the artifact for operators."""
    path = record_path(record)
    manifest = path.with_name(path.name + ".manifest.json")
    manifest.write_text(
        json.dumps(recovery_metadata(record), indent=2), encoding="utf-8"
    )
    return manifest
