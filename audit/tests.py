"""Phase 12: audit log viewer, filters, CSV export and read-only access."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from audit.services import log_audit
from campaigns.tests import make_user
from enrollments.tests import make_student as make_profile
from reports.models import ExportHistory
from reports.tests import make_reporting_user

UserModel = get_user_model()


class BaseAuditTests(TestCase):
    def setUp(self):
        self.reporter = make_reporting_user("auditreporter")
        self.superadmin = make_user("auditsuper", UserModel.Role.SUPER_ADMINISTRATOR)
        self.admin = make_user("auditadmin", UserModel.Role.ADMINISTRATOR)
        self.manager = make_user("auditmanager", UserModel.Role.INTERNSHIP_OFFER_MANAGER)
        self.content = make_user("auditcontent", UserModel.Role.ACADEMIC_CONTENT_MANAGER)
        self.student = make_profile("auditstudent", "Audit Student")
        self.entry = log_audit(
            action="STUDENT_ACTIVATED",
            user=self.admin,
            entity=self.student,
            description="Activated audit student.",
        )


class AuditAccessTests(BaseAuditTests):
    def test_anonymous_redirected_to_login(self):
        url = reverse("audit:log_list")
        response = self.client.get(url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={url}")

    def test_reporting_and_super_admin_have_access(self):
        for user in (self.reporter, self.superadmin):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("audit:log_list")).status_code, 200)
            self.assertEqual(
                self.client.get(
                    reverse("audit:log_detail", args=[self.entry.pk])
                ).status_code,
                200,
            )
            self.assertEqual(
                self.client.get(reverse("audit:log_export")).status_code, 200
            )

    def test_other_roles_receive_403(self):
        for user in (self.admin, self.manager, self.content, self.student.user):
            self.client.force_login(user)
            for url in (
                reverse("audit:log_list"),
                reverse("audit:log_detail", args=[self.entry.pk]),
                reverse("audit:log_export"),
            ):
                self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_audit_views_are_get_only(self):
        self.client.force_login(self.reporter)
        for url in (
            reverse("audit:log_list"),
            reverse("audit:log_export"),
            reverse("audit:log_detail", args=[self.entry.pk]),
        ):
            self.assertEqual(self.client.post(url).status_code, 405, url)

    def test_detail_shows_scrubbed_values(self):
        log_audit(
            action="TEAM_PASSWORD_RESET",
            user=self.superadmin,
            description="Reset password.",
            new_value={"password": "SuperSecret1!"},
        )
        entry = AuditLog.objects.get(action="TEAM_PASSWORD_RESET")
        self.assertEqual(entry.new_value["password"], "***redacted***")
        self.client.force_login(self.reporter)
        page = self.client.get(reverse("audit:log_detail", args=[entry.pk]))
        self.assertContains(page, "***redacted***")
        self.assertNotContains(page, "SuperSecret1!")


class AuditFilterTests(BaseAuditTests):
    def setUp(self):
        super().setUp()
        self.payment_entry = log_audit(
            action="PAYMENT_VERIFIED",
            user=self.admin,
            description="Verified a payment.",
        )
        self.denied_entry = log_audit(
            action="STUDENT_ACTIVATED",
            user=self.student.user,
            description="Student tried activation.",
            result_status=AuditLog.ResultStatus.DENIED,
        )

    def get_items(self, **params):
        self.client.force_login(self.reporter)
        response = self.client.get(reverse("audit:log_list"), params)
        self.assertEqual(response.status_code, 200)
        return list(response.context["items"])

    def test_action_filter(self):
        items = self.get_items(action="PAYMENT_VERIFIED")
        self.assertEqual([item.pk for item in items], [self.payment_entry.pk])

    def test_role_filter(self):
        items = self.get_items(role=UserModel.Role.ADMINISTRATOR)
        actions = {item.action for item in items}
        self.assertIn("PAYMENT_VERIFIED", actions)
        self.assertNotIn("TEAM_PASSWORD_RESET", actions)

    def test_result_filter(self):
        items = self.get_items(result="DENIED")
        self.assertEqual([item.pk for item in items], [self.denied_entry.pk])

    def test_search_filter(self):
        items = self.get_items(q="Verified a payment")
        self.assertEqual([item.pk for item in items], [self.payment_entry.pk])

    def test_date_range_filter(self):
        old = timezone.now() - timedelta(days=400)
        AuditLog.objects.filter(pk=self.entry.pk).update(timestamp=old)
        items = self.get_items(
            date_from=(timezone.now() - timedelta(days=30)).date().isoformat()
        )
        pks = {item.pk for item in items}
        self.assertNotIn(self.entry.pk, pks)
        self.assertIn(self.payment_entry.pk, pks)
        items = self.get_items(
            date_from=(timezone.now() - timedelta(days=500)).date().isoformat(),
            date_to=(timezone.now() - timedelta(days=300)).date().isoformat(),
        )
        self.assertEqual([item.pk for item in items], [self.entry.pk])

    def test_invalid_date_ignored(self):
        items = self.get_items(date_from="garbage")
        self.assertEqual(len(items), AuditLog.objects.count())

    def test_empty_filter_result(self):
        items = self.get_items(q="no-such-token-xyz")
        self.assertEqual(items, [])


class AuditExportTests(BaseAuditTests):
    def setUp(self):
        super().setUp()
        self.payment_entry = log_audit(
            action="PAYMENT_VERIFIED",
            user=self.admin,
            description="Verified a payment.",
        )

    def export(self, **params):
        self.client.force_login(self.reporter)
        return self.client.get(reverse("audit:log_export"), params)

    def test_export_csv_shape_and_content(self):
        response = self.export()
        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertIn("attachment", response["Content-Disposition"])
        content = response.content.decode()
        first_line = content.splitlines()[0]
        self.assertEqual(
            first_line.split(","),
            [
                "Timestamp",
                "User",
                "Role",
                "Action",
                "Entity type",
                "Entity ID",
                "Result",
                "IP address",
                "Description",
            ],
        )
        self.assertIn("STUDENT_ACTIVATED", content)

    def test_export_excludes_value_columns_and_secrets(self):
        AuditLog.objects.create(
            action="LEGACY_IMPORT",
            user=self.admin,
            user_role=UserModel.Role.ADMINISTRATOR,
            description="Legacy row with a raw secret.",
            new_value={"password": "RawPass99!"},
        )
        response = self.export()
        content = response.content.decode()
        self.assertNotIn("RawPass99!", content)
        self.assertNotIn("Old value", content)
        self.assertNotIn("New value", content)
        self.assertNotIn("old_value", content)
        self.assertNotIn("new_value", content)

    def test_export_applies_filters(self):
        response = self.export(action="PAYMENT_VERIFIED")
        content = response.content.decode()
        self.assertIn("PAYMENT_VERIFIED", content)
        self.assertNotIn("Activated audit student.", content)

    def test_export_records_history_and_audit_entry(self):
        before = ExportHistory.objects.count()
        response = self.export(action="PAYMENT_VERIFIED")
        self.assertEqual(ExportHistory.objects.count(), before + 1)
        export = ExportHistory.objects.get(report_key="audit-log")
        self.assertEqual(export.user, self.reporter)
        self.assertEqual(export.report_title, "Audit log")
        self.assertEqual(export.row_count, 1)
        self.assertEqual(export.params, {"action": "PAYMENT_VERIFIED"})
        self.assertTrue(
            AuditLog.objects.filter(
                action="REPORT_EXPORTED", description__icontains="Audit log"
            ).exists()
        )
        self.assertEqual(response.status_code, 200)


class AuditReadonlyTests(BaseAuditTests):
    OPERATIONAL = (
        "students:admin_list",
        "payments:payment_list",
        "certificates:certificate_list",
        "projects:allocation_list",
        "accounts:team_list",
    )

    def test_reporting_role_blocked_from_operational_actions(self):
        self.client.force_login(self.reporter)
        for name in self.OPERATIONAL:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_audit_log_entries_are_visible_not_editable(self):
        self.client.force_login(self.superadmin)
        page = self.client.get(reverse("audit:log_detail", args=[self.entry.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "STUDENT_ACTIVATED")
        listing = self.client.get(reverse("audit:log_list"))
        self.assertContains(listing, "Activated audit student.")
