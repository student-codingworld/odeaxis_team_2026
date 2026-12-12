"""Encryption and backup verification tests."""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase, override_settings

from backup_management.models import BackupRecord
from backup_management.services import backup_encryption, backup_verification

from .test_backup_creation import fake_dump


def write_key_file(directory: str, content: bytes, mode: int = 0o600) -> Path:
    path = Path(directory) / "backup.key"
    path.write_bytes(content)
    os.chmod(path, mode)
    return path


class EncryptionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.key_dir = tempfile.mkdtemp(prefix="bm-key-")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.key_dir, ignore_errors=True)

    def test_encrypt_decrypt_roundtrip(self):
        import base64
        import secrets as pysecrets

        key = pysecrets.token_bytes(32)
        key_file = write_key_file(self.key_dir, base64.urlsafe_b64encode(key))
        src = Path(tempfile.mkdtemp(prefix="bm-enc-")) / "plain.bin"
        src.write_bytes(b"important backup bytes" * 1000)
        enc = src.with_name("plain.enc")
        dec = src.with_name("plain.dec")
        with override_settings(
            CODEAXIS_BACKUP_ENCRYPTION_ENABLED=True,
            CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE=str(key_file),
        ):
            backup_encryption.encrypt_file(src, enc)
            self.assertTrue(enc.is_file())
            self.assertNotEqual(enc.read_bytes(), src.read_bytes())
            backup_encryption.decrypt_file(enc, dec)
        self.assertEqual(dec.read_bytes(), src.read_bytes())
        shutil.rmtree(src.parent, ignore_errors=True)

    def test_missing_key_fails_loudly(self):
        with override_settings(
            CODEAXIS_BACKUP_ENCRYPTION_ENABLED=True,
            CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE="/nonexistent/key/file",
        ):
            with self.assertRaises(backup_encryption.EncryptionError):
                backup_encryption.load_key()

    def test_permissive_key_file_rejected(self):
        key_file = write_key_file(self.key_dir, b"0" * 64, mode=0o644)
        try:
            with override_settings(
                CODEAXIS_BACKUP_ENCRYPTION_ENABLED=True,
                CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE=str(key_file),
            ):
                with self.assertRaises(backup_encryption.EncryptionError):
                    backup_encryption.load_key()
        finally:
            os.chmod(key_file, 0o600)

    def test_wrong_key_fails_decryption(self):
        import base64
        import secrets as pysecrets

        key_file = write_key_file(self.key_dir, base64.urlsafe_b64encode(pysecrets.token_bytes(32)))
        src = Path(tempfile.mkdtemp(prefix="bm-enc2-")) / "p.bin"
        src.write_bytes(b"payload")
        enc = src.with_name("p.enc")
        with override_settings(
            CODEAXIS_BACKUP_ENCRYPTION_ENABLED=True,
            CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE=str(key_file),
        ):
            backup_encryption.encrypt_file(src, enc)
            # Swap in a different key.
            other = write_key_file(
                self.key_dir, base64.urlsafe_b64encode(pysecrets.token_bytes(32)),
            )
            # write_key_file overwrites same path; use direct path override:
            with override_settings(CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE=str(other)):
                with self.assertRaises(backup_encryption.EncryptionError):
                    backup_encryption.decrypt_file(enc, src.with_name("out.bin"))
        shutil.rmtree(src.parent, ignore_errors=True)

    def test_describe_has_no_secrets(self):
        info = backup_encryption.describe()
        self.assertIn("enabled", info)
        self.assertNotIn("key", str(info).lower().replace("key_reference", "")
                         .replace("key_file_configured", ""))


class VerificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.storage = tempfile.mkdtemp(prefix="bm-vstore-")
        cls.temp = tempfile.mkdtemp(prefix="bm-vtemp-")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.storage, ignore_errors=True)
        shutil.rmtree(cls.temp, ignore_errors=True)

    def make_completed_record(self, payload: bytes = b"PGDMP-data") -> BackupRecord:
        from backup_management.services.backup_service import (
            queue_backup, run_backup_job,
        )
        from backup_management.services import backup_service

        with override_settings(
            CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage),
            CODEAXIS_BACKUP_TEMP_PATH=Path(self.temp),
            CODEAXIS_BACKUP_ENCRYPTION_ENABLED=False,
        ):
            record = queue_backup(BackupRecord.BackupType.MANUAL)
            with patch.object(
                backup_service, "dump_database",
                side_effect=lambda dest_path, *, timeout_seconds: (
                    dest_path.parent.mkdir(parents=True, exist_ok=True),
                    dest_path.write_bytes(payload),
                    {"pg_version": "test", "extensions": [], "roles": []},
                )[-1],
            ):
                record = run_backup_job(record)
            record.refresh_from_db()
            return record

    def test_verify_ok(self):
        record = self.make_completed_record()
        with override_settings(CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage)):
            problems = backup_verification.verify_record(record)
        self.assertEqual(problems, [])

    def test_verify_detects_missing_file(self):
        record = self.make_completed_record()
        (Path(self.storage) / record.storage_path).unlink()
        with override_settings(CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage)):
            problems = backup_verification.verify_record(record)
        self.assertTrue(any("missing" in p.lower() for p in problems))

    def test_verify_detects_tampered_file(self):
        record = self.make_completed_record()
        path = Path(self.storage) / record.storage_path
        path.write_bytes(b"PGDMP" + b"tampered" * 5)
        with override_settings(CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage)):
            problems = backup_verification.verify_record(record)
        self.assertTrue(any("SHA-256" in p for p in problems))

    def test_verify_rejects_bad_magic(self):
        record = self.make_completed_record(payload=b"NOTPG")
        # Bypass initial creation verification: rewrite record checksum.
        path = Path(self.storage) / record.storage_path
        record.sha256_encrypted = backup_verification.sha256_of(path)
        record.save(update_fields=["sha256_encrypted"])
        with override_settings(CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage)):
            problems = backup_verification.verify_record(record)
        self.assertTrue(any("pg_dump" in p for p in problems))

    def test_recovery_metadata_no_secrets(self):
        record = self.make_completed_record()
        meta = backup_verification.recovery_metadata(record)
        blob = str(meta).lower()
        for marker in ("password", "secret", "token", "private"):
            self.assertNotIn(marker, blob)
        self.assertEqual(meta["backup_id"], record.backup_id)

    def test_path_traversal_guard(self):
        record = self.make_completed_record()
        record.storage_path = "../../../etc/passwd"
        record.save(update_fields=["storage_path"])
        with override_settings(CODEAXIS_BACKUP_STORAGE_PATH=Path(self.storage)):
            with self.assertRaises(backup_verification.VerificationError):
                backup_verification.record_path(record)
