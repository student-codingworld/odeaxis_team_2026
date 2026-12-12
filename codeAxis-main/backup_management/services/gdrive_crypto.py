"""Encrypted-at-rest secret storage for Google Drive OAuth tokens.

Uses the SAME mechanism as the existing device HMAC secrets
(``destination_service._fernet``): a Fernet key derived from
SECRET_KEY. Tokens are never stored in plaintext and never returned
by any view, template, API response or log line.
"""
from __future__ import annotations

import base64
import hashlib

from django.conf import settings


class SecretStorageError(RuntimeError):
    """Token encryption/decryption failure (message contains no secrets)."""


def _fernet():
    from cryptography.fernet import Fernet

    digest = hashlib.sha256(
        ("codeaxis-gdrive-token:" + (settings.SECRET_KEY or "dev")).encode("utf-8")
    ).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    try:
        return _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")
    except Exception as exc:  # noqa: BLE001 - never leak key material
        raise SecretStorageError("Could not encrypt the secret.") from exc


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except Exception as exc:  # noqa: BLE001 - wrong key / corrupted data
        raise SecretStorageError("Could not decrypt the stored secret.") from exc
