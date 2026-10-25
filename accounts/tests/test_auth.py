"""Phase 2 authentication, role-redirect and access-control tests."""
import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from accounts.middleware import ForcePasswordChangeMiddleware
from accounts.models import User
from accounts.services import role_dashboard_url, set_account_status
from audit.models import AuditLog

UserModel = get_user_model()

PASSWORD = "S3cure!TestPassw0rd"

ROLE_DASHBOARD_URLS = {
    User.Role.SUPER_ADMINISTRATOR: "accounts:super_admin_dashboard",
    User.Role.ADMINISTRATOR: "accounts:admin_dashboard",
    User.Role.INTERNSHIP_OFFER_MANAGER: "accounts:internship_manager_dashboard",
    User.Role.ACADEMIC_CONTENT_MANAGER: "accounts:content_manager_dashboard",
    User.Role.REPORTING_AUDIT_VIEWER: "accounts:reports_dashboard",
    User.Role.STUDENT: "accounts:student_dashboard",
}


def make_user(username="member", role=User.Role.STUDENT, **kwargs):
    return UserModel.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=kwargs.pop("password", PASSWORD),
        role=role,
        **kwargs,
    )


class LoginTests(TestCase):
    def setUp(self):
        self.url = reverse("accounts:login")

    def test_login_success_redirects_to_role_dashboard(self):
        for role, url_name in ROLE_DASHBOARD_URLS.items():
            with self.subTest(role=role):
                username = f"user_{role.lower()}"
                user = make_user(username=username, role=role)
                response = self.client.post(
                    self.url, {"username": username, "password": PASSWORD}
                )
                self.assertRedirects(response, role_dashboard_url(role))
                user.delete()

    def test_login_wrong_password_rejected_and_audited(self):
        make_user(username="alice", role=User.Role.STUDENT)
        response = self.client.post(
            self.url, {"username": "alice", "password": "wrong-password"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.client.session.get("_auth_user_id"))
        self.assertTrue(
            AuditLog.objects.filter(
                action="LOGIN_FAILED", result_status=AuditLog.ResultStatus.FAILURE
            ).exists()
        )

    def test_login_success_creates_audit_record(self):
        make_user(username="bob", role=User.Role.ADMINISTRATOR)
        self.client.post(self.url, {"username": "bob", "password": PASSWORD})
        entry = AuditLog.objects.filter(action="LOGIN", user__username="bob").first()
        self.assertIsNotNone(entry)
        self.assertEqual(entry.result_status, AuditLog.ResultStatus.SUCCESS)
        self.assertEqual(entry.user_role, User.Role.ADMINISTRATOR)

    def test_login_page_renders(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "registration/login.html")


class LogoutTests(TestCase):
    def test_logout_post_clears_session_and_audits(self):
        user = make_user(username="carol", role=User.Role.STUDENT)
        self.client.force_login(user)
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("core:home"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(AuditLog.objects.filter(action="LOGOUT", user=user).exists())


class RoleRedirectTests(TestCase):
    def test_success_url_maps_every_role(self):
        for role, url_name in ROLE_DASHBOARD_URLS.items():
            with self.subTest(role=role):
                self.assertEqual(role_dashboard_url(role), reverse(url_name))


class UnauthorizedAccessTests(TestCase):
    def test_anonymous_redirected_to_login(self):
        response = self.client.get(reverse("accounts:admin_dashboard"))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('accounts:admin_dashboard')}",
        )

    def test_student_forbidden_from_admin_dashboard(self):
        user = make_user(username="stu1", role=User.Role.STUDENT)
        self.client.force_login(user)
        response = self.client.get(reverse("accounts:admin_dashboard"))
        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "403.html")

    def test_non_super_admin_forbidden_from_team_management(self):
        for role in (
            User.Role.ADMINISTRATOR,
            User.Role.INTERNSHIP_OFFER_MANAGER,
            User.Role.ACADEMIC_CONTENT_MANAGER,
            User.Role.REPORTING_AUDIT_VIEWER,
            User.Role.STUDENT,
        ):
            with self.subTest(role=role):
                user = make_user(username=f"no_{role.lower()}", role=role)
                self.client.force_login(user)
                self.assertEqual(
                    self.client.get(reverse("accounts:team_list")).status_code, 403
                )
                self.assertEqual(
                    self.client.get(reverse("accounts:team_create")).status_code, 403
                )
                self.client.logout()
                user.delete()

    def test_super_admin_can_access_team_management(self):
        user = make_user(username="rootadmin", role=User.Role.SUPER_ADMINISTRATOR)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("accounts:team_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("accounts:team_create")).status_code, 200)


class DeactivatedAccountTests(TestCase):
    def test_non_active_statuses_cannot_login(self):
        for status in (
            User.AccountStatus.INACTIVE,
            User.AccountStatus.SUSPENDED,
            User.AccountStatus.LOCKED,
        ):
            with self.subTest(status=status):
                username = f"blocked_{status.lower()}"
                user = make_user(username=username, role=User.Role.STUDENT)
                set_account_status(user, status)
                self.assertFalse(
                    self.client.login(username=username, password=PASSWORD)
                )
                user.delete()

    def test_suspension_revokes_existing_session(self):
        user = make_user(username="late", role=User.Role.STUDENT)
        self.client.force_login(user)
        self.assertEqual(
            self.client.get(reverse("accounts:student_dashboard")).status_code, 200
        )
        set_account_status(user, User.AccountStatus.SUSPENDED)
        response = self.client.get(reverse("accounts:student_dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)


class ForcedPasswordChangeTests(TestCase):
    def setUp(self):
        self.user = make_user(username="tempuser", role=User.Role.STUDENT)
        self.user.must_change_password = True
        self.user.save(update_fields=["must_change_password"])
        self.client.force_login(self.user)
        self.change_url = reverse("accounts:change_password")

    def test_flagged_user_redirected_from_any_page(self):
        response = self.client.get(reverse("accounts:student_dashboard"))
        self.assertRedirects(response, self.change_url)

    def test_flagged_user_can_access_change_and_logout(self):
        self.assertEqual(self.client.get(self.change_url).status_code, 200)
        self.assertEqual(
            self.client.post(reverse("accounts:logout")).status_code, 302
        )

    def test_change_clears_flag_and_audits(self):
        response = self.client.post(
            self.change_url,
            {
                "old_password": PASSWORD,
                "new_password1": "Br@ndNewPassw0rd42",
                "new_password2": "Br@ndNewPassw0rd42",
            },
        )
        self.user.refresh_from_db()
        self.assertFalse(self.user.must_change_password)
        self.assertRedirects(response, role_dashboard_url(User.Role.STUDENT))
        self.assertTrue(
            AuditLog.objects.filter(
                action="PASSWORD_CHANGED", user=self.user
            ).exists()
        )
        # Dashboard is reachable now.
        self.assertEqual(
            self.client.get(reverse("accounts:student_dashboard")).status_code, 200
        )

    def test_middleware_is_registered(self):
        from django.conf import settings

        self.assertIn(
            "accounts.middleware.ForcePasswordChangeMiddleware",
            settings.MIDDLEWARE,
        )
        self.assertTrue(callable(ForcePasswordChangeMiddleware))


class PasswordResetFoundationTests(TestCase):
    def test_reset_request_sends_email(self):
        user = make_user(username="resetme", role=User.Role.STUDENT)
        response = self.client.post(
            reverse("accounts:password_reset"), {"email": user.email}
        )
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(user.email, mail.outbox[0].to)

    def test_full_reset_flow_sets_new_password(self):
        user = make_user(username="resetflow", role=User.Role.STUDENT)
        self.client.post(reverse("accounts:password_reset"), {"email": user.email})
        body = mail.outbox[0].body
        match = re.search(r"http://testserver(/[^\s]+)", body)
        self.assertIsNotNone(match, f"No reset link in email body: {body}")
        confirm_url = match.group(1)

        response = self.client.get(confirm_url, follow=True)
        self.assertEqual(response.status_code, 200)
        # The confirm form posts back to the same URL it was rendered on.
        post_url = response.wsgi_request.path
        response = self.client.post(
            post_url,
            {
                "new_password1": "Reset!Passw0rd77",
                "new_password2": "Reset!Passw0rd77",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.check_password("Reset!Passw0rd77"))


class RoleGroupsTests(TestCase):
    def test_six_role_groups_exist(self):
        from django.contrib.auth.models import Group

        names = set(Group.objects.values_list("name", flat=True))
        for role, _label in User.Role.choices:
            self.assertIn(role, names)
