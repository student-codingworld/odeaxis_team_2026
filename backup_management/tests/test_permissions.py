"""Permission tests: the feature is exclusively Super Administrator.

Verifies server-side enforcement on direct URL access (hidden navigation
is never sufficient) for anonymous users and every other role.
"""
from __future__ import annotations

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from campaigns.tests import make_user

from backup_management.models import BackupRecord

from .test_models import make_destination, make_record

DASHBOARD_URLS = [
    "backup_management:dashboard",
    "backup_management:backup_history",
    "backup_management:destination_list",
    "backup_management:destination_create",
    "backup_management:retention_settings",
    "backup_management:protected_backups",
    "backup_management:recovery_center",
    "backup_management:alerts_list",
]

POST_URLS = [
    ("backup_management:backup_now", {}, {}),
    ("backup_management:destination_revoke", {"pk": None}, {}),
    ("backup_management:destination_rotate", {"pk": None}, {}),
]


class SuperAdministratorAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superadmin = make_user("bm_super", User.Role.SUPER_ADMINISTRATOR)
        cls.admin = make_user("bm_admin", User.Role.ADMINISTRATOR)
        cls.reporter = make_user("bm_reporter", User.Role.REPORTING_AUDIT_VIEWER)
        cls.manager = make_user("bm_manager", User.Role.INTERNSHIP_OFFER_MANAGER)
        cls.content = make_user("bm_content", User.Role.ACADEMIC_CONTENT_MANAGER)
        cls.student = make_user("bm_student", User.Role.STUDENT)
        cls.ambassador = make_user("bm_amb", User.Role.AMBASSADOR)

    def test_super_admin_can_access_all_pages(self):
        self.client.force_login(self.superadmin)
        for name in DASHBOARD_URLS:
            with self.subTest(url=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)

    def test_anonymous_redirected_to_login(self):
        for name in DASHBOARD_URLS:
            with self.subTest(url=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn("/accounts/login/", response["Location"])

    def test_other_roles_get_403(self):
        for user in (self.admin, self.reporter, self.manager,
                     self.content, self.student, self.ambassador):
            self.client.force_login(user)
            for name in DASHBOARD_URLS:
                with self.subTest(user=user.username, url=name):
                    response = self.client.get(reverse(name))
                    self.assertEqual(response.status_code, 403)
            self.client.logout()

    def test_post_operations_blocked_for_other_roles(self):
        destination = make_destination("Perm Dest")
        cases = [
            ("backup_management:backup_now", {}, {}),
            ("backup_management:destination_revoke", {"pk": destination.pk}, {}),
            ("backup_management:destination_rotate", {"pk": destination.pk}, {}),
            ("backup_management:destination_toggle",
             {"pk": destination.pk}, {"action": "disable"}),
        ]
        self.client.force_login(self.student)
        for name, kwargs, data in cases:
            with self.subTest(url=name):
                response = self.client.post(reverse(name, kwargs=kwargs), data)
                self.assertEqual(response.status_code, 403)

    def test_post_operations_allowed_for_super_admin(self):
        from unittest.mock import patch

        destination = make_destination("Perm Dest 2")
        self.client.force_login(self.superadmin)
        with patch(
            "backup_management.views.backup_service.spawn_detached_job",
            return_value=True,
        ):
            response = self.client.post(
                reverse("backup_management:backup_now"), {"kind": "DATABASE"},
            )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            BackupRecord.objects.filter(
                backup_type=BackupRecord.BackupType.MANUAL,
            ).exists()
        )

    def test_direct_detail_url_protected(self):
        record = make_record()
        self.client.force_login(self.student)
        response = self.client.get(
            reverse("backup_management:backup_details", kwargs={"pk": record.pk}),
        )
        self.assertEqual(response.status_code, 403)

    def test_restore_confirmation_only_initiator(self):
        from backup_management.models import BackupRestoreJob

        record = make_record()
        job = BackupRestoreJob.objects.create(
            backup=record, initiated_by=self.superadmin,
            target_database="codeaxis_recovery_x",
        )
        other_super = make_user("bm_super2", User.Role.SUPER_ADMINISTRATOR)
        self.client.force_login(other_super)
        response = self.client.get(
            reverse("backup_management:restore_confirmation", kwargs={"pk": job.pk}),
        )
        self.assertEqual(response.status_code, 403)


class AgentApiPermissionTests(TestCase):
    """Device API: bearer token required, no session fallback."""

    def setUp(self):
        from backup_management.services.destination_service import (
            register_destination,
        )

        self.destination, self.token = register_destination(name="API Dest")

    def test_pending_requires_token(self):
        response = self.client.get(reverse("backup_management:agent_pending"))
        self.assertEqual(response.status_code, 401)

    def test_pending_with_bad_token(self):
        response = self.client.get(
            reverse("backup_management:agent_pending"),
            HTTP_AUTHORIZATION="Bearer not-a-real-token",
        )
        self.assertEqual(response.status_code, 401)

    def test_heartbeat_with_valid_token(self):
        response = self.client.post(
            reverse("backup_management:agent_heartbeat"),
            data="{}",
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
        )
        self.assertEqual(response.status_code, 200)
        self.destination.refresh_from_db()
        self.assertIsNotNone(self.destination.last_heartbeat)

    def test_revoked_token_rejected(self):
        from backup_management.services.destination_service import revoke_credential

        revoke_credential(self.destination)
        response = self.client.get(
            reverse("backup_management:agent_pending"),
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
        )
        self.assertEqual(response.status_code, 401)

    def test_session_login_does_not_grant_agent_api(self):
        superadmin = make_user("bm_api_super", User.Role.SUPER_ADMINISTRATOR)
        self.client.force_login(superadmin)
        response = self.client.get(reverse("backup_management:agent_pending"))
        self.assertEqual(response.status_code, 401)
