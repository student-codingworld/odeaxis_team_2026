"""Destination registration, credentials and health monitoring tests."""
from __future__ import annotations

from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from campaigns.tests import make_user

from backup_management.models import (
    BackupDestination,
    BackupDeviceCredential,
    BackupRecord,
    BackupTransfer,
)
from backup_management.services import destination_service

from .test_models import make_record


class RegistrationTests(TestCase):
    def test_register_returns_token_once(self):
        destination, token = destination_service.register_destination(
            name="Ubuntu DR",
            config={"host": "dr.example.com"},
        )
        self.assertTrue(token)
        credential = BackupDeviceCredential.objects.get(destination=destination)
        # Only the hash is stored - never the plaintext.
        self.assertNotEqual(credential.token_hash, token)
        self.assertEqual(credential.token_prefix, token[:8])
        self.assertTrue(credential.is_active)

    def test_register_requires_name(self):
        with self.assertRaises(destination_service.DestinationError):
            destination_service.register_destination(name="   ")

    def test_local_requires_path(self):
        with self.assertRaises(destination_service.DestinationError):
            destination_service.register_destination(
                name="Local", destination_type="LOCAL", config={},
            )
        destination, _ = destination_service.register_destination(
            name="Local", destination_type="LOCAL", config={"path": "/srv/backups"},
        )
        self.assertEqual(destination.destination_type, "LOCAL")

    def test_token_verifies_against_destination(self):
        destination, token = destination_service.register_destination(name="V Dest")
        credential = destination_service.verify_device_token(token, destination)
        self.assertIsNotNone(credential)
        self.assertIsNone(
            destination_service.verify_device_token("wrong", destination),
        )

    def test_find_credential_by_token(self):
        _, token = destination_service.register_destination(name="F Dest")
        credential = destination_service.find_credential_by_token(token)
        self.assertIsNotNone(credential)
        self.assertIsNone(destination_service.find_credential_by_token("nope"))

    def test_revoked_token_unusable(self):
        destination, token = destination_service.register_destination(name="R Dest")
        destination_service.revoke_credential(destination)
        self.assertIsNone(destination_service.verify_device_token(token, destination))
        self.assertIsNone(destination_service.find_credential_by_token(token))

    def test_rotate_invalidates_old_token(self):
        destination, old_token = destination_service.register_destination(name="T Dest")
        new_token = destination_service.rotate_token(destination)
        self.assertNotEqual(old_token, new_token)
        self.assertIsNone(destination_service.verify_device_token(old_token, destination))
        self.assertIsNotNone(
            destination_service.verify_device_token(new_token, destination),
        )

    def test_revoke_never_deletes_backup_files(self):
        destination, _ = destination_service.register_destination(name="K Dest")
        record = make_record()
        BackupTransfer.objects.create(
            backup=record, destination=destination,
            status=BackupTransfer.TransferStatus.VERIFIED,
            remote_identifier="remote/file",
        )
        destination_service.revoke_credential(destination)
        record.refresh_from_db()
        self.assertIsNotNone(record.storage_path)


class PublicKeyEnrollmentTests(TestCase):
    def test_valid_public_key_stored(self):
        destination, _ = destination_service.register_destination(name="E Dest")
        key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFakeKeyForTesting user@host"
        destination_service.set_public_key(destination, key)
        credential = BackupDeviceCredential.objects.get(destination=destination)
        self.assertEqual(credential.public_key, key)
        self.assertIsNotNone(credential.enrolled_at)

    def test_private_key_material_rejected(self):
        destination, _ = destination_service.register_destination(name="E2 Dest")
        with self.assertRaises(destination_service.DestinationError):
            destination_service.set_public_key(destination, "BEGIN PRIVATE KEY")

    def test_oversized_key_rejected(self):
        destination, _ = destination_service.register_destination(name="E3 Dest")
        with self.assertRaises(destination_service.DestinationError):
            destination_service.set_public_key(destination, "ssh-ed25519 " + "A" * 5000)


class ToggleAndHealthTests(TestCase):
    def test_disable_with_pending_warns(self):
        destination, _ = destination_service.register_destination(name="P Dest")
        record = make_record()
        BackupTransfer.objects.create(
            backup=record, destination=destination,
            status=BackupTransfer.TransferStatus.PENDING,
        )
        result = destination_service.set_destination_enabled(destination, False)
        self.assertFalse(result["ok"])
        self.assertIn("pending", result["warning"].lower())
        destination.refresh_from_db()
        self.assertTrue(destination.is_enabled)  # unchanged

    def test_disable_without_pending_ok(self):
        destination, _ = destination_service.register_destination(name="Q Dest")
        result = destination_service.set_destination_enabled(destination, False)
        self.assertTrue(result["ok"])
        destination.refresh_from_db()
        self.assertFalse(destination.is_enabled)

    def test_disable_never_deletes_verified_files(self):
        destination, _ = destination_service.register_destination(name="W Dest")
        record = make_record()
        BackupTransfer.objects.create(
            backup=record, destination=destination,
            status=BackupTransfer.TransferStatus.VERIFIED,
            remote_identifier="remote/v",
        )
        destination_service.set_destination_enabled(destination, False)
        record.refresh_from_db()
        self.assertIsNotNone(record.storage_path)

    def test_heartbeat_marks_online(self):
        destination, _ = destination_service.register_destination(name="H Dest")
        destination_service.record_heartbeat(
            destination, agent_version="1.2.3", device_identity="dr-01",
            pending_count=0,
        )
        destination.refresh_from_db()
        self.assertEqual(
            destination.connection_status, BackupDestination.ConnectionStatus.ONLINE,
        )
        self.assertEqual(destination.agent_version, "1.2.3")
        health = destination_service.device_health(destination)
        self.assertTrue(health["online"])
        self.assertEqual(health["state"], "online")

    def test_never_seen_destination_state(self):
        destination, _ = destination_service.register_destination(name="N Dest")
        health = destination_service.device_health(destination)
        self.assertFalse(health["online"])
        self.assertEqual(health["state"], "never_seen")

    def test_stale_destination_state(self):
        destination, _ = destination_service.register_destination(name="S Dest")
        BackupDestination.objects.filter(pk=destination.pk).update(
            last_heartbeat=timezone.now() - timedelta(hours=2),
        )
        destination.refresh_from_db()
        health = destination_service.device_health(destination)
        self.assertFalse(health["online"])
        self.assertIn(health["state"], ("stale", "offline"))

    def test_fleet_health_shape(self):
        destination_service.register_destination(name="F1")
        fleet = destination_service.fleet_health()
        self.assertGreaterEqual(fleet["total"], 1)
        self.assertIn("online", fleet)
        self.assertIn("offline", fleet)

    def test_stale_destinations_listing(self):
        destination_service.register_destination(name="StaleOne")
        stale = destination_service.stale_destinations()
        self.assertTrue(any(d.name == "StaleOne" for d in stale))


class DestinationViewTests(TestCase):
    def setUp(self):
        self.superadmin = make_user("dv_super", User.Role.SUPER_ADMINISTRATOR)
        self.student = make_user("dv_stu", User.Role.STUDENT)

    def test_list_renders_for_super_admin(self):
        destination_service.register_destination(name="List Dest")
        self.client.force_login(self.superadmin)
        response = self.client.get(reverse("backup_management:destination_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "List Dest")

    def test_create_renders_token_once(self):
        self.client.force_login(self.superadmin)
        response = self.client.post(
            reverse("backup_management:destination_create"),
            {
                "name": "Created Dest",
                "destination_type": BackupDestination.DestinationType.SFTP,
                "config": '{"host": "dr.example.com", "port": 22, '
                          '"username": "codeaxis-backup"}',
                "is_enabled": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Created Dest")
        destination = BackupDestination.objects.get(name="Created Dest")
        self.assertTrue(
            BackupDeviceCredential.objects.filter(destination=destination).exists(),
        )
        # Token appears in the response context (shown once).
        self.assertTrue(response.context.get("token"))

    def test_create_blocked_for_student(self):
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("backup_management:destination_create"),
            {"name": "Nope", "config": "{}"},
        )
        self.assertEqual(response.status_code, 403)

    def test_secret_key_value_rejected_in_config(self):
        self.client.force_login(self.superadmin)
        response = self.client.post(
            reverse("backup_management:destination_create"),
            {
                "name": "Leaky Dest",
                "destination_type": BackupDestination.DestinationType.SFTP,
                "config": '{"host": "dr.example.com", "password": "hunter2"}',
                "is_enabled": "on",
            },
        )
        # Form must reject plaintext secret material.
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            BackupDestination.objects.filter(name="Leaky Dest").exists(),
        )

    def test_duplicate_name_rejected(self):
        destination_service.register_destination(name="Dup Dest")
        self.client.force_login(self.superadmin)
        response = self.client.post(
            reverse("backup_management:destination_create"),
            {
                "name": "Dup Dest",
                "destination_type": BackupDestination.DestinationType.SFTP,
                "config": '{"host": "x"}',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            BackupDestination.objects.filter(name="Dup Dest").count(), 1,
        )
