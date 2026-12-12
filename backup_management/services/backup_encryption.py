"""Backup encryption at rest (AES-256-GCM via the cryptography library).

Key management rules (see SECURITY.md):

- The key lives ONLY in an external key file referenced by
  ``CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE`` (mode 0600 recommended).
- Keys are never stored in the database, source code or logs.
- When encryption is enabled and the key is missing, operations FAIL;
  there is no silent plaintext fallback.
- Key rotation: point the env var at the new key, keep the old key file
  available under its historical reference so older backups stay
  decryptable (the key id recorded on each backup identifies it).

File format: ``CAXBG1`` magic | 12-byte nonce | AESGCM ciphertext+tag.
"""
from __future__ import annotations

import base64
import os
from pathlib import Path

from django.conf import settings

MAGIC = b"CAXBG1"
NONCE_SIZE = 12
_CHUNK = 1024 * 1024


class EncryptionError(RuntimeError):
    """Encryption/decryption failed; message never contains key material."""


def encryption_enabled() -> bool:
    return bool(getattr(settings, "CODEAXIS_BACKUP_ENCRYPTION_ENABLED", False))


def key_reference() -> str:
    return getattr(settings, "CODEAXIS_BACKUP_ENCRYPTION_KEY_REFERENCE", "primary") or "primary"


def _key_file_path() -> Path:
    raw = getattr(settings, "CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE", "") or ""
    if not raw:
        raise EncryptionError(
            "Encryption is enabled but CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE is not set."
        )
    return Path(raw).expanduser()


def load_key() -> bytes:
    """Load the 32-byte AES key from the external key file.

    Accepted encodings: 64 hex chars, standard base64 (44 chars), or raw
    32 bytes. File permissions are validated on POSIX systems.
    """
    path = _key_file_path()
    if not path.is_file():
        raise EncryptionError(
            f"Encryption key file not found: {path.name}. Refusing to write "
            "an unencrypted backup."
        )
    try:
        mode = path.stat().st_mode & 0o777
        if mode & 0o077:
            raise EncryptionError(
                f"Encryption key file '{path.name}' has permissive mode "
                f"{oct(mode)}; run: chmod 600 {path}"
            )
    except OSError as exc:
        raise EncryptionError(f"Cannot read key file permissions: {exc}") from exc
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise EncryptionError(f"Cannot read encryption key file: {exc}") from exc

    key: bytes | None = None
    stripped = raw.strip()
    if len(raw) == 32:
        key = raw
    elif len(stripped) in (64, 44, 43):
        text = stripped.decode("ascii", "ignore")
        try:
            if len(text) == 64:
                key = bytes.fromhex(text)
            else:
                padded = text + "=" * (-len(text) % 4)
                key = base64.urlsafe_b64decode(padded)
        except (ValueError, TypeError):
            key = None
    if key is None or len(key) != 32:
        raise EncryptionError(
            "Encryption key file does not contain a valid 32-byte key "
            "(hex, base64 or raw)."
        )
    return key


def encrypt_file(source: Path, destination: Path) -> None:
    """Encrypt ``source`` into ``destination`` with AES-256-GCM."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = load_key()
    nonce = os.urandom(NONCE_SIZE)
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_name(destination.name + ".part")
    try:
        aesgcm = AESGCM(key)
        with source.open("rb") as src, tmp.open("wb") as dst:
            dst.write(MAGIC)
            dst.write(nonce)
            # Stream in chunks: each chunk is encrypted with a derived
            # sub-nonce so large files never load fully into memory.
            index = 0
            while True:
                chunk = src.read(_CHUNK)
                if not chunk:
                    break
                sub_nonce = (nonce[:4] + index.to_bytes(8, "big"))[:NONCE_SIZE]
                dst.write(aesgcm.encrypt(sub_nonce, chunk, MAGIC + nonce))
                index += 1
        tmp.replace(destination)
    except EncryptionError:
        tmp.unlink(missing_ok=True)
        raise
    except Exception as exc:  # noqa: BLE001 - scrubbed, no key material
        tmp.unlink(missing_ok=True)
        raise EncryptionError(f"Encryption failed: {type(exc).__name__}") from exc


def decrypt_file(source: Path, destination: Path) -> None:
    """Decrypt a ``CAXBG1`` file back to plaintext."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = load_key()
    try:
        with source.open("rb") as src:
            magic = src.read(len(MAGIC))
            if magic != MAGIC:
                raise EncryptionError("Not a CodeAxis encrypted backup file.")
            nonce = src.read(NONCE_SIZE)
            if len(nonce) != NONCE_SIZE:
                raise EncryptionError("Encrypted backup header is truncated.")
            aesgcm = AESGCM(key)
            destination.parent.mkdir(parents=True, exist_ok=True)
            tmp = destination.with_name(destination.name + ".part")
            index = 0
            with tmp.open("wb") as dst:
                while True:
                    # Each chunk's ciphertext length is plaintext_len + 16-byte
                    # tag; reading CHUNK+16 therefore yields exactly one chunk
                    # (only the final plaintext chunk can be shorter).
                    data = src.read(_CHUNK + 16)
                    if not data:
                        break
                    sub_nonce = (nonce[:4] + index.to_bytes(8, "big"))[:NONCE_SIZE]
                    try:
                        plaintext = aesgcm.decrypt(sub_nonce, data, MAGIC + nonce)
                    except Exception as exc:  # noqa: BLE001
                        tmp.unlink(missing_ok=True)
                        raise EncryptionError(
                            "Decryption failed (wrong key or corrupted file)."
                        ) from exc
                    dst.write(plaintext)
                    index += 1
            tmp.replace(destination)
    except EncryptionError:
        raise
    except OSError as exc:
        raise EncryptionError(f"Cannot read encrypted backup: {exc}") from exc


def describe() -> dict:
    """Non-secret description of the encryption configuration."""
    configured = bool(getattr(settings, "CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE", ""))
    return {
        "enabled": encryption_enabled(),
        "method": "AES-256-GCM" if encryption_enabled() else "",
        "key_reference": key_reference() if encryption_enabled() else "",
        "key_file_configured": configured,
    }
