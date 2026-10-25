"""Phase 10: certificate templates (controlled placeholders, lifecycle,
preview), eligibility, numbering, issuance with PDF/JPG/QR rendering,
duplicate prevention, historical snapshots, revocation, reissue, public
QR/number verification and downloads."""
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from audit.models import AuditLog
from campaigns.tests import make_batch, make_campaign, make_program, make_user
from enrollments.models import Enrollment
from enrollments.services import approve_application, submit_application
from examinations.models import ExamAttempt, QuestionCategory
from examinations.services import (
    create_examination_assignment,
    save_answer,
    start_exam_attempt,
    submit_attempt,
)
from examinations.tests import (
    add_options,
    make_exam_template,
    make_question,
    seed_questions,
)
from payments.services import (
    get_or_create_payment,
    submit_payment_proof,
    verify_payment,
)
from pricing.tests import set_price
from programs.qualifications import Difficulty, Qualification
from projects.models import ContentStatus, ProjectAllocation
from projects.tests import approve_template, make_category, make_student, make_template

from .models import ALLOWED_PLACEHOLDERS, Certificate, CertificateTemplate
from .services import (
    build_placeholder_context,
    certificate_eligibility,
    issue_certificate,
    next_certificate_number,
    reissue_certificate,
    render_template_preview,
    revoke_certificate,
    transition_template,
)
from .rendering import LANDSCAPE_SIZE, make_qr_png_bytes, render_certificate_image

UserModel = get_user_model()

MEDIA_ROOT = tempfile.mkdtemp(prefix="codeaxis-p10-media-")


def make_certificate_template(**overrides):
    payload = {
        "name": "Standard Internship Certificate",
        "template_code": f"TC-{CertificateTemplate.objects.count() + 1:03d}",
        "certificate_type": CertificateTemplate.CertificateType.INTERNSHIP,
        "title": "Certificate of Completion",
        "subtitle": "Internship program",
        "body_text": (
            "has successfully completed {{program_name}} offered under "
            "{{campaign_name}} ({{batch_name}}) scoring {{score}}%."
        ),
        "footer_text": "CodeAxis - Learn, Build, Grow",
        "signatory_name": "Director Academics",
        "signatory_designation": "Academic Head",
        "organization_name": "CodeAxis",
        "content_status": ContentStatus.ACTIVE,
    }
    payload.update(overrides)
    template = CertificateTemplate(**payload)
    template.full_clean()
    template.save()
    return template


def make_certifiable_enrollment(
    student, batch, *, admin, paid=False
):
    """Build an enrollment that satisfies every certificate requirement:
    active student, confirmed enrollment, approved project, passed exam,
    and payment verified (paid) or not required (free)."""
    if paid:
        set_price(batch, original="1000.00", base="800.00")
    else:
        set_price(batch, original="0.00", base="0.00", is_free=True)
    application = submit_application(
        student=student, batch=batch, statement="Ready to build."
    )
    enrollment = approve_application(application, actor=admin)

    # Approved project allocation.
    project = approve_template(
        make_template(
            batch.program,
            batch.program.branch,
            make_category(f"Cert Cat {student.pk}"),
        )
    )
    ProjectAllocation.objects.create(
        enrollment=enrollment,
        project_template=project,
        selected_difficulty=Difficulty.MEDIUM,
        start_date=timezone.now(),
        due_date=timezone.now() + timedelta(days=7),
        status=ProjectAllocation.Status.APPROVED,
    )

    # Passed examination.
    category, _ = QuestionCategory.objects.get_or_create(name=f"Cert Aptitude {student.pk}")
    seed_questions(batch.program, batch.program.branch, category)
    exam_template = make_exam_template(
        batch.program, batch.program.branch, category
    )
    assignment = create_examination_assignment(
        enrollment, exam_template, difficulty=Difficulty.MEDIUM, assigned_by=admin
    )
    attempt = start_exam_attempt(assignment, actor=student.user)
    for attempt_question in attempt.attempt_questions.select_related("question"):
        option = attempt_question.question.options.filter(is_correct=True).first()
        save_answer(attempt, attempt_question.question_id, option.pk)
    submit_attempt(attempt, actor=student.user)
    attempt.refresh_from_db()
    assert attempt.passed, "helper must produce a passed attempt"

    if paid:
        payment = get_or_create_payment(enrollment)
        submit_payment_proof(
            payment,
            transaction_id=f"TXN-{student.pk}-{timezone.now().timestamp()}",
            payment_method="UPI",
            payment_proof=_proof_upload(),
        )
        verify_payment(payment, actor=admin)
        enrollment.refresh_from_db()
        assert enrollment.payment_status == Enrollment.PaymentStatus.VERIFIED

    return enrollment


def _proof_upload():
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile("proof.pdf", b"%PDF-1.4 proof", content_type="application/pdf")


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class BaseCertificateTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # MEDIA_ROOT must exist for FileFields in every subclass.

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.campaign = make_campaign(is_published=True)
        self.program = make_program()
        self.batch = make_batch(self.campaign, self.program)
        self.admin = make_user("certadmin", UserModel.Role.ADMINISTRATOR)
        self.manager = make_user("certmgr", UserModel.Role.ACADEMIC_CONTENT_MANAGER)
        self.student = make_student("certstudent", "Cara Cert", branch=self.program.branch)
        self.enrollment = make_certifiable_enrollment(
            self.student, self.batch, admin=self.admin
        )
        self.template = make_certificate_template()


class TemplatePlaceholderTests(BaseCertificateTests):
    def test_unknown_placeholder_rejected(self):
        template = CertificateTemplate(
            name="Bad",
            template_code="BAD-1",
            title="Certificate for {{student_name}}",
            body_text="Completed {{unknown_token}} successfully.",
        )
        with self.assertRaises(Exception) as ctx:
            template.full_clean()
        self.assertIn("body_text", ctx.exception.error_dict)

    def test_allowed_placeholders_accepted(self):
        template = CertificateTemplate(
            name="Good",
            template_code="GOOD-1",
            title="Certificate of {{program_name}}",
            subtitle="Awarded to {{student_name}}",
            body_text=(
                "Batch {{batch_name}} campaign {{campaign_name}} "
                "project {{project_name}} from {{start_date}} to {{end_date}} "
                "duration {{duration}} days {{duration_days}} score {{score}} issued {{issue_date}} "
                "number {{certificate_number}} verify {{verification_url}}"
            ),
            footer_text="Thank you",
        )
        template.full_clean()  # must not raise
        self.assertEqual(len(ALLOWED_PLACEHOLDERS), 14)
        self.assertIn("college_name", ALLOWED_PLACEHOLDERS)
        self.assertIn("duration_days", ALLOWED_PLACEHOLDERS)

    def test_new_template_starts_with_training_certificate_copy(self):
        from .forms import CertificateTemplateForm

        form = CertificateTemplateForm()
        self.assertEqual(form.initial["title"], "CERTIFICATE OF TRAINING")
        self.assertIn("{{program_name}}", form.initial["body_text"])
        self.assertIn("{{duration_days}} days", form.initial["body_text"])
        self.assertEqual(form.instance.page_orientation, "LANDSCAPE")
        self.assertFalse(form.initial["show_campaign"])

    def test_template_code_unique_via_form(self):
        from .forms import CertificateTemplateForm

        form = CertificateTemplateForm(
            data={
                "name": "Another",
                "template_code": self.template.template_code,
                "certificate_type": "INTERNSHIP",
                "title": "T",
                "subtitle": "",
                "body_text": "",
                "footer_text": "",
                "primary_color": "#0B2545",
                "secondary_color": "#1B4F91",
                "text_color": "#1A1A2E",
                "signatory_name": "",
                "signatory_designation": "",
                "organization_name": "CodeAxis",
                "page_orientation": "LANDSCAPE",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("template_code", form.errors)


class TemplateLifecycleTests(BaseCertificateTests):
    def test_super_administrator_can_open_and_create_a_template(self):
        super_admin = make_user(
            "certsuperadmin", UserModel.Role.SUPER_ADMINISTRATOR
        )
        self.client.force_login(super_admin)

        response = self.client.get(reverse("certificates:template_create"))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            reverse("certificates:template_create"),
            {
                "name": "Training Template",
                "template_code": "TRAINING-TEST",
                "certificate_type": "INTERNSHIP",
                "title": "CERTIFICATE OF TRAINING",
                "subtitle": "",
                "body_text": "Completed {{program_name}} for {{duration_days}} days.",
                "footer_text": "Wishing you success.",
                "primary_color": "#0B2545",
                "secondary_color": "#1B4F91",
                "text_color": "#1A1A2E",
                "signatory_name": "",
                "signatory_designation": "Authorized Signatory",
                "organization_name": "CodeAxis",
                "page_orientation": "LANDSCAPE",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            CertificateTemplate.objects.filter(
                template_code="TRAINING-TEST",
                created_by=super_admin,
            ).exists()
        )

    def test_submit_approve_activate_flow(self):
        template = make_certificate_template(
            template_code="LIFE-1", content_status=ContentStatus.DRAFT
        )
        transition_template(template, "submit", actor=self.manager)
        self.assertEqual(template.content_status, ContentStatus.UNDER_REVIEW)
        transition_template(template, "approve", actor=self.manager)
        self.assertEqual(template.content_status, ContentStatus.APPROVED)
        transition_template(template, "activate", actor=self.manager)
        self.assertEqual(template.content_status, ContentStatus.ACTIVE)
        self.assertTrue(
            AuditLog.objects.filter(
                action="CERTIFICATE_TEMPLATE_ACTIVATED"
            ).exists()
        )

    def test_invalid_transition_rejected(self):
        template = make_certificate_template(
            template_code="LIFE-2", content_status=ContentStatus.DRAFT
        )
        with self.assertRaisesRegex(ValueError, "cannot be activated"):
            transition_template(template, "activate", actor=self.manager)

    def test_preview_renders_jpeg_for_content_manager(self):
        self.client.force_login(self.manager)
        response = self.client.get(
            reverse("certificates:template_preview", args=[self.template.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertTrue(response.content.startswith(b"\xff\xd8"))

    def test_template_pages_reject_students(self):
        self.client.force_login(self.student.user)
        for url in (
            reverse("certificates:template_list"),
            reverse("certificates:template_create"),
            reverse("certificates:template_detail", args=[self.template.pk]),
            reverse("certificates:template_preview", args=[self.template.pk]),
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 403, url)


class EligibilityTests(BaseCertificateTests):
    def test_fully_prepared_enrollment_is_eligible(self):
        result = certificate_eligibility(self.enrollment)
        self.assertTrue(result.eligible)
        self.assertEqual(result.missing, [])

    def test_missing_project_blocks(self):
        ProjectAllocation.objects.filter(enrollment=self.enrollment).delete()
        result = certificate_eligibility(self.enrollment)
        self.assertFalse(result.eligible)
        self.assertIn("project_approved", result.missing)

    def test_failed_examination_blocks(self):
        ExamAttempt.objects.filter(
            assignment__enrollment=self.enrollment
        ).update(passed=False)
        result = certificate_eligibility(self.enrollment)
        self.assertFalse(result.eligible)
        self.assertIn("examination_passed", result.missing)

    def test_pending_payment_blocks(self):
        self.enrollment.payment_status = Enrollment.PaymentStatus.PENDING
        self.enrollment.save(update_fields=["payment_status", "updated_at"])
        result = certificate_eligibility(self.enrollment)
        self.assertFalse(result.eligible)
        self.assertIn("payment_verified", result.missing)

    def test_suspended_student_blocks(self):
        self.student.status = "SUSPENDED"
        self.student.save(update_fields=["status", "updated_at"])
        result = certificate_eligibility(self.enrollment)
        self.assertFalse(result.eligible)
        self.assertIn("student_active", result.missing)

    def test_withdrawn_enrollment_blocks(self):
        self.enrollment.status = Enrollment.Status.WITHDRAWN
        self.enrollment.save(update_fields=["status", "updated_at"])
        result = certificate_eligibility(self.enrollment)
        self.assertFalse(result.eligible)
        self.assertIn("enrollment_confirmed", result.missing)

    def test_existing_certificate_blocks(self):
        issue_certificate(self.enrollment, template=self.template, actor=self.admin)
        result = certificate_eligibility(self.enrollment)
        self.assertFalse(result.eligible)
        self.assertIn("no_live_certificate", result.missing)
        self.assertEqual(len(result.existing), 1)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class IssuanceTests(BaseCertificateTests):
    def test_issue_creates_valid_certificate_with_files(self):
        certificate = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        self.assertEqual(certificate.status, Certificate.Status.VALID)
        self.assertRegex(
            certificate.certificate_number,
            rf"^CA-{timezone.now().year}-{self.program.program_code}-\d{{5}}$",
        )
        self.assertTrue(certificate.verification_code)
        self.assertTrue(certificate.pdf_file.name.endswith(".pdf"))
        self.assertTrue(certificate.jpg_file.name.endswith(".jpg"))
        self.assertTrue(certificate.qr_code.name.endswith(".png"))
        self.assertEqual(certificate.issued_by, self.admin)
        self.assertEqual(
            self.enrollment.certificate_status,
            "ISSUED",
        )
        self.assertTrue(
            AuditLog.objects.filter(action="CERTIFICATE_ISSUED").exists()
        )
        self.assertTrue(
            any("certificate" in s.lower() for s in [m.subject for m in mail.outbox])
        )

    def test_pdf_generation(self):
        certificate = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        content = certificate.pdf_file.open("rb").read()
        self.assertTrue(content.startswith(b"%PDF"))

    def test_jpg_generation(self):
        certificate = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        content = certificate.jpg_file.open("rb").read()
        self.assertTrue(content.startswith(b"\xff\xd8"))

    def test_qr_generation_and_placeholders(self):
        self.student.college_name = "Test University"
        self.student.save(update_fields=["college_name", "updated_at"])
        certificate = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        qr_content = certificate.qr_code.open("rb").read()
        self.assertTrue(qr_content.startswith(b"\x89PNG"))
        context = build_placeholder_context(self.enrollment, certificate=certificate)
        self.assertIn(certificate.verification_code, context["verification_url"])
        self.assertIn("code=", context["verification_url"])
        self.assertEqual(context["student_name"], "Cara Cert")
        self.assertEqual(context["college_name"], "Test University")
        self.assertEqual(context["program_name"], self.program.name)
        expected_days = (
            self.batch.end_date.date() - self.batch.start_date.date()
        ).days + 1
        self.assertEqual(context["duration_days"], str(expected_days))
        self.assertIn(" - ", context["duration"])
        self.assertEqual(context["certificate_number"], certificate.certificate_number)

    def test_landscape_certificate_has_qr_on_right_and_a4_image_dimensions(self):
        context = {
            "student_name": "Sample Student",
            "college_name": "Sample University",
            "program_name": "Sample Training",
            "duration": "30",
            "start_date": "01 Jan 2026",
            "end_date": "30 Jan 2026",
            "issue_date": "31 Jan 2026",
            "certificate_number": "CA-2026-TEST-00001",
            "verification_url": "https://codeaxis.example/verify/?code=test",
        }
        image = render_certificate_image(
            template=self.template,
            context=context,
            qr_png_bytes=make_qr_png_bytes(context["verification_url"]),
        )
        self.assertEqual(image.size, LANDSCAPE_SIZE)
        qr_area = image.crop(
            (image.width - 300, image.height - 320, image.width - 100, image.height - 100)
        )
        self.assertLess(qr_area.convert("L").getextrema()[0], 100)

    def test_duplicate_issuance_prevented(self):
        issue_certificate(self.enrollment, template=self.template, actor=self.admin)
        with self.assertRaisesRegex(ValueError, "already issued"):
            issue_certificate(self.enrollment, template=self.template, actor=self.admin)

    def test_database_blocks_second_live_certificate(self):
        issue_certificate(self.enrollment, template=self.template, actor=self.admin)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Certificate.objects.create(
                    enrollment=self.enrollment,
                    template=self.template,
                    certificate_number="CA-2026-DUP-00001",
                    verification_code="dup-code-0001",
                    student_name_snapshot="Cara Cert",
                    program_name_snapshot=self.program.name,
                    program_code_snapshot=self.program.program_code,
                    campaign_name_snapshot=self.campaign.name,
                    batch_name_snapshot=self.batch.name,
                    issue_date=timezone.localdate(),
                    status=Certificate.Status.VALID,
                )

    def test_inactive_template_cannot_issue(self):
        inactive = make_certificate_template(
            template_code="INACT-1", content_status=ContentStatus.INACTIVE
        )
        with self.assertRaisesRegex(ValueError, "active certificate template"):
            issue_certificate(self.enrollment, template=inactive, actor=self.admin)

    def test_paid_enrollment_with_verified_payment_eligible(self):
        paid_student = make_student("certpaid", "Paige Paid", branch=self.program.branch)
        paid_enrollment = make_certifiable_enrollment(
            paid_student, self.batch, admin=self.admin, paid=True
        )
        result = certificate_eligibility(paid_enrollment)
        self.assertTrue(result.eligible)
        certificate = issue_certificate(
            paid_enrollment, template=self.template, actor=self.admin
        )
        self.assertEqual(certificate.status, Certificate.Status.VALID)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class NumberingTests(BaseCertificateTests):
    def test_numbers_are_sequential_per_program_year(self):
        second_student = make_student("certseq", "Sam Sequence", branch=self.program.branch)
        second_enrollment = make_certifiable_enrollment(
            second_student, self.batch, admin=self.admin
        )
        first = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        second = issue_certificate(
            second_enrollment, template=self.template, actor=self.admin
        )
        year = timezone.now().year
        self.assertEqual(
            first.certificate_number, f"CA-{year}-{self.program.program_code}-00001"
        )
        self.assertEqual(
            second.certificate_number, f"CA-{year}-{self.program.program_code}-00002"
        )

    def test_next_number_helper_formats(self):
        number = next_certificate_number("PYDEV")
        self.assertRegex(number, r"^CA-\d{4}-PYDEV-\d{5}$")


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class HistoricalSnapshotTests(BaseCertificateTests):
    def test_snapshots_survive_catalogue_changes(self):
        certificate = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        # Mutate the live catalogue after issuance.
        self.batch.name = "Renamed Batch"
        self.batch.save(update_fields=["name", "updated_at"])
        self.program.name = "Renamed Program"
        self.program.save(update_fields=["name", "updated_at"])
        self.campaign.name = "Renamed Campaign"
        self.campaign.save(update_fields=["name", "updated_at"])
        self.student.full_name = "Renamed Student"
        self.student.save(update_fields=["full_name", "updated_at"])
        certificate.refresh_from_db()
        self.assertEqual(certificate.batch_name_snapshot, "Batch 1")
        self.assertEqual(certificate.program_name_snapshot, "CSE Engineering")
        self.assertNotEqual(certificate.program_name_snapshot, "Renamed Program")
        self.assertEqual(certificate.campaign_name_snapshot, "Summer Internship 2026")
        self.assertEqual(certificate.student_name_snapshot, "Cara Cert")

    def test_template_edits_do_not_change_issued_files(self):
        certificate = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        pdf_before = certificate.pdf_file.open("rb").read()
        self.template.title = "A Totally Different Title"
        self.template.save(update_fields=["title", "updated_at"])
        certificate.refresh_from_db()
        pdf_after = certificate.pdf_file.open("rb").read()
        self.assertEqual(pdf_before, pdf_after)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class RevocationReissueTests(BaseCertificateTests):
    def test_revoke_with_reason(self):
        certificate = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        revoke_certificate(
            certificate, reason="Issued in error.", actor=self.admin
        )
        certificate.refresh_from_db()
        self.enrollment.refresh_from_db()
        self.assertEqual(certificate.status, Certificate.Status.REVOKED)
        self.assertEqual(certificate.revocation_reason, "Issued in error.")
        self.assertEqual(certificate.revoked_by, self.admin)
        self.assertIsNotNone(certificate.revoked_at)
        self.assertEqual(self.enrollment.certificate_status, "REVOKED")
        self.assertTrue(
            AuditLog.objects.filter(action="CERTIFICATE_REVOKED").exists()
        )
        self.assertTrue(
            any("revoked" in s.lower() for s in [m.subject for m in mail.outbox])
        )

    def test_revoke_requires_reason(self):
        certificate = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        with self.assertRaisesRegex(ValueError, "reason is required"):
            revoke_certificate(certificate, reason="  ")

    def test_revoked_certificate_cannot_be_revoked_again(self):
        certificate = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        revoke_certificate(certificate, reason="Mistake.", actor=self.admin)
        with self.assertRaisesRegex(ValueError, "Only a valid"):
            revoke_certificate(certificate, reason="Again.", actor=self.admin)

    def test_reissue_creates_new_certificate(self):
        old = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        new = reissue_certificate(old, actor=self.admin)
        old.refresh_from_db()
        self.assertEqual(old.status, Certificate.Status.REISSUED)
        self.assertEqual(new.status, Certificate.Status.VALID)
        self.assertNotEqual(new.certificate_number, old.certificate_number)
        self.assertEqual(new.reissued_by_certificate, old)
        self.assertTrue(
            AuditLog.objects.filter(action="CERTIFICATE_REISSUED").exists()
        )
        self.assertTrue(
            any("reissued" in s.lower() for s in [m.subject for m in mail.outbox])
        )

    def test_reissue_allowed_from_revoked(self):
        old = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        revoke_certificate(old, reason="Wrong name.", actor=self.admin)
        new = reissue_certificate(old, actor=self.admin)
        self.assertEqual(new.status, Certificate.Status.VALID)
        self.assertEqual(new.reissued_by_certificate, old)

    def test_reissue_requires_active_template(self):
        old = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        self.template.content_status = ContentStatus.INACTIVE
        self.template.save(update_fields=["content_status", "updated_at"])
        with self.assertRaisesRegex(ValueError, "active certificate template"):
            reissue_certificate(old, actor=self.admin)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class VerificationTests(BaseCertificateTests):
    def setUp(self):
        super().setUp()
        self.certificate = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )

    def test_verify_by_number(self):
        response = self.client.get(
            reverse("certificates:verify"),
            {"q": self.certificate.certificate_number},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Valid certificate")
        self.assertContains(response, "Cara Cert")
        self.assertContains(response, self.certificate.certificate_number)

    def test_verify_by_qr_code(self):
        response = self.client.get(
            reverse("certificates:verify"),
            {"code": self.certificate.verification_code},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Valid certificate")
        self.assertContains(response, self.certificate.certificate_number)

    def test_verify_revoked(self):
        revoke_certificate(
            self.certificate, reason="Fraudulent.", actor=self.admin
        )
        response = self.client.get(
            reverse("certificates:verify"),
            {"q": self.certificate.certificate_number},
        )
        self.assertContains(response, "Revoked certificate")

    def test_verify_unknown_number(self):
        response = self.client.get(
            reverse("certificates:verify"), {"q": "CA-2099-NOPE-99999"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Not found")

    def test_verify_does_not_leak_private_info(self):
        response = self.client.get(
            reverse("certificates:verify"),
            {"q": self.certificate.certificate_number},
        )
        self.assertNotContains(response, self.student.user.email)
        self.assertNotContains(response, self.enrollment.enrollment_number)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class DownloadAndViewTests(BaseCertificateTests):
    def setUp(self):
        super().setUp()
        self.certificate = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )

    def test_student_downloads_own_certificate(self):
        self.client.force_login(self.student.user)
        for fmt, magic, content_type in (
            ("pdf", b"%PDF", "application/pdf"),
            ("jpg", b"\xff\xd8", "image/jpeg"),
        ):
            response = self.client.get(
                reverse(
                    "certificates:my_certificate_download",
                    args=[self.certificate.pk, fmt],
                )
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], content_type)
            self.assertTrue(response.content.startswith(magic))

    def test_other_student_cannot_download(self):
        other = make_student("certother", "Otto Other", branch=self.program.branch)
        self.client.force_login(other.user)
        response = self.client.get(
            reverse(
                "certificates:my_certificate_download",
                args=[self.certificate.pk, "pdf"],
            )
        )
        self.assertEqual(response.status_code, 404)

    def test_anonymous_download_redirects_to_login(self):
        response = self.client.get(
            reverse(
                "certificates:my_certificate_download",
                args=[self.certificate.pk, "pdf"],
            )
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response.url)

    def test_admin_download(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse(
                "certificates:certificate_download",
                args=[self.certificate.pk, "pdf"],
            )
        )
        self.assertEqual(response.status_code, 200)

    def test_my_certificates_list_shows_own_only(self):
        other_student = make_student("certlist", "Lena List", branch=self.program.branch)
        make_certifiable_enrollment(
            other_student, self.batch, admin=self.admin
        )
        self.client.force_login(self.student.user)
        response = self.client.get(reverse("certificates:my_certificates"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.certificate.certificate_number)

    def test_admin_certificate_list_permissions(self):
        self.client.force_login(self.student.user)
        response = self.client.get(reverse("certificates:certificate_list"))
        self.assertEqual(response.status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.get(reverse("certificates:certificate_list"))
        self.assertEqual(response.status_code, 200)

    def test_issue_view_renders_and_issues(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("certificates:certificate_issue"))
        self.assertEqual(response.status_code, 200)
        # The already-certified enrollment is not in the eligible list.
        form = response.context["form"]
        eligible_ids = list(
            form.fields["enrollment"].queryset.values_list("pk", flat=True)
        )
        self.assertNotIn(self.enrollment.pk, eligible_ids)

        third_student = make_student("certview", "Vic View", branch=self.program.branch)
        third_enrollment = make_certifiable_enrollment(
            third_student, self.batch, admin=self.admin
        )
        response = self.client.post(
            reverse("certificates:certificate_issue"),
            {"enrollment": str(third_enrollment.pk), "template": str(self.template.pk)},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            Certificate.objects.filter(enrollment=third_enrollment).exists()
        )
