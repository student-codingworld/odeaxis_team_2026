"""Certification payment email notification (payment-notification spec).

Covers the automatic trigger after quiz evaluation / project approval, the
QR image attachment, dynamic payment details, duplicate prevention,
administrator manual send/resend/retry, permissions, audit history and
independence from the existing quiz result email.
"""
import tempfile
from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from audit.models import AuditLog
from campaigns.tests import make_batch, make_campaign, make_program, make_user
from enrollments.models import Enrollment
from enrollments.services import approve_application, submit_application
from examinations.models import (
    ExamAttempt,
    ExaminationAssignment,
    QuestionCategory,
)
from examinations.services import (
    create_examination_assignment,
    save_answer,
    start_exam_attempt,
    submit_attempt,
)
from examinations.tests import make_exam_template, seed_questions
from notifications.models import EmailDeliveryLog, Notification
from payments.models import Payment
from payments.services import (
    PAYMENT_QR_FILENAME,
    get_or_create_payment,
    maybe_send_certification_payment_email,
    resolve_payment_qr_image,
    submit_payment_proof,
    verify_payment,
)
from pricing.tests import set_price
from programs.qualifications import Difficulty
from projects.models import ProjectAllocation
from projects.services import approve_submission, submit_project_submission
from projects.tests import approve_template, make_category, make_student, make_template

UserModel = get_user_model()

MEDIA_ROOT = tempfile.mkdtemp(prefix="codeaxis-certpay-media-")

CERT_SUBJECT_FRAGMENT = "Certification Eligibility"
QUIZ_SUBJECT_FRAGMENT = "Examination result"


def payment_emails():
    return [m for m in mail.outbox if CERT_SUBJECT_FRAGMENT in m.subject]


def quiz_emails():
    return [m for m in mail.outbox if QUIZ_SUBJECT_FRAGMENT in m.subject]


def _proof_upload():
    return SimpleUploadedFile(
        "proof.pdf", b"%PDF-1.4 proof", content_type="application/pdf"
    )


@override_settings(
    MEDIA_ROOT=MEDIA_ROOT,
    PAYMENT_QR_IMAGE_URL="/static/payments/upi-qr.png",
)
class CertificationPaymentBase(TestCase):
    """Shared fixtures: super admin, priced batch, active student."""

    def setUp(self):
        self.superadmin = make_user(
            "cp_super", UserModel.Role.SUPER_ADMINISTRATOR
        )
        self.admin = make_user("cp_admin", UserModel.Role.ADMINISTRATOR)
        self.campaign = make_campaign(is_published=True)
        self.program = make_program()
        self.batch = make_batch(self.campaign, self.program)
        self.branch = self.program.branch
        set_price(self.batch, original="1000.00", base="800.00")
        self.student = make_student(
            "cp_student", "Casey Parker", branch=self.branch
        )

    def make_enrollment(self):
        return self.make_enrollment_for(self.student)

    def make_enrollment_for(self, student):
        application = submit_application(
            student=student, batch=self.batch, statement="Ready to build."
        )
        return approve_application(application, actor=self.superadmin)

    def make_second_student(self, username, full_name):
        """A different student for tests that need a second enrollment."""
        return make_student(username, full_name, branch=self.branch)

    def add_approved_project(
        self, enrollment, status=ProjectAllocation.Status.APPROVED
    ):
        template = approve_template(
            make_template(
                self.program,
                self.branch,
                make_category(f"CP Cat {enrollment.pk} {status}"),
            )
        )
        return ProjectAllocation.objects.create(
            enrollment=enrollment,
            project_template=template,
            selected_difficulty=Difficulty.MEDIUM,
            start_date=timezone.now(),
            due_date=timezone.now() + timedelta(days=7),
            status=status,
        )

    def take_exam(self, enrollment, *, pass_exam=True):
        category, _ = QuestionCategory.objects.get_or_create(name="CP Aptitude")
        seed_questions(self.program, self.branch, category)
        exam_template = make_exam_template(self.program, self.branch, category)
        assignment = create_examination_assignment(
            enrollment,
            exam_template,
            difficulty=Difficulty.MEDIUM,
            assigned_by=self.superadmin,
        )
        attempt = start_exam_attempt(assignment, actor=self.student.user)
        if pass_exam:
            for attempt_question in attempt.attempt_questions.select_related(
                "question"
            ):
                option = (
                    attempt_question.question.options.filter(is_correct=True).first()
                )
                save_answer(attempt, attempt_question.question_id, option.pk)
        with self.captureOnCommitCallbacks(execute=True):
            submit_attempt(attempt, actor=self.student.user)
        attempt.refresh_from_db()
        return attempt

    def record_passed_exam(self, enrollment):
        """Fixture a completed, passed exam without the assignment service.

        ``create_examination_assignment`` refuses enrollments without an
        approved project, so the "exam already passed" scenarios create the
        assignment/attempt rows directly. Eligibility helpers only look at
        ``ExamAttempt(passed=True)``.
        """
        category, _ = QuestionCategory.objects.get_or_create(name="CP Aptitude")
        seed_questions(self.program, self.branch, category)
        exam_template = make_exam_template(self.program, self.branch, category)
        now = timezone.now()
        assignment = ExaminationAssignment.objects.create(
            enrollment=enrollment,
            template=exam_template,
            selected_difficulty=Difficulty.MEDIUM,
            question_snapshot=[],
            assigned_by=self.superadmin,
            status=ExaminationAssignment.Status.COMPLETED,
        )
        return ExamAttempt.objects.create(
            assignment=assignment,
            attempt_number=1,
            expires_at=now + timedelta(hours=1),
            submitted_at=now,
            status=ExamAttempt.Status.GRADED,
            total_marks=20,
            marks_obtained=Decimal("18.00"),
            percentage=Decimal("90.00"),
            passed=True,
        )

    def make_eligible_enrollment(self):
        """Paid enrollment with approved project + passed exam.

        Building it fires the automatic certification payment email (the
        exam trigger runs last), so tests that start from a clean outbox
        should call ``mail.outbox.clear()`` afterwards.
        """
        enrollment = self.make_enrollment()
        self.add_approved_project(enrollment)
        self.take_exam(enrollment, pass_exam=True)
        return enrollment


class AutomaticPaymentEmailTests(CertificationPaymentBase):

    def test_eligible_student_receives_payment_email_after_quiz(self):
        enrollment = self.make_enrollment()
        self.add_approved_project(enrollment)
        self.take_exam(enrollment, pass_exam=True)

        self.assertEqual(len(quiz_emails()), 1)
        self.assertEqual(len(payment_emails()), 1)

        log = EmailDeliveryLog.objects.get(event="CERTIFICATION_PAYMENT")
        self.assertEqual(log.status, EmailDeliveryLog.Status.SENT)
        self.assertEqual(log.sending_method, EmailDeliveryLog.SendingMethod.AUTOMATIC)
        self.assertEqual(log.enrollment_id, enrollment.pk)
        self.assertIsNone(log.initiated_by_id)
        self.assertIn(PAYMENT_QR_FILENAME, log.attachment_names)

        self.assertTrue(
            Notification.objects.filter(
                event="CERTIFICATION_PAYMENT", recipient=self.student.user
            ).exists()
        )

    def test_existing_quiz_result_email_keeps_working_independently(self):
        enrollment = self.make_enrollment()
        self.add_approved_project(enrollment)
        self.take_exam(enrollment, pass_exam=True)

        quiz = quiz_emails()[0]
        payment = payment_emails()[0]
        self.assertNotEqual(quiz.subject, payment.subject)
        self.assertNotIn(
            PAYMENT_QR_FILENAME, [a[0] for a in quiz.attachments]
        )
        self.assertIn(PAYMENT_QR_FILENAME, [a[0] for a in payment.attachments])

    def test_quiz_email_survives_payment_email_qr_failure(self):
        with override_settings(PAYMENT_QR_IMAGE_URL=""):
            enrollment = self.make_enrollment()
            self.add_approved_project(enrollment)
            self.take_exam(enrollment, pass_exam=True)

        self.assertEqual(len(quiz_emails()), 1)
        self.assertEqual(len(payment_emails()), 0)
        failed = EmailDeliveryLog.objects.get(
            event="CERTIFICATION_PAYMENT",
            status=EmailDeliveryLog.Status.FAILED,
        )
        self.assertIn("PAYMENT_QR_IMAGE_URL", failed.last_error)
        self.assertEqual(failed.enrollment_id, enrollment.pk)

    def test_no_payment_email_without_project(self):
        enrollment = self.make_enrollment()
        self.record_passed_exam(enrollment)

        with self.captureOnCommitCallbacks(execute=True):
            sent = maybe_send_certification_payment_email(enrollment)

        self.assertFalse(sent)
        self.assertEqual(len(payment_emails()), 0)
        self.assertFalse(
            EmailDeliveryLog.objects.filter(
                event="CERTIFICATION_PAYMENT"
            ).exists()
        )

    def test_no_payment_email_with_unapproved_project(self):
        enrollment = self.make_enrollment()
        self.add_approved_project(
            enrollment, status=ProjectAllocation.Status.UNDER_REVIEW
        )
        self.record_passed_exam(enrollment)

        with self.captureOnCommitCallbacks(execute=True):
            sent = maybe_send_certification_payment_email(enrollment)

        self.assertFalse(sent)
        self.assertEqual(len(payment_emails()), 0)

    def test_no_payment_email_when_quiz_failed(self):
        enrollment = self.make_enrollment()
        self.add_approved_project(enrollment)
        attempt = self.take_exam(enrollment, pass_exam=False)

        self.assertFalse(attempt.passed)
        self.assertEqual(len(quiz_emails()), 1)
        self.assertEqual(len(payment_emails()), 0)

    def test_project_approval_triggers_email_when_exam_already_passed(self):
        enrollment = self.make_enrollment()
        self.record_passed_exam(enrollment)
        with self.captureOnCommitCallbacks(execute=True):
            sent = maybe_send_certification_payment_email(enrollment)
        self.assertFalse(sent)
        self.assertEqual(len(payment_emails()), 0)

        template = approve_template(
            make_template(
                self.program,
                self.branch,
                make_category(f"CP Approve Cat {enrollment.pk}"),
            )
        )
        allocation = ProjectAllocation.objects.create(
            enrollment=enrollment,
            project_template=template,
            selected_difficulty=Difficulty.MEDIUM,
            start_date=timezone.now(),
            due_date=timezone.now() + timedelta(days=7),
        )
        submission = submit_project_submission(
            allocation,
            submission_file=SimpleUploadedFile(
                "work.zip", b"PK\x03\x04fake", content_type="application/zip"
            ),
        )
        with self.captureOnCommitCallbacks(execute=True):
            approve_submission(submission, actor=self.superadmin, marks=90)

        self.assertEqual(len(payment_emails()), 1)

    def test_project_approval_alone_sends_no_payment_email(self):
        enrollment = self.make_enrollment()
        template = approve_template(
            make_template(
                self.program,
                self.branch,
                make_category(f"CP NoExam Cat {enrollment.pk}"),
            )
        )
        allocation = ProjectAllocation.objects.create(
            enrollment=enrollment,
            project_template=template,
            selected_difficulty=Difficulty.MEDIUM,
            start_date=timezone.now(),
            due_date=timezone.now() + timedelta(days=7),
        )
        submission = submit_project_submission(
            allocation,
            submission_file=SimpleUploadedFile(
                "work.zip", b"PK\x03\x04fake", content_type="application/zip"
            ),
        )
        with self.captureOnCommitCallbacks(execute=True):
            approve_submission(submission, actor=self.superadmin, marks=90)

        self.assertEqual(len(payment_emails()), 0)
        self.assertFalse(
            EmailDeliveryLog.objects.filter(
                event="CERTIFICATION_PAYMENT"
            ).exists()
        )

    def test_repeated_eligibility_checks_do_not_duplicate(self):
        enrollment = self.make_eligible_enrollment()
        self.assertEqual(len(payment_emails()), 1)

        with self.captureOnCommitCallbacks(execute=True):
            first = maybe_send_certification_payment_email(enrollment)
        with self.captureOnCommitCallbacks(execute=True):
            second = maybe_send_certification_payment_email(enrollment)

        self.assertFalse(first)
        self.assertFalse(second)
        self.assertEqual(len(payment_emails()), 1)
        self.assertEqual(
            EmailDeliveryLog.objects.filter(
                event="CERTIFICATION_PAYMENT",
                status=EmailDeliveryLog.Status.SENT,
            ).count(),
            1,
        )

    def test_no_payment_email_after_payment_verified(self):
        enrollment = self.make_eligible_enrollment()
        self.assertEqual(len(payment_emails()), 1)

        payment = get_or_create_payment(enrollment)
        submit_payment_proof(
            payment,
            transaction_id="TXN-CP-VERIFY-1",
            payment_method="UPI",
            payment_proof=_proof_upload(),
        )
        verify_payment(payment, actor=self.superadmin)
        enrollment.refresh_from_db()
        self.assertEqual(
            enrollment.payment_status, Enrollment.PaymentStatus.VERIFIED
        )

        with self.captureOnCommitCallbacks(execute=True):
            sent = maybe_send_certification_payment_email(enrollment)

        self.assertFalse(sent)
        self.assertEqual(len(payment_emails()), 1)


@override_settings(PAYMENT_QR_IMAGE_URL="/static/payments/upi-qr.png")
class PaymentQRImageTests(CertificationPaymentBase):

    def test_resolver_returns_png_bytes_from_static_asset(self):
        data = resolve_payment_qr_image()
        self.assertTrue(data.startswith(b"\x89PNG"))
        image = Image.open(BytesIO(data))
        self.assertEqual(image.format, "PNG")

    def test_payment_email_attaches_real_qr_image(self):
        self.make_eligible_enrollment()
        message = payment_emails()[0]
        attachments = [
            a for a in message.attachments if a[0] == PAYMENT_QR_FILENAME
        ]
        self.assertEqual(len(attachments), 1)
        filename, content, mimetype = attachments[0]
        self.assertEqual(filename, "codeaxis_payment_qr.png")
        self.assertEqual(mimetype, "image/png")
        self.assertTrue(content.startswith(b"\x89PNG"))
        self.assertIsNotNone(Image.open(BytesIO(content)))

    def test_missing_qr_logs_failure_and_sends_nothing(self):
        with override_settings(PAYMENT_QR_IMAGE_URL=""):
            enrollment = self.make_enrollment()
            self.add_approved_project(enrollment)
            self.take_exam(enrollment, pass_exam=True)

        self.assertEqual(len(payment_emails()), 0)
        log = EmailDeliveryLog.objects.get(event="CERTIFICATION_PAYMENT")
        self.assertEqual(log.status, EmailDeliveryLog.Status.FAILED)
        self.assertIn("PAYMENT_QR_IMAGE_URL", log.last_error)

    def test_invalid_qr_asset_is_reported_not_sent(self):
        with override_settings(
            PAYMENT_QR_IMAGE_URL="/static/images/branding/missing-qr.png"
        ):
            enrollment = self.make_enrollment()
            self.add_approved_project(enrollment)
            self.take_exam(enrollment, pass_exam=True)

        self.assertEqual(len(payment_emails()), 0)
        log = EmailDeliveryLog.objects.get(event="CERTIFICATION_PAYMENT")
        self.assertEqual(log.status, EmailDeliveryLog.Status.FAILED)
        self.assertTrue(log.last_error)


class PaymentEmailContentTests(CertificationPaymentBase):

    def test_email_contains_dynamic_payment_and_student_details(self):
        enrollment = self.make_eligible_enrollment()
        message = payment_emails()[0]

        self.assertEqual(message.to, [self.student.user.email])
        self.assertIn("Certification Eligibility", message.subject)

        body = message.body
        self.assertIn("800.00", body)
        self.assertIn("INR", body)
        self.assertIn(enrollment.enrollment_number, body)
        self.assertIn("Casey Parker", body)
        self.assertIn(self.student.user.email, body)
        self.assertIn(self.program.name, body)
        self.assertIn(reverse("payments:my_payments"), body)
        self.assertIn(PAYMENT_QR_FILENAME, body)

        html = message.alternatives[0][0]
        self.assertIn("800.00", html)
        self.assertIn("INR", html)
        self.assertIn(enrollment.enrollment_number, html)
        self.assertIn("/static/payments/upi-qr.png", html)
        self.assertIn(reverse("payments:my_payments"), html)
        self.assertIn("CodeAxis", html)

    def test_payment_amount_comes_from_enrollment_snapshot(self):
        enrollment = self.make_eligible_enrollment()
        self.assertEqual(enrollment.final_price_snapshot, Decimal("800.00"))
        body = payment_emails()[0].body
        self.assertIn(str(enrollment.final_price_snapshot), body)
        self.assertNotIn("1000.00", body)


@override_settings(
    MEDIA_ROOT=MEDIA_ROOT,
    PAYMENT_QR_IMAGE_URL="/static/payments/upi-qr.png",
)
class AdministratorNotificationTests(CertificationPaymentBase):

    def setUp(self):
        super().setUp()
        self.enrollment = self.make_eligible_enrollment()
        mail.outbox.clear()
        self.list_url = reverse("notifications:certification_payment_list")
        self.send_url = reverse(
            "notifications:certification_payment_send", args=[self.enrollment.pk]
        )
        self.history_url = reverse(
            "notifications:certification_payment_history",
            args=[self.enrollment.pk],
        )

    def test_list_page_shows_eligible_student_and_status(self):
        self.client.force_login(self.superadmin)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Casey Parker")
        self.assertContains(response, self.enrollment.enrollment_number)
        self.assertContains(response, "Eligible")
        self.assertContains(response, "Sent")
        self.assertContains(response, self.student.user.email)

    def test_list_search_and_filters(self):
        self.client.force_login(self.superadmin)

        response = self.client.get(self.list_url, {"q": "Casey"})
        self.assertContains(response, self.enrollment.enrollment_number)

        response = self.client.get(self.list_url, {"q": "nobody-matches-this"})
        self.assertContains(response, "No students match the current filters.")

        response = self.client.get(
            self.list_url, {"eligibility": "ineligible"}
        )
        self.assertContains(response, "No students match the current filters.")

        response = self.client.get(self.list_url, {"eligibility": "eligible"})
        self.assertContains(response, self.enrollment.enrollment_number)

        response = self.client.get(self.list_url, {"email_status": "not_sent"})
        self.assertContains(response, "No students match the current filters.")

        response = self.client.get(
            self.list_url, {"program": str(self.program.pk)}
        )
        self.assertContains(response, self.enrollment.enrollment_number)

    def test_only_super_administrator_can_access(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertEqual(self.client.post(self.send_url).status_code, 403)
        self.assertEqual(self.client.get(self.history_url).status_code, 403)

        self.client.force_login(self.student.user)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertEqual(self.client.post(self.send_url).status_code, 403)

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_super_admin_can_send_manually(self):
        self.client.force_login(self.superadmin)
        response = self.client.post(self.send_url, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "sent successfully")
        self.assertEqual(len(payment_emails()), 1)

        log = EmailDeliveryLog.objects.filter(
            event="CERTIFICATION_PAYMENT",
            status=EmailDeliveryLog.Status.SENT,
            sending_method=EmailDeliveryLog.SendingMethod.MANUAL,
        ).get()
        self.assertEqual(log.initiated_by_id, self.superadmin.pk)
        self.assertEqual(log.enrollment_id, self.enrollment.pk)
        self.assertIn(PAYMENT_QR_FILENAME, log.attachment_names)

        self.assertTrue(
            AuditLog.objects.filter(
                action="CERTIFICATION_PAYMENT_EMAIL",
                result_status=AuditLog.ResultStatus.SUCCESS,
                user=self.superadmin,
            ).exists()
        )

    def test_manual_resend_is_recorded_each_time(self):
        self.client.force_login(self.superadmin)
        self.client.post(self.send_url, follow=True)
        self.client.post(self.send_url, follow=True)

        self.assertEqual(len(payment_emails()), 2)
        self.assertEqual(
            EmailDeliveryLog.objects.filter(
                event="CERTIFICATION_PAYMENT",
                sending_method=EmailDeliveryLog.SendingMethod.MANUAL,
                status=EmailDeliveryLog.Status.SENT,
            ).count(),
            2,
        )

    def test_manual_send_rechecks_eligibility(self):
        other = self.make_second_student("cp_ineligible", "Ivy Ineligible")
        ineligible = self.make_enrollment_for(other)  # no project, no exam
        url = reverse(
            "notifications:certification_payment_send", args=[ineligible.pk]
        )
        self.client.force_login(self.superadmin)
        response = self.client.post(url, follow=True)

        self.assertContains(response, "no longer eligible")
        self.assertEqual(len(payment_emails()), 0)
        self.assertTrue(
            AuditLog.objects.filter(
                action="CERTIFICATION_PAYMENT_EMAIL",
                result_status=AuditLog.ResultStatus.DENIED,
            ).exists()
        )

    def test_manual_send_never_creates_or_verifies_payment(self):
        self.client.force_login(self.superadmin)
        self.assertEqual(
            self.enrollment.payment_status, Enrollment.PaymentStatus.PENDING
        )
        self.assertFalse(
            Payment.objects.filter(enrollment=self.enrollment).exists()
        )

        self.client.post(self.send_url, follow=True)

        self.enrollment.refresh_from_db()
        self.assertEqual(
            self.enrollment.payment_status, Enrollment.PaymentStatus.PENDING
        )
        self.assertFalse(
            Payment.objects.filter(enrollment=self.enrollment).exists()
        )

    def test_failed_notification_can_be_retried(self):
        broken_student = self.make_second_student("cp_broken", "Brenda Broken")
        self.client.force_login(self.superadmin)
        with override_settings(PAYMENT_QR_IMAGE_URL=""):
            broken = self.make_enrollment_for(broken_student)
            self.add_approved_project(broken)
            self.take_exam(broken, pass_exam=True)
            mail.outbox.clear()

            broken_url = reverse(
                "notifications:certification_payment_send", args=[broken.pk]
            )
            response = self.client.post(broken_url, follow=True)
            self.assertContains(response, "PAYMENT_QR_IMAGE_URL")
            self.assertEqual(len(payment_emails()), 0)

        failed_logs = EmailDeliveryLog.objects.filter(
            event="CERTIFICATION_PAYMENT",
            enrollment=broken,
            status=EmailDeliveryLog.Status.FAILED,
        )
        self.assertGreaterEqual(failed_logs.count(), 1)
        self.assertTrue(failed_logs.first().last_error)

        # Configuration resolved -> the retry now succeeds with the QR.
        response = self.client.post(broken_url, follow=True)
        self.assertContains(response, "sent successfully")
        self.assertEqual(len(payment_emails()), 1)
        self.assertTrue(
            EmailDeliveryLog.objects.filter(
                event="CERTIFICATION_PAYMENT",
                enrollment=broken,
                status=EmailDeliveryLog.Status.SENT,
            ).exists()
        )

    def test_delivery_panel_retry_resends_full_email_with_qr(self):
        broken_student = self.make_second_student("cp_retry", "Rita Retry")
        with override_settings(PAYMENT_QR_IMAGE_URL=""):
            broken = self.make_enrollment_for(broken_student)
            self.add_approved_project(broken)
            self.take_exam(broken, pass_exam=True)
        mail.outbox.clear()

        failed_log = EmailDeliveryLog.objects.get(
            event="CERTIFICATION_PAYMENT",
            enrollment=broken,
            status=EmailDeliveryLog.Status.FAILED,
        )
        self.client.force_login(self.superadmin)
        response = self.client.post(
            reverse("notifications:delivery_retry", args=[failed_log.pk]),
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(payment_emails()), 1)
        self.assertIn(
            PAYMENT_QR_FILENAME, [a[0] for a in payment_emails()[0].attachments]
        )
        self.assertTrue(
            EmailDeliveryLog.objects.filter(
                event="CERTIFICATION_PAYMENT",
                enrollment=broken,
                status=EmailDeliveryLog.Status.SENT,
            ).exists()
        )

    def test_history_page_lists_attempts(self):
        self.client.force_login(self.superadmin)
        response = self.client.get(self.history_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Casey Parker")
        self.assertContains(response, self.enrollment.enrollment_number)
        self.assertContains(response, "Automatic")
        self.assertContains(response, "Sent")

    def test_sidebar_links_only_for_super_administrator(self):
        self.client.force_login(self.superadmin)
        response = self.client.get(reverse("accounts:super_admin_dashboard"))
        self.assertContains(response, self.list_url)

        self.client.force_login(self.admin)
        response = self.client.get(reverse("accounts:admin_dashboard"))
        self.assertNotContains(response, self.list_url)

    def test_in_app_notification_created_for_student(self):
        # Fixture already sent one automatic email.
        self.assertTrue(
            Notification.objects.filter(
                event="CERTIFICATION_PAYMENT", recipient=self.student.user
            ).exists()
        )
