"""Phase 2 team account management tests (Super Administrator only)."""
import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import User
from accounts.services import reset_user_password
from audit.models import AuditLog

UserModel = get_user_model()
PASSWORD = "S3cure!TestPassw0rd"


def make_user(username, role, password=PASSWORD):
    return UserModel.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=password,
        role=role,
    )


class TeamAccessTests(TestCase):
    def setUp(self):
        self.root = make_user("rootadmin", User.Role.SUPER_ADMINISTRATOR)
        self.client.force_login(self.root)

    def test_team_list_renders_with_search_and_filters(self):
        make_user("staffone", User.Role.ADMINISTRATOR)
        response = self.client.get(
            reverse("accounts:team_list"), {"q": "staffone", "role": "ADMINISTRATOR"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "staffone")

    def test_team_list_excludes_students(self):
        make_user("studentone", User.Role.STUDENT)
        response = self.client.get(reverse("accounts:team_list"))
        self.assertNotContains(response, "studentone")


class TeamCreateTests(TestCase):
    def setUp(self):
        self.root = make_user("rootadmin", User.Role.SUPER_ADMINISTRATOR)
        self.client.force_login(self.root)
        self.url = reverse("accounts:team_create")

    def _create(self, **overrides):
        data = {
            "username": "newstaff",
            "email": "newstaff@example.com",
            "first_name": "New",
            "last_name": "Staff",
            "role": User.Role.ADMINISTRATOR,
        }
        data.update(overrides)
        return self.client.post(self.url, data)

    def test_create_sets_role_and_forced_change(self):
        response = self._create()
        user = UserModel.objects.get(username="newstaff")
        self.assertRedirects(response, reverse("accounts:team_detail", args=[user.pk]))
        self.assertEqual(user.role, User.Role.ADMINISTRATOR)
        self.assertFalse(user.is_email_verified)
        self.assertTrue(user.must_change_password)
        self.assertEqual(user.account_status, User.AccountStatus.ACTIVE)
        self.assertTrue(user.is_active)
        # Stored credential is a hash, never plain text.
        self.assertTrue(user.password.startswith(("pbkdf2_", "argon2", "scrypt")))
        self.assertTrue(
            AuditLog.objects.filter(
                action="ACCOUNT_CREATED", entity_id=str(user.pk)
            ).exists()
        )

    def test_temp_password_shown_once_in_message(self):
        self._create()
        page = self.client.get(reverse("accounts:team_list"))
        self.assertContains(page, "Temporary password")

    def test_temporary_password_is_emailed_with_first_login_instructions(self):
        self._create()
        account_email = mail.outbox[0]
        self.assertEqual(account_email.to, ["newstaff@example.com"])
        self.assertIn("Temporary password:", account_email.body)
        self.assertIn("Use this temporary password for your first-time login", account_email.body)
        self.assertIn("CodeAxis panel", account_email.body)
        self.assertIn(reverse("accounts:login"), account_email.body)
        self.assertNotIn("Temporary password:", mail.outbox[-1].body)

    def test_student_role_rejected(self):
        response = self._create(
            role=User.Role.STUDENT, username="badrole", email="badrole@example.com"
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(UserModel.objects.filter(username="badrole").exists())

    def test_duplicate_username_rejected(self):
        make_user("dupe", User.Role.ADMINISTRATOR)
        response = self._create(username="dupe", email="other@example.com")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(UserModel.objects.filter(username="dupe").count(), 1)

    def test_new_staff_login_forced_to_change_password(self):
        response = self._create()
        detail = self.client.get(response.url)
        match = re.search(r"Temporary password: ([^\s<]+)", detail.content.decode())
        self.assertIsNotNone(match)
        temp_password = match.group(1)

        member = Client()
        self.assertFalse(member.login(username="newstaff", password=temp_password))
        otp_code = re.search(
            r"(?<!\d)\d{6}(?!\d)", mail.outbox[-1].body
        ).group()
        verification = member.post(
            reverse("accounts:verify_team_email"),
            {
                "action": "verify",
                "email": "newstaff@example.com",
                "code": otp_code,
            },
        )
        self.assertRedirects(verification, reverse("accounts:login"))
        self.assertTrue(member.login(username="newstaff", password=temp_password))
        dashboard = member.get(reverse("accounts:admin_dashboard"))
        self.assertRedirects(dashboard, reverse("accounts:change_password"))


class TeamStatusTests(TestCase):
    def setUp(self):
        self.root = make_user("rootadmin", User.Role.SUPER_ADMINISTRATOR)
        self.target = make_user("stafftwo", User.Role.ADMINISTRATOR)
        self.client.force_login(self.root)
        self.status_url = reverse("accounts:team_status", args=[self.target.pk])

    def test_suspend_then_activate(self):
        self.client.post(self.status_url, {"action": "suspend"})
        self.target.refresh_from_db()
        self.assertEqual(self.target.account_status, User.AccountStatus.SUSPENDED)
        self.assertFalse(self.target.is_active)

        self.client.post(self.status_url, {"action": "activate"})
        self.target.refresh_from_db()
        self.assertEqual(self.target.account_status, User.AccountStatus.ACTIVE)
        self.assertTrue(self.target.is_active)
        self.assertTrue(
            AuditLog.objects.filter(
                action="ACCOUNT_STATUS_CHANGED", entity_id=str(self.target.pk)
            ).exists()
        )

    def test_unknown_action_rejected(self):
        response = self.client.post(self.status_url, {"action": "explode"})
        self.assertEqual(response.status_code, 302)
        self.target.refresh_from_db()
        self.assertEqual(self.target.account_status, User.AccountStatus.ACTIVE)


class TeamPasswordResetTests(TestCase):
    def setUp(self):
        self.root = make_user("rootadmin", User.Role.SUPER_ADMINISTRATOR)
        self.target = make_user("staffthree", User.Role.ADMINISTRATOR)
        self.url = reverse("accounts:team_reset_password", args=[self.target.pk])

    def test_reset_invalidates_old_password_and_revokes_sessions(self):
        member = Client()
        member.force_login(self.target)
        self.assertEqual(
            member.get(reverse("accounts:admin_dashboard")).status_code, 200
        )

        self.client.force_login(self.root)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 302)

        self.target.refresh_from_db()
        self.assertFalse(self.target.check_password(PASSWORD))
        self.assertTrue(self.target.must_change_password)

        # The member's previous session no longer resolves to a user.
        stale = member.get(reverse("accounts:admin_dashboard"))
        self.assertEqual(stale.status_code, 302)

    def test_temp_password_from_service_works(self):
        temp = reset_user_password(self.target, actor=self.root)
        self.assertNotEqual(temp, PASSWORD)
        self.assertTrue(self.target.check_password(temp))
        self.assertTrue(self.target.must_change_password)


class RevokeSessionsTests(TestCase):
    def test_revoke_removes_user_sessions(self):
        root = make_user("rootadmin", User.Role.SUPER_ADMINISTRATOR)
        target = make_user("stafffour", User.Role.ADMINISTRATOR)

        member = Client()
        member.force_login(target)
        self.assertEqual(
            member.get(reverse("accounts:admin_dashboard")).status_code, 200
        )

        admin = Client()
        admin.force_login(root)
        response = admin.post(reverse("accounts:team_revoke_sessions", args=[target.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            AuditLog.objects.filter(
                action="SESSIONS_REVOKED", entity_id=str(target.pk)
            ).exists()
        )

        # Target's session is gone: dashboard now redirects to login.
        stale = member.get(reverse("accounts:admin_dashboard"))
        self.assertEqual(stale.status_code, 302)
