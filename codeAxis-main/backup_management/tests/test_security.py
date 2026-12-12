"""Security tests: secret material never leaks; agent API hardened;
re-authentication and metadata downloads are safe.
"""
from __future__ import annotations

import json
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from campaigns.tests import make_user

from backup_management.models import (
    BackupDestination,
    BackupRecord,
    BackupTransfer,
)
from backup_management.services import destination_service

from .test_models import make_destination, make_record

SECRET_MARKERS = (
    "token_hash",
    "make_password",
    "private_key",
    "secret_key",
    "password",
    "passphrase",
)


class ResponseLeakTests(TestCase):
    def setUp(self):
        self.superadmin = make_user("sec_super", User.Role.SUPER_ADMINISTRATOR)
        self.client.force_login(self.superadmin)

    def test_destination_list_has_no_credential_material(self):
        destination, token = destination_service.register_destination(
            name="Leak Dest", config={"host": "dr.example.com"},
        )
        BackupDestination.objects.filter(pk=destination.pk).update(
            # Ensure a hash exists that must never render.
            credential_ref=f"device-{destination.pk}",
        )
        response = self.client.get(reverse("backup_management:destination_list"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertNotIn(token, content)
        self.assertNotIn("token_hash", content)
        # Django password hashes start with pbkdf2_/argon/scrypt etc.
        credential = destination.device_credential
        self.assertNotIn(credential.token_hash, content)

    def test_backup_details_has_no_secrets(self):
        record = make_record()
        response = self.client.get(
            reverse("backup_management:backup_details", kwargs={"pk": record.pk}),
        )
        self.assertEqual(response.status_code, 200)
        content = response.content.decode().lower()
        for marker in ("pbkdf2", "token_hash", "begin private key", "secret_key"):
            self.assertNotIn(marker, content)

    def test_dashboard_has_no_secrets(self):
        destination, token = destination_service.register_destination(name="D2")
        response = self.client.get(reverse("backup_management:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(token, response.content.decode())

    def test_download_metadata_is_clean_json(self):
        record = make_record()
        response = self.client.get(
            reverse("backup_management:download_metadata", kwargs={"pk": record.pk}),
        )
        self.assertEqual(response.status_code, 200)
        raw = b"".join(response.streaming_content)
        payload = json.loads(raw.decode())
        blob = json.dumps(payload).lower()
        for marker in ("pbkdf2", "token", "secret", "private"):
            self.assertNotIn(marker, blob)
        self.assertEqual(payload["backup_id"], record.backup_id)


class AgentApiSecurityTests(TestCase):
    def setUp(self):
        self.destination, self.token = destination_service.register_destination(
            name="API Sec",
        )
        self.backup = make_record()
        self.transfer = BackupTransfer.objects.create(
            backup=self.backup, destination=self.destination,
        )

    def test_agent_endpoints_are_session_proof(self):
        """Even a logged-in Super Administrator needs a bearer token."""
        superadmin = make_user("sec_api", User.Role.SUPER_ADMINISTRATOR)
        self.client.force_login(superadmin)
        cases = [
            (reverse("backup_management:agent_pending"), "get"),
            (reverse("backup_management:agent_heartbeat"), "post"),
            (reverse("backup_management:agent_enroll"), "post"),
        ]
        for url, method in cases:
            with self.subTest(url=url):
                if method == "post":
                    response = self.client.post(
                        url, data="{}", content_type="application/json",
                    )
                else:
                    response = self.client.get(url)
                self.assertEqual(response.status_code, 401)

    def test_heartbeat_rejects_garbage_json(self):
        response = self.client.post(
            reverse("backup_management:agent_heartbeat"),
            data="not-json{",
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
        )
        self.assertEqual(response.status_code, 400)

    def test_enroll_rejects_private_key_material(self):
        response = self.client.post(
            reverse("backup_management:agent_enroll"),
            data=json.dumps({"public_key": "BEGIN OPENSSH PRIVATE KEY"}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
        )
        self.assertIn(response.status_code, (400, 422))

    def test_pending_never_returns_plaintext_token(self):
        response = self.client.get(
            reverse("backup_management:agent_pending"),
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
        )
        self.assertEqual(response.status_code, 200)
        blob = response.content.decode().lower()
        self.assertNotIn(self.token.lower(), blob)
        self.assertNotIn("token_hash", blob)

    def test_receipt_replay_window(self):
        """A receipt nonce can be used exactly once (freshness enforced)."""
        from backup_management.services import transfer_service

        transfer_service.claim_transfer(self.transfer)
        payload = {
            "checksum": self.backup.sha256_encrypted,
            "size_bytes": self.backup.final_size,
            "nonce": "sec-nonce-0123456789",
            "received_at": __import__("django.utils", fromlist=["timezone"])
            .timezone.now().isoformat(),
        }
        url = reverse(
            "backup_management:agent_receipt", kwargs={"transfer_id": self.transfer.pk},
        )
        first = self.client.post(
            url, data=json.dumps(payload),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
        )
        self.assertEqual(first.status_code, 200)
        second = self.client.post(
            url, data=json.dumps(payload),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
        )
        self.assertEqual(second.status_code, 400)


class CsrfAndMethodsTests(TestCase):
    """Agent API is CSRF-exempt (token auth) but admin POSTs are not."""

    def setUp(self):
        self.superadmin = make_user("sec_csrf", User.Role.SUPER_ADMINISTRATOR)

    def test_admin_post_without_csrf_rejected(self):
        self.client.force_login(self.superadmin)
        # Django test client sends no CSRF token by default when enforce_csrf
        # is on; use a request with middleware enforcement via Client(enforce_csrf_checks=True).
        from django.test import Client

        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.superadmin)
        response = strict.post(
            reverse("backup_management:backup_now"), {"kind": "DATABASE"},
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_get_never_triggers_backup(self):
        record_count_before = BackupRecord.objects.count()
        self.client.force_login(self.superadmin)
        self.client.get(reverse("backup_management:backup_now"))
        self.assertEqual(BackupRecord.objects.count(), record_count_before)

    def test_unsafe_method_rejected_on_agent_get_endpoint(self):
        _, token = destination_service.register_destination(name="M Dest")
        response = self.client.put(
            reverse("backup_management:agent_pending"),
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        self.assertEqual(response.status_code, 405)


class ProtectionSecurityTests(TestCase):
    def test_protect_requires_reason(self):
        superadmin = make_user("sec_prot", User.Role.SUPER_ADMINISTRATOR)
        record = make_record()
        self.client.force_login(superadmin)
        response = self.client.post(
            reverse("backup_management:protect_backup", kwargs={"pk": record.pk}),
            {},  # no reason
        )
        record.refresh_from_db()
        self.assertFalse(record.is_protected)
        self.assertEqual(response.status_code, 302)

    def test_protect_with_reason_works(self):
        superadmin = make_user("sec_prot2", User.Role.SUPER_ADMINISTRATOR)
        record = make_record()
        self.client.force_login(superadmin)
        response = self.client.post(
            reverse("backup_management:protect_backup", kwargs={"pk": record.pk}),
            {"reason": "legal hold Q4"},
        )
        record.refresh_from_db()
        self.assertTrue(record.is_protected)
        self.assertEqual(record.protected_reason, "legal hold Q4")
