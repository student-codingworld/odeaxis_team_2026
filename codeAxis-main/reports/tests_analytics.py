"""Analytics & Live Dashboard tests.

Covers: access control for the Reports & Audit Manager roles, read-only
KPI/chart aggregation, filter scoping, the session-isolated CSV explorer
(validation matrix, aggregation, isolation), and the frontend assets the
dashboard page depends on. Nothing here writes to business tables.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from accounts.services import sidebar_groups
from audit.models import AuditLog
from audit.services import log_audit
from campaigns.tests import (
    make_batch,
    make_campaign,
    make_program,
    make_user,
)
from certificates.models import Certificate
from enrollments.models import Enrollment
from enrollments.tests import make_student as make_profile
from examinations.models import ExamAttempt
from payments.models import Payment
from payments.services import get_or_create_payment
from payments.tests import make_paid_enrollment
from reports.models import ExportHistory, SavedFilter
from reports.tests import make_reporting_user
from students.models import StudentProfile

UserModel = get_user_model()

BUSINESS_MODELS = (
    AuditLog,
    ExportHistory,
    SavedFilter,
    Enrollment,
    Payment,
    Certificate,
    ExamAttempt,
    StudentProfile,
    UserModel,
)


def table_counts() -> dict:
    return {model._meta.label: model.objects.count() for model in BUSINESS_MODELS}


def kpi(payload: dict, key: str) -> dict:
    for item in payload["kpis"]:
        if item["key"] == key:
            return item
    raise AssertionError(f"KPI {key!r} not present in payload")


def chart(payload: dict, chart_id: str) -> dict:
    if chart_id not in payload["charts"]:
        raise AssertionError(f"Chart {chart_id!r} not present in payload")
    return payload["charts"][chart_id]


def sidebar_labels(user) -> list:
    return [
        label
        for _group, links in sidebar_groups(user)
        for label, _url, _icon in links
    ]


class AnalyticsTestCase(TestCase):
    def setUp(self):
        self.reporter = make_reporting_user("analyticsreporter")
        self.superadmin = make_user(
            "analyticssuper", UserModel.Role.SUPER_ADMINISTRATOR
        )
        self.admin = make_user("analyticsadmin", UserModel.Role.ADMINISTRATOR)
        self.manager = make_user(
            "analyticsmanager", UserModel.Role.INTERNSHIP_OFFER_MANAGER
        )
        self.content = make_user(
            "analyticscontent", UserModel.Role.ACADEMIC_CONTENT_MANAGER
        )
        self.student = make_profile("analyticsstudent", "Analytics Student")
        self.ambassador = make_user(
            "analyticsambassador", UserModel.Role.AMBASSADOR
        )
        self.page_url = reverse("reports:analytics")
        self.data_url = reverse("reports:analytics_data")
        self.state_url = reverse("reports:analytics_csv_state")
        self.upload_url = reverse("reports:analytics_csv_upload")
        self.chart_url = reverse("reports:analytics_csv_chart")
        self.clear_url = reverse("reports:analytics_csv_clear")

    def get_payload(self, **params) -> dict:
        response = self.client.get(self.data_url, params)
        self.assertEqual(response.status_code, 200, response.content[:400])
        payload = response.json()
        self.assertTrue(payload.get("ok"))
        return payload

    def upload(
        self,
        content=b"a,b\n1,2\n",
        name="data.csv",
        content_type="text/csv",
        client=None,
    ):
        client = client or self.client
        return client.post(
            self.upload_url,
            {"file": SimpleUploadedFile(name, content, content_type=content_type)},
        )

    def upload_ok(self, **kwargs) -> dict:
        response = self.upload(**kwargs)
        self.assertEqual(response.status_code, 200, response.content[:400])
        body = response.json()
        self.assertTrue(body.get("ok"))
        return body


class AnalyticsAccessTests(AnalyticsTestCase):
    def test_anonymous_redirected_to_login(self):
        login_url = reverse("accounts:login")
        for url in (self.page_url, self.data_url, self.state_url):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn(login_url, response.url)
            self.assertIn("next=", response.url)
        for url in (self.upload_url, self.chart_url, self.clear_url):
            response = self.client.post(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn(login_url, response.url)

    def test_authorized_roles_can_access_all_endpoints(self):
        for user in (self.reporter, self.superadmin):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.page_url).status_code, 200)
            self.assertEqual(self.client.get(self.data_url).status_code, 200)
            self.assertEqual(self.client.get(self.state_url).status_code, 200)
            self.assertEqual(
                self.client.post(self.clear_url).status_code, 200
            )
            self.client.logout()

    def test_unauthorized_roles_get_403(self):
        forbidden_users = (
            self.admin,
            self.manager,
            self.content,
            self.student.user,
            self.ambassador,
        )
        requests = (
            ("get", self.page_url),
            ("get", self.data_url),
            ("get", self.state_url),
            ("post", self.upload_url),
            ("post", self.chart_url),
            ("post", self.clear_url),
        )
        for user in forbidden_users:
            self.client.force_login(user)
            for method, url in requests:
                response = getattr(self.client, method)(url)
                self.assertEqual(
                    response.status_code, 403, (user.username, method, url)
                )
            self.client.logout()

    def test_method_restrictions(self):
        self.client.force_login(self.reporter)
        self.assertEqual(self.client.post(self.page_url).status_code, 405)
        self.assertEqual(self.client.post(self.data_url).status_code, 405)
        self.assertEqual(self.client.post(self.state_url).status_code, 405)
        self.assertEqual(self.client.get(self.upload_url).status_code, 405)
        self.assertEqual(self.client.get(self.chart_url).status_code, 405)
        self.assertEqual(self.client.get(self.clear_url).status_code, 405)

    def test_page_contains_dashboard_shell(self):
        self.client.force_login(self.reporter)
        response = self.client.get(self.page_url)
        self.assertContains(response, "Analytics &amp; Live Dashboard")
        self.assertContains(response, f'data-url-data="{self.data_url}"')
        self.assertContains(response, f'data-url-csv-upload="{self.upload_url}"')
        self.assertContains(response, 'id="analyticsFilters"')
        self.assertContains(response, 'id="csvUploadForm"')
        self.assertContains(response, 'id="analyticsRefresh"')
        self.assertContains(response, 'id="analyticsUpdated"')
        self.assertContains(response, "Auto-refresh")
        self.assertContains(response, "Clear filters")
        self.assertContains(response, "chart.umd.min.js")
        self.assertContains(response, "js/analytics_dashboard.js")
        self.assertContains(response, "css/analytics.css")
        self.assertContains(response, "<noscript>")

    def test_sidebar_link_only_for_authorized_roles(self):
        self.assertIn("Analytics & Live Dashboard", sidebar_labels(self.reporter))
        self.assertIn(
            "Analytics & Live Dashboard", sidebar_labels(self.superadmin)
        )
        for user in (
            self.admin,
            self.manager,
            self.content,
            self.student.user,
            self.ambassador,
        ):
            self.assertNotIn(
                "Analytics & Live Dashboard", sidebar_labels(user)
            )

    def test_existing_report_routes_still_work(self):
        self.client.force_login(self.superadmin)
        self.assertEqual(self.client.get(reverse("reports:menu")).status_code, 200)
        self.assertEqual(
            self.client.get(
                reverse("reports:report_detail", args=["revenue"])
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("reports:export_history")).status_code, 200
        )
        self.assertEqual(self.client.get(self.page_url).status_code, 200)


class AnalyticsDataTests(AnalyticsTestCase):
    def test_payload_structure(self):
        self.client.force_login(self.reporter)
        payload = self.get_payload()

        self.assertEqual(payload["refresh_seconds"], 30)
        self.assertTrue(payload["generated_at"])
        self.assertEqual(
            set(payload["filters"]),
            {"date_from", "date_to", "action", "role", "result", "category"},
        )
        self.assertEqual(len(payload["kpis"]), 10)
        self.assertEqual(
            [section["id"] for section in payload["sections"]],
            ["audit", "auth", "reports", "business"],
        )
        # 6 audit + 4 auth + 3 report + 8 business charts.
        self.assertEqual(len(payload["charts"]), 21)
        for section in payload["sections"]:
            self.assertTrue(section["title"])
            for chart_id in section["charts"]:
                definition = chart(payload, chart_id)
                self.assertEqual(definition["id"], chart_id)
                self.assertTrue(definition["title"])
                self.assertIn(
                    definition["kind"], ("line", "bar", "doughnut", "pie")
                )
                self.assertIsInstance(definition["labels"], list)
                self.assertIsInstance(definition["series"], list)
                self.assertIsInstance(definition["empty"], bool)
                self.assertIsInstance(definition["available"], bool)
                for series in definition["series"]:
                    self.assertIsInstance(series["data"], list)
                    self.assertEqual(
                        len(series["data"]), len(definition["labels"])
                    )

    def test_report_status_distribution_marked_unavailable(self):
        self.client.force_login(self.reporter)
        payload = self.get_payload()
        definition = chart(payload, "report_status_distribution")
        self.assertFalse(definition["available"])
        self.assertTrue(definition["empty"])
        self.assertIn("not tracked", definition["note"])

    def test_kpis_aggregate_seeded_records(self):
        self.client.force_login(self.reporter)  # signal logs one LOGIN row
        log_audit(action="SEED_OK", user=self.admin, description="ok")
        log_audit(
            action="SEED_BAD",
            user=self.admin,
            description="bad",
            result_status=AuditLog.ResultStatus.FAILURE,
        )
        log_audit(
            action="SEED_DENIED",
            user=self.admin,
            description="denied",
            result_status=AuditLog.ResultStatus.DENIED,
        )
        log_audit(
            action="REPORT_GENERATED",
            user=self.reporter,
            description="report",
            new_value={"report": "revenue", "rows": 3, "source": "detail"},
        )
        ExportHistory.objects.create(
            user=self.reporter,
            report_key="revenue",
            report_title="Verified revenue",
            format="CSV",
            row_count=3,
            params={},
        )
        ExportHistory.objects.create(
            user=self.reporter,
            report_key="student-registrations",
            report_title="Registrations",
            format="CSV",
            row_count=9,
            params={},
        )

        wide = {"date_from": "2000-01-01", "date_to": "2100-12-31"}
        payload = self.get_payload(**wide)

        self.assertEqual(
            kpi(payload, "audit_events")["value"], AuditLog.objects.count()
        )
        self.assertEqual(
            kpi(payload, "successful_activities")["value"],
            AuditLog.objects.filter(
                result_status=AuditLog.ResultStatus.SUCCESS
            ).count(),
        )
        self.assertEqual(kpi(payload, "failed_activities")["value"], 1)
        self.assertEqual(kpi(payload, "denied_activities")["value"], 1)
        self.assertEqual(kpi(payload, "reports_generated")["value"], 1)
        self.assertEqual(kpi(payload, "csv_exports")["value"], 2)
        self.assertEqual(
            kpi(payload, "registered_users")["value"], UserModel.objects.count()
        )
        self.assertEqual(
            kpi(payload, "active_accounts")["value"],
            UserModel.objects.filter(
                account_status=UserModel.AccountStatus.ACTIVE
            ).count(),
        )
        self.assertEqual(kpi(payload, "signed_in_users")["value"], 1)
        self.assertEqual(kpi(payload, "payments_pending")["value"], 0)
        for item in payload["kpis"]:
            self.assertTrue(item["available"], item["key"])
            self.assertTrue(item["display"], item["key"])

        split = chart(payload, "audit_result_split")["series"][0]["data"]
        self.assertEqual(
            split,
            [
                AuditLog.objects.filter(
                    result_status=AuditLog.ResultStatus.SUCCESS
                ).count(),
                1,
                1,
            ],
        )

    def test_empty_dataset_renders_zero_kpis_and_empty_charts(self):
        self.client.force_login(self.reporter)
        # Drop the signal-created LOGIN row so the state is truly empty.
        AuditLog.objects.all().delete()
        payload = self.get_payload()

        for key in (
            "audit_events",
            "signed_in_users",
            "reports_generated",
            "csv_exports",
            "successful_activities",
            "failed_activities",
            "denied_activities",
            "payments_pending",
        ):
            self.assertEqual(kpi(payload, key)["value"], 0, key)

        for chart_id, definition in payload["charts"].items():
            self.assertTrue(definition["empty"], chart_id)
            if chart_id == "report_status_distribution":
                self.assertFalse(definition["available"], chart_id)
            else:
                self.assertTrue(definition["available"], chart_id)

    def test_date_range_filter_excludes_old_rows(self):
        self.client.force_login(self.reporter)
        old = log_audit(
            action="ANCIENT_EVENT", user=self.admin, description="old"
        )
        AuditLog.objects.filter(pk=old.pk).update(
            timestamp=timezone.now() - timedelta(days=100)
        )

        payload = self.get_payload()
        self.assertNotIn(
            "ANCIENT_EVENT", chart(payload, "audit_top_actions")["labels"]
        )
        today = timezone.localdate()
        expected = AuditLog.objects.filter(
            timestamp__date__gte=today - timedelta(days=29),
            timestamp__date__lte=today,
        ).count()
        self.assertEqual(kpi(payload, "audit_events")["value"], expected)

        wide = self.get_payload(
            date_from="2000-01-01", date_to="2100-12-31"
        )
        self.assertIn(
            "ANCIENT_EVENT", chart(wide, "audit_top_actions")["labels"]
        )
        self.assertEqual(
            kpi(wide, "audit_events")["value"], AuditLog.objects.count()
        )

    def test_inverted_date_range_returns_400(self):
        self.client.force_login(self.reporter)
        response = self.client.get(
            self.data_url,
            {"date_from": "2026-05-01", "date_to": "2026-01-01"},
        )
        self.assertEqual(response.status_code, 400)
        body = response.json()
        self.assertFalse(body["ok"])
        self.assertIn("from date", body["error"])

    def test_invalid_dates_fall_back_to_default_window(self):
        self.client.force_login(self.reporter)
        payload = self.get_payload(date_from="junk", date_to="also-junk")
        today = timezone.localdate()
        self.assertEqual(
            payload["filters"]["date_from"], (today - timedelta(days=29)).isoformat()
        )
        self.assertEqual(payload["filters"]["date_to"], today.isoformat())

    def test_invalid_result_and_category_are_ignored(self):
        self.client.force_login(self.reporter)
        payload = self.get_payload(result="NOT_A_RESULT", category="Nope")
        self.assertEqual(payload["filters"]["result"], "")
        self.assertEqual(payload["filters"]["category"], "")

    def test_action_filter_scopes_audit_section_only(self):
        self.client.force_login(self.reporter)
        log_audit(action="PAYMENT_VERIFIED", user=self.admin, description="a")
        log_audit(action="PAYMENT_VERIFIED", user=self.admin, description="b")
        log_audit(action="STUDENT_ACTIVATED", user=self.admin, description="c")

        payload = self.get_payload(action="PAYMENT_VERIFIED")
        self.assertEqual(kpi(payload, "audit_events")["value"], 2)
        top = chart(payload, "audit_top_actions")
        self.assertEqual(top["labels"], ["PAYMENT_VERIFIED"])
        self.assertEqual(top["series"][0]["data"], [2])

        # The action filter is scoped to the audit section: authentication
        # charts keep showing all login rows.
        login_total = sum(
            chart(payload, "auth_logins_timeline")["series"][0]["data"]
        )
        self.assertEqual(
            login_total, AuditLog.objects.filter(action="LOGIN").count()
        )
        self.assertGreater(login_total, 0)

    def test_role_filter_scopes_audit_section(self):
        self.client.force_login(self.reporter)
        log_audit(action="ROLE_EVENT", user=self.admin, description="admin")
        log_audit(action="ROLE_EVENT", user=self.manager, description="mgr")

        payload = self.get_payload(role=UserModel.Role.ADMINISTRATOR)
        self.assertEqual(kpi(payload, "audit_events")["value"], 1)
        users = chart(payload, "audit_top_users")
        self.assertEqual(users["labels"], ["analyticsadmin"])
        self.assertEqual(users["series"][0]["data"], [1])

    def test_result_filter_narrows_detail_but_not_breakdown(self):
        self.client.force_login(self.reporter)
        log_audit(action="R_OK", user=self.admin)
        log_audit(
            action="R_BAD",
            user=self.admin,
            result_status=AuditLog.ResultStatus.FAILURE,
        )
        log_audit(
            action="R_NO",
            user=self.admin,
            result_status=AuditLog.ResultStatus.DENIED,
        )

        payload = self.get_payload(
            result=AuditLog.ResultStatus.FAILURE, date_from="2000-01-01"
        )
        self.assertEqual(kpi(payload, "audit_events")["value"], 1)
        self.assertEqual(
            sum(chart(payload, "audit_timeline")["series"][0]["data"]), 1
        )
        # Cards that are "by result" ignore the result filter.
        success_count = AuditLog.objects.filter(
            result_status=AuditLog.ResultStatus.SUCCESS
        ).count()
        self.assertEqual(
            kpi(payload, "successful_activities")["value"], success_count
        )
        self.assertEqual(
            chart(payload, "audit_result_split")["series"][0]["data"],
            [success_count, 1, 1],
        )

    def test_category_filter_scopes_report_section(self):
        self.client.force_login(self.reporter)
        ExportHistory.objects.create(
            user=self.reporter,
            report_key="revenue",
            report_title="Verified revenue",
            format="CSV",
            row_count=3,
            params={},
        )
        ExportHistory.objects.create(
            user=self.reporter,
            report_key="student-registrations",
            report_title="Registrations",
            format="CSV",
            row_count=9,
            params={},
        )
        log_audit(
            action="REPORT_GENERATED",
            user=self.reporter,
            new_value={"report": "revenue", "rows": 3, "source": "detail"},
        )
        log_audit(
            action="REPORT_GENERATED",
            user=self.reporter,
            new_value={"report": "enrollments", "rows": 4, "source": "detail"},
        )

        unfiltered = self.get_payload(date_from="2000-01-01")
        self.assertEqual(kpi(unfiltered, "csv_exports")["value"], 2)
        self.assertEqual(kpi(unfiltered, "reports_generated")["value"], 2)
        self.assertEqual(
            set(chart(unfiltered, "export_categories")["labels"]),
            {"Finance", "Students & registrations"},
        )

        payload = self.get_payload(category="Finance", date_from="2000-01-01")
        self.assertEqual(kpi(payload, "csv_exports")["value"], 1)
        self.assertEqual(kpi(payload, "reports_generated")["value"], 1)
        self.assertEqual(
            chart(payload, "export_categories")["labels"], ["Finance"]
        )

    def test_timeline_labels_cover_selected_range(self):
        self.client.force_login(self.reporter)
        today = timezone.localdate()
        payload = self.get_payload(
            date_from=(today - timedelta(days=4)).isoformat(),
            date_to=today.isoformat(),
        )
        labels = chart(payload, "audit_timeline")["labels"]
        self.assertEqual(len(labels), 5)
        self.assertEqual(labels[0], (today - timedelta(days=4)).isoformat())
        self.assertEqual(labels[-1], today.isoformat())

    def test_page_view_is_audited(self):
        self.client.force_login(self.reporter)
        before = AuditLog.objects.filter(action="ANALYTICS_VIEWED").count()
        response = self.client.get(self.page_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            AuditLog.objects.filter(action="ANALYTICS_VIEWED").count(), before + 1
        )

    def test_data_endpoint_is_read_only(self):
        self.client.force_login(self.reporter)
        log_audit(action="SEED", user=self.admin, description="seed")
        ExportHistory.objects.create(
            user=self.reporter,
            report_key="revenue",
            report_title="Verified revenue",
            format="CSV",
            row_count=1,
            params={},
        )
        before = table_counts()
        for params in (
            {},
            {"action": "SEED"},
            {"role": UserModel.Role.ADMINISTRATOR},
            {"result": AuditLog.ResultStatus.SUCCESS},
            {"category": "Finance"},
            {"date_from": "2000-01-01", "date_to": "2100-01-01"},
        ):
            self.get_payload(**params)
        self.assertEqual(table_counts(), before)


class BusinessAnalyticsTests(AnalyticsTestCase):
    def setUp(self):
        super().setUp()
        self.campaign = make_campaign(is_published=True)
        self.program = make_program()
        self.batch = make_batch(self.campaign, self.program)
        self.client.force_login(self.reporter)

    def test_enrollment_and_payment_records_appear(self):
        student = make_profile("bizstudent", "Biz Student")
        enrollment = make_paid_enrollment(student, self.batch, actor=self.admin)
        payment = get_or_create_payment(enrollment)
        Payment.objects.filter(pk=payment.pk).update(
            status=Payment.Status.SUBMITTED
        )

        payload = self.get_payload()
        self.assertEqual(kpi(payload, "payments_pending")["value"], 1)

        statuses = chart(payload, "enrollment_statuses")
        self.assertEqual(sum(statuses["series"][0]["data"]), 1)

        payment_statuses = chart(payload, "payment_statuses")
        self.assertEqual(sum(payment_statuses["series"][0]["data"]), 1)

        today = timezone.localdate().isoformat()
        timeline = chart(payload, "enrollments_timeline")
        index = timeline["labels"].index(today)
        self.assertEqual(timeline["series"][0]["data"][index], 1)

    def test_no_verified_payments_means_empty_revenue_timeline(self):
        student = make_profile("bizstudent2", "Biz Student Two")
        enrollment = make_paid_enrollment(student, self.batch, actor=self.admin)
        get_or_create_payment(enrollment)
        payload = self.get_payload()
        self.assertTrue(chart(payload, "payments_timeline")["empty"])
        self.assertEqual(kpi(payload, "payments_pending")["value"], 0)


class CsvExplorerTests(AnalyticsTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.reporter)

    def test_valid_upload_returns_metadata_and_preview(self):
        body = self.upload_ok(content=b"status,count\nactive,5\ninactive,3\n")
        self.assertEqual(body["filename"], "data.csv")
        self.assertEqual(body["columns"], ["status", "count"])
        self.assertEqual(
            body["dtypes"], {"status": "text", "count": "number"}
        )
        self.assertEqual(body["row_count"], 2)
        self.assertEqual(body["column_count"], 2)
        self.assertEqual(body["warnings"], [])
        self.assertEqual(
            body["preview"]["rows"],
            [["active", "5"], ["inactive", "3"]],
        )

        state = self.client.get(self.state_url).json()
        self.assertTrue(state["ok"])
        self.assertTrue(state["loaded"])
        self.assertEqual(state["filename"], "data.csv")

    def test_date_dtype_detection(self):
        body = self.upload_ok(
            content=b"day,sales\n2026-01-01,10\n2026-01-02,20\n"
        )
        self.assertEqual(body["dtypes"], {"day": "date", "sales": "number"})

    def test_blank_lines_skipped_and_short_rows_padded(self):
        body = self.upload_ok(content=b"a,b,c\n1,2\n\n3,4,5\n")
        self.assertEqual(body["row_count"], 2)
        self.assertEqual(
            body["preview"]["rows"],
            [["1", "2", ""], ["3", "4", "5"]],
        )

    def test_headers_only_file_is_valid_with_zero_rows(self):
        body = self.upload_ok(content=b"a,b\n")
        self.assertEqual(body["row_count"], 0)
        self.assertEqual(body["columns"], ["a", "b"])

    def test_duplicate_headers_renamed_with_warning(self):
        body = self.upload_ok(content=b"name,name,age\nx,y,30\n")
        self.assertEqual(body["columns"], ["name", "name_2", "age"])
        self.assertTrue(
            any("Duplicate header" in warning for warning in body["warnings"])
        )

    def test_missing_header_named_by_position(self):
        body = self.upload_ok(content=b"a,,b\n1,2,3\n")
        self.assertEqual(body["columns"], ["a", "column_2", "b"])
        self.assertTrue(
            any(
                "Missing header at column 2" in warning
                for warning in body["warnings"]
            )
        )

    def test_rejected_uploads(self):
        cases = (
            (b"a,b\n1,2\n", "data.txt", "text/csv", "Only .csv"),
            (b"a,b\n1,2\n", "data.csv", "image/png", "could not be verified"),
            (b"", "data.csv", "text/csv", "empty"),
            (b"a,b\n\xff\xfe,1\n", "data.csv", "text/csv", "UTF-8"),
            (b"a,b\n\x00,1\n", "data.csv", "text/csv", "binary"),
            (
                b'a,b\n"unterminated,quote\n',
                "data.csv",
                "text/csv",
                "well-formed",
            ),
            (b"\n1,2\n", "data.csv", "text/csv", "no header row"),
        )
        for content, name, content_type, needle in cases:
            response = self.upload(
                content=content, name=name, content_type=content_type
            )
            self.assertEqual(
                response.status_code, 400, (name, content_type)
            )
            self.assertIn(needle, response.json()["error"])

    def test_oversized_upload_rejected(self):
        response = self.upload(content=b"x" * (5 * 1024 * 1024 + 1))
        self.assertEqual(response.status_code, 400)
        self.assertIn("too large", response.json()["error"])

    def test_too_many_rows_rejected(self):
        content = b"a,b\n" + b"1,2\n" * 5001
        response = self.upload(content=content)
        self.assertEqual(response.status_code, 400)
        self.assertIn("Too many rows", response.json()["error"])

    def test_too_many_columns_rejected(self):
        header = ",".join(f"c{i}" for i in range(51)) + "\n"
        response = self.upload(content=header.encode())
        self.assertEqual(response.status_code, 400)
        self.assertIn("Too many columns", response.json()["error"])

    def test_upload_without_file_returns_400(self):
        response = self.client.post(self.upload_url, {})
        self.assertEqual(response.status_code, 400)
        self.assertIn("Choose a CSV file", response.json()["error"])

    def test_state_before_upload_reports_not_loaded(self):
        body = self.client.get(self.state_url).json()
        self.assertEqual(body, {"ok": True, "loaded": False})

    def test_chart_without_dataset_returns_400(self):
        response = self.client.post(
            self.chart_url,
            {"category_column": "a", "aggregation": "count"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Upload a CSV file first", response.json()["error"])

    def test_chart_count_aggregation(self):
        self.upload_ok(content=b"status,count\nactive,5\ninactive,3\nactive,1\n")
        response = self.client.post(
            self.chart_url,
            {"chart_type": "bar", "category_column": "status", "aggregation": "count"},
        )
        body = response.json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["chart_type"], "bar")
        self.assertEqual(body["labels"], ["active", "inactive"])
        self.assertEqual(body["values"], [2, 1])
        self.assertEqual(body["points"], 2)
        self.assertEqual(body["analyzed_rows"], 3)
        self.assertFalse(body["truncated"])
        self.assertFalse(body["empty"])

    def test_chart_sum_avg_min_max(self):
        self.upload_ok(
            content=b"region,sales\nnorth,10\nsouth,20\nnorth,5\n"
        )
        expected = {
            "sum": ["south", "north"],
            "avg": ["south", "north"],
            "max": ["south", "north"],
            "min": ["south", "north"],
        }
        values = {
            "sum": [20, 15],
            "avg": [20, 7.5],
            "max": [20, 10],
            "min": [20, 5],
        }
        for aggregation in ("sum", "avg", "max", "min"):
            body = self.client.post(
                self.chart_url,
                {
                    "category_column": "region",
                    "value_column": "sales",
                    "aggregation": aggregation,
                },
            ).json()
            self.assertTrue(body["ok"], aggregation)
            self.assertEqual(body["labels"], expected[aggregation], aggregation)
            self.assertEqual(body["values"], values[aggregation], aggregation)

    def test_chart_rejects_invalid_parameters(self):
        self.upload_ok(content=b"status,name\nactive,foo\n")
        cases = (
            (
                {"category_column": "status", "chart_type": "scatter"},
                "chart type",
            ),
            (
                {"category_column": "missing", "aggregation": "count"},
                "valid category",
            ),
            (
                {"category_column": "status", "aggregation": "median"},
                "aggregation",
            ),
            (
                {"category_column": "status", "aggregation": "sum"},
                "numeric value column",
            ),
            (
                {
                    "category_column": "status",
                    "value_column": "name",
                    "aggregation": "sum",
                },
                "not numeric",
            ),
            (
                {
                    "category_column": "status",
                    "aggregation": "count",
                    "filter_column": "missing",
                    "filter_value": "x",
                },
                "valid filter column",
            ),
        )
        for params, needle in cases:
            response = self.client.post(self.chart_url, params)
            self.assertEqual(response.status_code, 400, params)
            self.assertIn(needle, response.json()["error"])

    def test_chart_filter_column(self):
        self.upload_ok(
            content=b"status,amount\nactive,10\ninactive,20\nactive,30\n"
        )
        body = self.client.post(
            self.chart_url,
            {
                "category_column": "status",
                "value_column": "amount",
                "aggregation": "sum",
                "filter_column": "status",
                "filter_value": "ACTIVE",
            },
        ).json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["labels"], ["active"])
        self.assertEqual(body["values"], [40])
        self.assertEqual(body["analyzed_rows"], 2)
        self.assertEqual(body["filter_column"], "status")
        self.assertEqual(body["filter_value"], "ACTIVE")

    def test_chart_limit_truncates_points(self):
        rows = "".join(f"c{i:02d},1\n" for i in range(30))
        self.upload_ok(content=("category,v\n" + rows).encode())

        default_body = self.client.post(
            self.chart_url,
            {"category_column": "category", "value_column": "v", "aggregation": "sum"},
        ).json()
        self.assertEqual(default_body["points"], 20)
        self.assertTrue(default_body["truncated"])

        limited = self.client.post(
            self.chart_url,
            {
                "category_column": "category",
                "value_column": "v",
                "aggregation": "sum",
                "limit": "10",
            },
        ).json()
        self.assertEqual(limited["points"], 10)
        self.assertTrue(limited["truncated"])
        self.assertEqual(limited["labels"], [f"c{i:02d}" for i in range(10)])

    def test_chart_date_categories_sorted_ascending(self):
        self.upload_ok(
            content=b"day,v\n2026-01-03,1\n2026-01-01,2\n2026-01-02,3\n"
        )
        body = self.client.post(
            self.chart_url, {"category_column": "day", "aggregation": "count"}
        ).json()
        self.assertEqual(
            body["labels"], ["2026-01-01", "2026-01-02", "2026-01-03"]
        )

    def test_chart_pie_type_accepted(self):
        self.upload_ok(content=b"status,n\na,1\nb,2\n")
        body = self.client.post(
            self.chart_url,
            {"chart_type": "pie", "category_column": "status", "aggregation": "count"},
        ).json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["chart_type"], "pie")

    def test_clear_dataset(self):
        self.upload_ok(content=b"a,b\n1,2\n")
        body = self.client.post(self.clear_url).json()
        self.assertEqual(body, {"ok": True, "loaded": False})
        state = self.client.get(self.state_url).json()
        self.assertFalse(state["loaded"])
        response = self.client.post(
            self.chart_url, {"category_column": "a", "aggregation": "count"}
        )
        self.assertEqual(response.status_code, 400)

    def test_clear_without_dataset_is_noop(self):
        body = self.client.post(self.clear_url).json()
        self.assertEqual(body, {"ok": True, "loaded": False})

    def test_dataset_isolated_between_sessions(self):
        self.upload_ok(content=b"a,b\n1,2\n")

        other = Client()
        other.force_login(self.superadmin)
        state = other.get(self.state_url).json()
        self.assertFalse(state["loaded"])
        response = other.post(
            self.chart_url, {"category_column": "a", "aggregation": "count"}
        )
        self.assertEqual(response.status_code, 400)

        # The uploader's session still holds the dataset.
        self.assertTrue(self.client.get(self.state_url).json()["loaded"])

    def test_csv_flow_never_writes_business_tables(self):
        before = table_counts()
        self.upload_ok(content=b"status,amount\nactive,10\ninactive,20\n")
        self.client.post(
            self.chart_url,
            {
                "category_column": "status",
                "value_column": "amount",
                "aggregation": "sum",
            },
        )
        self.client.get(self.state_url)
        self.client.post(self.clear_url)
        self.assertEqual(table_counts(), before)


class AnalyticsFrontendAssetTests(TestCase):
    def read_static(self, relative_path: str) -> str:
        path = finders.find(relative_path)
        self.assertIsNotNone(path, relative_path)
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def test_static_assets_resolve(self):
        self.assertIsNotNone(finders.find("js/analytics_dashboard.js"))
        self.assertIsNotNone(finders.find("css/analytics.css"))

    def test_javascript_refresh_contract(self):
        source = self.read_static("js/analytics_dashboard.js")
        self.assertIn("REFRESH_MS = 30000", source)
        self.assertIn("REQUEST_TIMEOUT_MS = 20000", source)
        self.assertIn("AbortController", source)
        self.assertIn("inFlight", source)  # overlap guard
        self.assertIn("visibilitychange", source)
        self.assertIn("new Chart", source)
        self.assertIn("getCookie", source)
        self.assertIn("csrftoken", source)
        self.assertIn("filterParams", source)  # filters preserved on refresh
        self.assertIn("analyticsUpdated", source)  # last-updated timestamp
        self.assertIn("No data for the selected filters.", source)
        self.assertIn("data-url-data", source)
        self.assertIn("chart-error", source)

    def test_css_is_scoped_to_the_page(self):
        import re

        source = self.read_static("css/analytics.css")
        self.assertIn(".analytics-page", source)
        self.assertNotIn(":root", source)
        # No unscoped element selectors (body/html) at the start of a rule.
        self.assertIsNone(re.search(r"(?m)^\s*(?:body|html)\s*\{", source))
        # Top-level (non-indented) rule selectors must be page-scoped.
        # Indented rules live inside @media/@keyframes blocks; the dangerous
        # unscoped body/html case is covered by the regex above.
        for match in re.finditer(r"(?m)^([^@/\s}][^{}]*)\{", source):
            selector_group = match.group(1)
            if selector_group.strip().startswith("/*"):
                continue
            for selector in selector_group.split(","):
                selector = selector.strip()
                if not selector:
                    continue
                self.assertTrue(
                    selector.startswith(".analytics-page"),
                    f"unscoped selector: {selector!r}",
                )

    def test_chartjs_loaded_from_cdn_before_dashboard_script(self):
        from django.template.loader import get_template

        template = get_template("reports/analytics_dashboard.html")
        rendered = template.template.source
        cdn_pos = rendered.find("chart.js@4.4.7")
        script_pos = rendered.find("js/analytics_dashboard.js")
        self.assertNotEqual(cdn_pos, -1)
        self.assertNotEqual(script_pos, -1)
        self.assertLess(cdn_pos, script_pos)
