"""Access control: the System Health Center is SUPER ADMINISTRATOR only.

Every page, action and export is enforced server-side; other roles,
students, ambassadors and anonymous visitors must never reach the data.
"""
from __future__ import annotations

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from accounts.services import sidebar_groups

from .helpers import EXPORT_URLS, PAGE_URLS, make_user


class SuperAdministratorAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.super_admin = make_user("shadmin", User.Role.SUPER_ADMINISTRATOR)
        cls.administrator = make_user("admin1", User.Role.ADMINISTRATOR)
        cls.audit_viewer = make_user("viewer1", User.Role.REPORTING_AUDIT_VIEWER)
        cls.content_manager = make_user("content1", User.Role.ACADEMIC_CONTENT_MANAGER)
        cls.student = make_user("student1", User.Role.STUDENT)
        cls.ambassador = make_user("amb1", User.Role.AMBASSADOR)

    def test_super_admin_can_open_every_page(self):
        self.client.force_login(self.super_admin)
        for name in PAGE_URLS:
            with self.subTest(url=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)

    def test_other_roles_receive_403_on_every_page(self):
        for user in (
            self.administrator,
            self.audit_viewer,
            self.content_manager,
            self.student,
            self.ambassador,
        ):
            self.client.force_login(user)
            for name in PAGE_URLS:
                with self.subTest(user=user.username, url=name):
                    response = self.client.get(reverse(name))
                    self.assertEqual(response.status_code, 403)
            self.client.logout()

    def test_anonymous_visitors_are_redirected_to_login(self):
        for name in PAGE_URLS:
            with self.subTest(url=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("accounts:login"), response["Location"])

    def test_post_actions_are_super_admin_only(self):
        self.client.force_login(self.administrator)
        response = self.client.post(reverse("system_health:run_checks"))
        self.assertEqual(response.status_code, 403)
        response = self.client.post(
            reverse("system_health:run_diagnostic", args=["test_database"])
        )
        self.assertEqual(response.status_code, 403)
        response = self.client.post(
            reverse("system_health:run_single_check", args=["database"])
        )
        self.assertEqual(response.status_code, 403)

    def test_post_actions_reject_anonymous(self):
        response = self.client.post(reverse("system_health:run_checks"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_exports_are_super_admin_only(self):
        self.client.force_login(self.student)
        for name in EXPORT_URLS:
            with self.subTest(url=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 403)

    def test_exports_work_for_super_admin(self):
        self.client.force_login(self.super_admin)
        csv_response = self.client.get(reverse("system_health:export_csv"))
        self.assertEqual(csv_response.status_code, 200)
        self.assertEqual(csv_response["Content-Type"], "text/csv")
        self.assertIn("Section", csv_response.content.decode("utf-8"))

        pdf_response = self.client.get(reverse("system_health:export_pdf"))
        self.assertEqual(pdf_response.status_code, 200)
        self.assertEqual(pdf_response["Content-Type"], "application/pdf")
        self.assertTrue(pdf_response.content.startswith(b"%PDF"))

    def test_unknown_diagnostic_returns_404_for_super_admin(self):
        self.client.force_login(self.super_admin)
        response = self.client.post(
            reverse("system_health:run_diagnostic", args=["drop_database"])
        )
        self.assertEqual(response.status_code, 404)

    def test_unknown_service_check_returns_404(self):
        self.client.force_login(self.super_admin)
        response = self.client.post(
            reverse("system_health:run_single_check", args=["not_a_service"])
        )
        self.assertEqual(response.status_code, 404)

    def test_sidebar_entry_only_for_super_admin(self):
        super_groups = sidebar_groups(self.super_admin)
        flat = [label for _group, links in super_groups for label, _url, _icon in links]
        self.assertIn("System Health Center", flat)

        for user in (self.administrator, self.student, self.ambassador):
            groups = sidebar_groups(user)
            labels = [label for _g, links in groups for label, _u, _i in links]
            with self.subTest(user=user.username):
                self.assertNotIn("System Health Center", labels)

    def test_run_checks_requires_csrf(self):
        # Django test client disables CSRF by default; enforce the middleware.
        self.client = self.client_class(enforce_csrf_checks=True)
        self.client.force_login(self.super_admin)
        response = self.client.post(reverse("system_health:run_checks"))
        self.assertEqual(response.status_code, 403)
