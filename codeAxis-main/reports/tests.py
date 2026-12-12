"""Phase 12: reporting portal, aggregation, filters, CSV exports, saved filters."""
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from campaigns.models import InternshipBatch, InternshipCampaign
from campaigns.tests import make_batch, make_campaign, make_program, make_user
from certificates.models import Certificate
from certificates.services import issue_certificate
from certificates.tests import (
    make_certificate_template,
    make_certifiable_enrollment,
)
from enrollments.models import Enrollment
from enrollments.tests import make_student as make_profile
from notifications.models import EmailDeliveryLog
from payments.models import Payment
from payments.services import (
    get_or_create_payment,
    reject_payment,
    submit_payment_proof,
    verify_payment,
)
from payments.tests import make_free_enrollment, make_paid_enrollment, make_proof_upload
from pricing.tests import make_offer, set_price
from projects.models import ProjectAllocation, ProjectSubmission
from projects.tests import (
    approve_template,
    make_category,
    make_enrollment as make_alloc_enrollment,
    make_pdf_upload,
    make_student as make_alloc_student,
    make_template,
)
from reports.models import ExportHistory, SavedFilter
from reports.services import REPORTS, csv_safe_cell
from students.models import StudentProfile

UserModel = get_user_model()

MEDIA_ROOT = tempfile.mkdtemp(prefix="codeaxis-p12-media-")


def make_reporting_user(username="reporter"):
    return make_user(username, UserModel.Role.REPORTING_AUDIT_VIEWER)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class BaseReportTests(TestCase):
    """Shared fixtures: campaign/program/batch plus paid and free enrollments."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.campaign = make_campaign(is_published=True)
        self.program = make_program()
        self.branch = self.program.branch
        self.batch = make_batch(self.campaign, self.program)
        self.admin = make_user("p12admin", UserModel.Role.ADMINISTRATOR)
        self.superadmin = make_user("p12super", UserModel.Role.SUPER_ADMINISTRATOR)
        self.reporter = make_reporting_user("p12reporter")
        self.student = make_profile("p12student", "Pat Registrant")
        self.payer = make_profile("p12payer", "Pay Payer")
        self.freebie = make_profile("p12freebie", "Free Student")
        self.paid_enrollment = make_paid_enrollment(
            self.payer, self.batch, actor=self.admin
        )
        self.free_enrollment = make_free_enrollment(
            self.freebie, self.batch, actor=self.admin
        )

    def verify_payment(self, enrollment, method="UPI", token=None):
        payment = get_or_create_payment(enrollment)
        submit_payment_proof(
            payment,
            transaction_id=token or f"TXN-{enrollment.pk}-{payment.pk}",
            payment_method=method,
            payment_proof=make_proof_upload(name=f"proof-{payment.pk}.pdf"),
            actor=enrollment.student.user,
        )
        return verify_payment(payment, actor=self.admin)

    def summary_dict(self, response):
        return dict(response.context["summary"])

    def open_report(self, key, user=None, **params):
        self.client.force_login(user or self.reporter)
        return self.client.get(reverse("reports:report_detail", args=[key]), params)

    def export_report(self, key, user=None, **params):
        self.client.force_login(user or self.reporter)
        return self.client.get(reverse("reports:report_export", args=[key]), params)


# --- Access control ----------------------------------------------------------

class ReportAccessTests(TestCase):
    def setUp(self):
        self.reporter = make_reporting_user("accessreporter")
        self.superadmin = make_user("accesssuper", UserModel.Role.SUPER_ADMINISTRATOR)
        self.admin = make_user("accessadmin", UserModel.Role.ADMINISTRATOR)
        self.manager = make_user(
            "accessmanager", UserModel.Role.INTERNSHIP_OFFER_MANAGER
        )
        self.content = make_user(
            "accesscontent", UserModel.Role.ACADEMIC_CONTENT_MANAGER
        )
        self.student = make_profile("accessstudent", "Access Student")

    def test_anonymous_redirected_to_login(self):
        url = reverse("reports:menu")
        response = self.client.get(url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={url}")

    def test_reporting_and_super_admin_can_open_portal(self):
        for user in (self.reporter, self.superadmin):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("reports:menu")).status_code, 200)
            self.assertEqual(
                self.client.get(
                    reverse("reports:report_detail", args=["student-registrations"])
                ).status_code,
                200,
            )
            self.assertEqual(
                self.client.get(reverse("reports:export_history")).status_code, 200
            )
            self.assertEqual(
                self.client.get(reverse("reports:saved_filters")).status_code, 200
            )

    def test_other_roles_receive_403(self):
        detail = reverse("reports:report_detail", args=["revenue"])
        for user in (
            self.admin,
            self.manager,
            self.content,
            self.student.user,
        ):
            self.client.force_login(user)
            for url in (reverse("reports:menu"), detail, reverse("reports:export_history")):
                self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_unknown_report_is_404(self):
        self.client.force_login(self.reporter)
        self.assertEqual(
            self.client.get(reverse("reports:report_detail", args=["nope"])).status_code,
            404,
        )

    def test_menu_lists_every_registered_report(self):
        self.client.force_login(self.reporter)
        response = self.client.get(reverse("reports:menu"))
        self.assertEqual(response.status_code, 200)
        for key in REPORTS:
            self.assertContains(response, reverse("reports:report_detail", args=[key]))


# --- Aggregation, filters, empty datasets ------------------------------------

class ReportAggregationTests(BaseReportTests):
    def test_registration_rows_and_summary(self):
        response = self.open_report("student-registrations")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["row_count"], 3)
        summary = self.summary_dict(response)
        self.assertEqual(summary["Total registrations"], 3)
        self.assertEqual(summary["Active"], 3)
        self.assertEqual(summary["Pending"], 0)

    def test_registration_status_filter_narrows_table_only(self):
        response = self.open_report("student-registrations", status="PENDING")
        self.assertEqual(response.context["row_count"], 0)
        # Summary cards keep describing the unfiltered scope.
        self.assertEqual(
            self.summary_dict(response)["Total registrations"], 3
        )
        response = self.open_report("student-registrations", status="ACTIVE")
        self.assertEqual(response.context["row_count"], 3)

    def test_date_filter_excludes_outside_range(self):
        old = timezone.now() - timedelta(days=400)
        StudentProfile.objects.filter(pk=self.student.pk).update(created_at=old)
        response = self.open_report(
            "student-registrations",
            date_from=(timezone.now() - timedelta(days=30)).date().isoformat(),
        )
        self.assertEqual(response.context["row_count"], 2)
        response = self.open_report(
            "student-registrations",
            date_from=(timezone.now() - timedelta(days=500)).date().isoformat(),
            date_to=(timezone.now() - timedelta(days=300)).date().isoformat(),
        )
        self.assertEqual(response.context["row_count"], 1)

    def test_invalid_filter_params_are_ignored(self):
        response = self.open_report(
            "student-registrations",
            program="abc",
            status="NOPE",
            date_from="not-a-date",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["row_count"], 3)

    def test_registrations_by_branch_and_date(self):
        self.student.branch = self.branch
        self.student.save(update_fields=["branch"])
        response = self.open_report("registrations-by-branch")
        rows = {row[0]: row[1] for row in response.context["rows"]}
        self.assertEqual(rows[self.branch.name], 1)
        self.assertEqual(rows["Unassigned"], 2)
        response = self.open_report("registrations-by-date")
        self.assertEqual(
            sum(row[1] for row in response.context["rows"]), 3
        )

    def test_programs_report_counts_batches_and_seats(self):
        response = self.open_report("programs")
        rows = response.context["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "CSE")
        self.assertEqual(rows[0][5], 1)  # batches
        self.assertEqual(rows[0][6], 2)  # seat-holding enrollments

    def test_campaign_enrollment_seat_math(self):
        response = self.open_report("campaign-enrollment")
        rows = response.context["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][4], self.batch.maximum_students)
        self.assertEqual(rows[0][5], 2)  # enrolled
        self.assertEqual(rows[0][6], self.batch.maximum_students - 2)  # available
        summary = self.summary_dict(response)
        self.assertEqual(summary["Enrolled seats"], 2)

    def test_offer_usage_report(self):
        offer = make_offer(batch=self.batch, usage_count=7)
        response = self.open_report("offer-usage")
        rows = response.context["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], offer.name)
        self.assertEqual(rows[0][5], 7)
        self.assertEqual(self.summary_dict(response)["Total redemptions"], 7)

    def test_enrollment_rows_and_status_filter(self):
        response = self.open_report("enrollments")
        self.assertEqual(response.context["row_count"], 2)
        summary = self.summary_dict(response)
        self.assertEqual(summary["Total enrollments"], 2)
        self.assertEqual(summary["Active"], 2)
        self.assertEqual(summary["Final price total"], Decimal("800.00"))
        response = self.open_report("enrollments", status="WITHDRAWN")
        self.assertEqual(response.context["row_count"], 0)

    def test_project_templates_grouped_by_program(self):
        category = make_category()
        approve_template(make_template(self.program, self.branch, category))
        make_template(self.program, self.branch, category)  # stays draft
        other = make_program("ECE")
        response = self.open_report("project-templates")
        rows = {row[0]: row for row in response.context["rows"]}
        self.assertEqual(rows["CSE"][2], 2)
        self.assertEqual(rows["CSE"][3], 1)  # approved/active
        self.assertEqual(rows["CSE"][4], 1)  # drafts
        self.assertEqual(rows["ECE"][2], 0)  # program with no templates
        self.assertEqual(self.summary_dict(response)["Total templates"], 2)

    def test_project_delivery_summary(self):
        student = make_alloc_student("p12alloc", "Al Lector", "BCA", self.branch)
        enrollment = make_alloc_enrollment(student, self.batch)
        template = approve_template(
            make_template(self.program, self.branch, make_category())
        )
        allocation = ProjectAllocation.objects.create(
            enrollment=enrollment,
            project_template=template,
            selected_difficulty="MEDIUM",
            start_date=timezone.now() - timedelta(days=3),
            due_date=timezone.now() - timedelta(days=1),
            status=ProjectAllocation.Status.APPROVED,
        )
        ProjectSubmission.objects.create(
            allocation=allocation,
            submission_file=make_pdf_upload(),
            version_number=1,
            is_late=True,
        )
        response = self.open_report("project-delivery")
        summary = self.summary_dict(response)
        self.assertEqual(summary["Allocations"], 1)
        self.assertEqual(summary["Approvals"], 1)
        self.assertEqual(summary["Late submissions"], 1)
        self.assertEqual(response.context["rows"][0][7], 1)  # late column

    def test_examination_report_via_certifiable_enrollment(self):
        exam_student = make_alloc_student("p12exam", "Ex Ample", "BCA", self.branch)
        make_certifiable_enrollment(
            exam_student, self.batch, admin=self.admin, paid=False
        )
        response = self.open_report("examinations")
        summary = self.summary_dict(response)
        self.assertEqual(summary["Assignments"], 1)
        self.assertEqual(summary["Passed"], 1)
        self.assertEqual(summary["Pass rate"], "100.0%")
        self.assertEqual(response.context["rows"][0][6], "Passed")

    def test_question_coverage_rows(self):
        from examinations.tests import make_question_category, seed_questions

        category = make_question_category("P12 Aptitude")
        seed_questions(self.program, self.branch, category, count=20)
        response = self.open_report("question-coverage")
        rows = [row for row in response.context["rows"] if row[0] == self.program.name]
        medium = [row for row in rows if row[1] == "Medium"]
        self.assertTrue(medium)
        self.assertEqual(medium[0][3], 20)  # BCA column
        self.assertEqual(medium[0][6], 20)  # total questions

    def test_revenue_counts_verified_payments_only(self):
        response = self.open_report("revenue")
        self.assertEqual(response.context["row_count"], 0)
        self.assertEqual(self.summary_dict(response)["Verified revenue"], Decimal("0"))
        self.verify_payment(self.paid_enrollment)
        response = self.open_report("revenue")
        self.assertEqual(response.context["row_count"], 1)
        summary = self.summary_dict(response)
        self.assertEqual(summary["Verified revenue"], Decimal("800.00"))
        self.assertEqual(summary["Verified payments"], 1)
        # Free (NOT_REQUIRED) enrollment never becomes revenue.
        self.assertEqual(response.context["rows"][0][0], self.paid_enrollment.enrollment_number)

    def test_revenue_rejects_rejected_payment(self):
        payment = get_or_create_payment(self.paid_enrollment)
        submit_payment_proof(
            payment,
            transaction_id="TXN-REJECT-1",
            payment_method="UPI",
            payment_proof=make_proof_upload(),
            actor=self.payer.user,
        )
        reject_payment(payment, reason="Amount mismatch", actor=self.admin)
        response = self.open_report("revenue")
        self.assertEqual(response.context["row_count"], 0)
        payments = self.open_report("payments")
        summary = self.summary_dict(payments)
        self.assertEqual(summary["Rejected"], 1)

    def test_revenue_by_program_grouping(self):
        other = make_program("ECE")
        other_batch = make_batch(
            self.campaign, other, batch_code="B-SUMMER26-ECE", name="ECE Batch"
        )
        other_student = make_profile("p12other", "Other Payer")
        other_enrollment = make_paid_enrollment(
            other_student, other_batch, actor=self.admin
        )
        self.verify_payment(self.paid_enrollment, token="TXN-GROUP-1")
        self.verify_payment(other_enrollment, token="TXN-GROUP-2")
        response = self.open_report("revenue-by-program")
        rows = {row[0]: row for row in response.context["rows"]}
        self.assertEqual(rows["CSE Engineering"][2], Decimal("800.00"))
        self.assertEqual(rows["ECE Engineering"][2], Decimal("800.00"))
        self.assertEqual(self.summary_dict(response)["Verified payments"], 2)

    def test_revenue_by_campaign_and_batch(self):
        self.verify_payment(self.paid_enrollment, token="TXN-GROUP-3")
        campaign_rows = self.open_report("revenue-by-campaign").context["rows"]
        self.assertEqual(campaign_rows[0][0], self.campaign.name)
        batch_rows = self.open_report("revenue-by-batch").context["rows"]
        self.assertIn(self.batch.batch_code, batch_rows[0][0])

    def test_payments_report_and_methods(self):
        get_or_create_payment(self.paid_enrollment)  # stays PENDING
        response = self.open_report("payments")
        summary = self.summary_dict(response)
        self.assertEqual(summary["Total payments"], 1)
        self.assertEqual(summary["Pending"], 1)
        self.assertEqual(summary["Verified"], 0)
        self.verify_payment(self.paid_enrollment, token="TXN-METHOD-1", method="UPI")
        response = self.open_report("payments")
        summary = self.summary_dict(response)
        self.assertEqual(summary["Pending"], 0)
        self.assertEqual(summary["Verified"], 1)
        self.assertEqual(summary["Collected amount"], Decimal("800.00"))
        methods = self.open_report("payment-methods")
        rows = {row[0]: row for row in methods.context["rows"]}
        self.assertEqual(rows["UPI"][1], 1)
        self.assertEqual(rows["UPI"][3], Decimal("800.00"))

    def test_discounts_report(self):
        offer = make_offer(batch=self.batch, usage_count=1)
        self.paid_enrollment.offer = offer
        self.paid_enrollment.discount_snapshot = Decimal("100.00")
        self.paid_enrollment.save(update_fields=["offer", "discount_snapshot"])
        response = self.open_report("discounts")
        rows = response.context["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][7], Decimal("100.00"))
        summary = self.summary_dict(response)
        self.assertEqual(summary["Enrollments with discount"], 1)
        self.assertEqual(summary["Total discount granted"], Decimal("100.00"))

    def test_certificates_report_and_eligible_count(self):
        exam_student = make_alloc_student("p12cert", "Cert I Ficate", "BCA", self.branch)
        enrollment = make_certifiable_enrollment(
            exam_student, self.batch, admin=self.admin, paid=False
        )
        # Eligible, not yet issued.
        response = self.open_report("certificates")
        self.assertEqual(response.context["row_count"], 0)
        self.assertEqual(
            self.summary_dict(response)["Eligible but not issued"], 1
        )
        template = make_certificate_template()
        certificate = issue_certificate(
            enrollment, template=template, actor=self.admin
        )
        response = self.open_report("certificates")
        self.assertEqual(response.context["row_count"], 1)
        summary = self.summary_dict(response)
        self.assertEqual(summary["Issued certificates"], 1)
        self.assertEqual(summary["Valid"], 1)
        self.assertEqual(summary["Eligible but not issued"], 0)
        self.assertEqual(response.context["rows"][0][0], certificate.certificate_number)

    def test_certificate_status_filter(self):
        response = self.open_report("certificates", status="REVOKED")
        self.assertEqual(response.context["row_count"], 0)

    def test_email_delivery_report(self):
        baseline = EmailDeliveryLog.objects.count()
        EmailDeliveryLog.objects.create(
            event="ENROLLMENT_CONFIRMED",
            recipient="a@example.com",
            subject="Welcome",
            status=EmailDeliveryLog.Status.SENT,
            attempts=1,
            sent_at=timezone.now(),
        )
        EmailDeliveryLog.objects.create(
            event="PAYMENT_RECEIVED",
            recipient="b@example.com",
            subject="Payment",
            status=EmailDeliveryLog.Status.FAILED,
            attempts=3,
            last_error="SMTP down",
        )
        response = self.open_report("email-deliveries")
        summary = self.summary_dict(response)
        self.assertEqual(summary["Total emails"], baseline + 2)
        self.assertEqual(summary["Failed"], 1)
        self.assertEqual(summary["Sent"], EmailDeliveryLog.objects.filter(
            status=EmailDeliveryLog.Status.SENT
        ).count())
        response = self.open_report("email-deliveries", status="FAILED")
        self.assertEqual(response.context["row_count"], 1)

    def test_campaign_and_batch_filters(self):
        other_campaign = make_campaign(
            name="Winter 2026",
            slug="winter-2026",
            campaign_code="WIN-2026",
            is_published=True,
        )
        make_batch(other_campaign, self.program, name="Winter Batch")
        response = self.open_report("campaign-enrollment")
        self.assertEqual(response.context["row_count"], 2)
        response = self.open_report(
            "campaign-enrollment", campaign=other_campaign.pk
        )
        self.assertEqual(response.context["row_count"], 1)
        response = self.open_report("campaign-enrollment", batch=self.batch.pk)
        self.assertEqual(response.context["row_count"], 1)
        self.assertEqual(
            response.context["rows"][0][0], self.campaign.name
        )

    def test_program_filter_on_enrollments(self):
        response = self.open_report("enrollments", program=self.program.pk)
        self.assertEqual(response.context["row_count"], 2)
        response = self.open_report("enrollments", program=9999)
        self.assertEqual(response.context["row_count"], 0)


class ReportEmptyDatasetTests(TestCase):
    """Every registered report must render and export on an empty database."""

    @classmethod
    def setUpTestData(cls):
        cls.reporter = make_reporting_user("emptyreporter")

    def setUp(self):
        self.client.force_login(self.reporter)

    def test_all_reports_render_with_zero_rows(self):
        for key in REPORTS:
            response = self.client.get(reverse("reports:report_detail", args=[key]))
            self.assertEqual(response.status_code, 200, key)
            self.assertEqual(response.context["row_count"], 0, key)

    def test_all_report_exports_return_headers_only(self):
        for key in REPORTS:
            response = self.client.get(reverse("reports:report_export", args=[key]))
            self.assertEqual(response.status_code, 200, key)
            self.assertEqual(response["Content-Type"], "text/csv")
            lines = response.content.decode().strip().splitlines()
            self.assertEqual(len(lines), 1, key)
            self.assertIn(REPORTS[key].headers[0], lines[0])


# --- CSV export, saved filters, audit trail ----------------------------------

class CsvExportTests(BaseReportTests):
    def test_export_sets_attachment_headers(self):
        response = self.export_report("student-registrations")
        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn("student-registrations-", response["Content-Disposition"])
        first_line = response.content.decode().splitlines()[0]
        self.assertEqual(first_line.split(",")[0], "Student")

    def test_export_creates_history_and_audit_entry(self):
        self.verify_payment(self.paid_enrollment, token="TXN-EXPORT-1")
        before = ExportHistory.objects.count()
        response = self.export_report("revenue", date_from="2020-01-01")
        self.assertEqual(ExportHistory.objects.count(), before + 1)
        export = ExportHistory.objects.get(report_key="revenue")
        self.assertEqual(export.user, self.reporter)
        self.assertEqual(export.row_count, 1)
        self.assertEqual(export.params, {"date_from": "2020-01-01"})
        self.assertTrue(
            AuditLog.objects.filter(
                action="REPORT_EXPORTED", description__icontains="Verified revenue"
            ).exists()
        )
        self.client.force_login(self.reporter)
        page = self.client.get(reverse("reports:export_history"))
        self.assertContains(page, "Verified revenue")

    def test_super_admin_sees_all_exports_reporter_sees_own(self):
        self.export_report("programs")
        self.client.force_login(self.superadmin)
        page = self.client.get(reverse("reports:export_history"))
        self.assertContains(page, "p12reporter")

    def test_formula_injection_is_sanitized(self):
        make_profile("p12evil", "=SUM(A1:A9)")
        response = self.export_report("student-registrations")
        content = response.content.decode()
        self.assertIn("'=SUM(A1:A9)", content)
        self.assertNotIn(",=SUM(A1:A9)", content)

    def test_payments_export_excludes_proof_files(self):
        payment = self.verify_payment(self.paid_enrollment, token="TXN-PROOF-1")
        proof_name = payment.payment_proof.name
        self.assertTrue(proof_name)
        content = self.export_report("payments").content.decode()
        self.assertNotIn("payment_proof", content)
        self.assertNotIn(proof_name, content)
        self.assertNotIn("secret-proof.pdf", content)

    def test_registration_export_excludes_passwords(self):
        content = self.export_report("student-registrations").content.decode()
        self.assertNotIn("password", content.lower())
        self.assertNotIn(self.student.user.password, content)

    def test_csv_safe_cell_helpers(self):
        self.assertEqual(csv_safe_cell("=1+1"), "'=1+1")
        self.assertEqual(csv_safe_cell("@cmd"), "'@cmd")
        self.assertEqual(csv_safe_cell("-500.00"), "-500.00")
        self.assertEqual(csv_safe_cell(800), 800)
        self.assertEqual(csv_safe_cell("Plain"), "Plain")


class SavedFilterTests(BaseReportTests):
    def test_save_apply_and_delete_filter(self):
        recent = (timezone.now() - timedelta(days=1)).date().isoformat()
        self.client.force_login(self.reporter)
        response = self.client.post(
            reverse("reports:save_filter", args=["student-registrations"]),
            {"name": "Active students", "params": f"status=ACTIVE&date_from={recent}"},
        )
        self.assertRedirects(response, reverse("reports:saved_filters"))
        saved = SavedFilter.objects.get(user=self.reporter)
        self.assertEqual(
            saved.params, {"status": "ACTIVE", "date_from": recent}
        )
        page = self.client.get(reverse("reports:saved_filters"))
        self.assertContains(page, "Active students")
        self.assertContains(page, "status=ACTIVE")
        filtered = self.client.get(
            reverse("reports:report_detail", args=["student-registrations"]),
            {"status": "ACTIVE", "date_from": recent},
        )
        self.assertEqual(filtered.context["row_count"], 3)
        response = self.client.post(
            reverse("reports:saved_filter_delete", args=[saved.pk])
        )
        self.assertRedirects(response, reverse("reports:saved_filters"))
        self.assertFalse(SavedFilter.objects.exists())

    def test_save_filter_requires_name(self):
        self.client.force_login(self.reporter)
        response = self.client.post(
            reverse("reports:save_filter", args=["programs"]), {"params": ""}
        )
        self.assertRedirects(
            response, reverse("reports:report_detail", args=["programs"])
        )
        self.assertFalse(SavedFilter.objects.exists())

    def test_saved_filters_are_private_per_user(self):
        self.client.force_login(self.reporter)
        self.client.post(
            reverse("reports:save_filter", args=["programs"]),
            {"name": "Mine", "params": ""},
        )
        saved = SavedFilter.objects.get()
        other = make_reporting_user("otherreporter")
        self.client.force_login(other)
        response = self.client.post(
            reverse("reports:saved_filter_delete", args=[saved.pk])
        )
        self.assertEqual(response.status_code, 404)
        self.assertTrue(SavedFilter.objects.filter(pk=saved.pk).exists())

    def test_delete_requires_post(self):
        self.client.force_login(self.reporter)
        self.client.post(
            reverse("reports:save_filter", args=["programs"]),
            {"name": "Mine", "params": ""},
        )
        saved = SavedFilter.objects.get()
        response = self.client.get(
            reverse("reports:saved_filter_delete", args=[saved.pk])
        )
        self.assertEqual(response.status_code, 405)

    def test_report_detail_and_print_log_generation(self):
        self.client.force_login(self.reporter)
        self.client.get(reverse("reports:report_detail", args=["programs"]))
        self.client.get(reverse("reports:report_print", args=["programs"]))
        generated = AuditLog.objects.filter(action="REPORT_GENERATED")
        self.assertEqual(generated.count(), 2)
        printed = generated.filter(description__icontains="print")
        self.assertEqual(printed.count(), 1)


class ReadOnlyRestrictionTests(BaseReportTests):
    """The reporting role stays read-only across operational portals."""

    OPERATIONAL = (
        "students:admin_list",
        "enrollments:admin_list",
        "projects:allocation_list",
        "examinations:assignment_list",
        "payments:payment_list",
        "certificates:certificate_list",
        "campaigns:manager_list",
        "programs:program_list",
        "notifications:delivery_list",
        "accounts:team_list",
    )

    def test_reporting_role_cannot_open_operational_portals(self):
        self.client.force_login(self.reporter)
        for name in self.OPERATIONAL:
            self.assertEqual(
                self.client.get(reverse(name)).status_code, 403, name
            )

    def test_report_views_are_get_only(self):
        self.client.force_login(self.reporter)
        for url in (
            reverse("reports:menu"),
            reverse("reports:report_detail", args=["programs"]),
            reverse("reports:report_export", args=["programs"]),
            reverse("reports:export_history"),
            reverse("reports:saved_filters"),
        ):
            self.assertEqual(self.client.post(url).status_code, 405, url)

    def test_student_role_blocked_from_reports(self):
        self.client.force_login(self.student.user)
        self.assertEqual(self.client.get(reverse("reports:menu")).status_code, 403)


class ReportMenuSearchTests(BaseReportTests):
    def test_menu_search_filters_reports(self):
        self.client.force_login(self.reporter)
        response = self.client.get(reverse("reports:menu"), {"q": "revenue"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, reverse("reports:report_detail", args=["revenue"])
        )
        self.assertEqual(response.context["q"], "revenue")

    def test_menu_search_with_no_matches_shows_empty_state(self):
        self.client.force_login(self.reporter)
        response = self.client.get(
            reverse("reports:menu"), {"q": "zzz-no-such-report"}
        )
        self.assertContains(response, "No reports match")
        for key in REPORTS:
            self.assertNotContains(
                response, reverse("reports:report_detail", args=[key])
            )
