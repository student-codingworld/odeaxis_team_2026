"""Phase 9: payment records, price snapshots, proof upload (never
auto-verifies), duplicate-reference detection, manual administrator
verification/rejection with reason, corrected-proof resubmission,
payment history and the enrollment payment_status hook that certificate
eligibility depends on."""
import shutil
import tempfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from audit.models import AuditLog
from campaigns.tests import make_batch, make_campaign, make_program, make_user
from enrollments.models import Enrollment
from enrollments.services import approve_application, submit_application
from enrollments.tests import make_student
from pricing.tests import make_offer, set_price

from .context_processors import payment_settings
from .models import Payment
from .services import (
    get_or_create_payment,
    payment_eligibility,
    reject_payment,
    start_payment_review,
    submit_payment_proof,
    verify_payment,
)

UserModel = get_user_model()

MEDIA_ROOT = tempfile.mkdtemp(prefix="codeaxis-p9-media-")


class PaymentSettingsContextProcessorTests(SimpleTestCase):
    @override_settings(
        PAYMENT_QR_IMAGE_URL=(
            "https://example.com/static/payments/upi-qr.png    # temp QR comment"
        )
    )
    def test_qr_image_url_strips_inline_comment_and_trailing_whitespace(self):
        context = payment_settings(RequestFactory().get("/"))

        self.assertEqual(
            context["PAYMENT_QR_IMAGE_URL"],
            "https://example.com/static/payments/upi-qr.png",
        )


def make_proof_upload(
    name="proof.pdf", content=b"%PDF-1.4 proof", content_type="application/pdf"
):
    return SimpleUploadedFile(name, content, content_type=content_type)


def make_paid_enrollment(student, batch, *, actor, original="1000.00", base="800.00"):
    set_price(batch, original=original, base=base)
    application = submit_application(
        student=student, batch=batch, statement="Ready to learn and build."
    )
    return approve_application(application, actor=actor)


def make_free_enrollment(student, batch, *, actor):
    set_price(batch, original="0.00", base="0.00", is_free=True)
    application = submit_application(
        student=student, batch=batch, statement="Ready to learn and build."
    )
    return approve_application(application, actor=actor)


class BasePaymentTests(TestCase):
    def setUp(self):
        self.campaign = make_campaign(is_published=True)
        self.program = make_program()
        self.batch = make_batch(self.campaign, self.program)
        self.admin = make_user("payadmin", UserModel.Role.ADMINISTRATOR)
        self.student = make_student("paystudent", "Pat Payer")
        self.enrollment = make_paid_enrollment(
            self.student, self.batch, actor=self.admin
        )

    def email_subjects(self):
        return [message.subject for message in mail.outbox]


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class PaymentSnapshotTests(BasePaymentTests):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def test_payment_snapshots_original_amount(self):
        payment = get_or_create_payment(self.enrollment)
        self.assertEqual(payment.original_amount, Decimal("1000.00"))
        self.assertEqual(payment.discount_amount, Decimal("0.00"))
        self.assertEqual(payment.final_amount, Decimal("800.00"))
        self.assertEqual(payment.currency, "INR")
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(
            payment.enrollment.payment_status, Enrollment.PaymentStatus.PENDING
        )

    def test_payment_snapshots_offer_amount(self):
        make_offer(campaign=self.campaign)  # FLAT 100 off, auto-apply
        offer_enrollment = make_paid_enrollment(
            make_student("payoffer", "Olive Offer"), self.batch, actor=self.admin
        )
        self.assertEqual(offer_enrollment.discount_snapshot, Decimal("100.00"))
        self.assertEqual(offer_enrollment.final_price_snapshot, Decimal("700.00"))
        payment = get_or_create_payment(offer_enrollment)
        self.assertEqual(payment.original_amount, Decimal("1000.00"))
        self.assertEqual(payment.discount_amount, Decimal("100.00"))
        self.assertEqual(payment.final_amount, Decimal("700.00"))
        self.assertEqual(payment.enrollment.offer_name_snapshot, "Early Bird 100")

    def test_free_program_not_required(self):
        free_enrollment = make_free_enrollment(
            make_student("payfree", "Frida Free"), self.batch, actor=self.admin
        )
        self.assertEqual(
            free_enrollment.payment_status, Enrollment.PaymentStatus.NOT_REQUIRED
        )
        self.assertFalse(Payment.objects.filter(enrollment=free_enrollment).exists())
        with self.assertRaisesRegex(ValueError, "free"):
            get_or_create_payment(free_enrollment)
        eligible, reason = payment_eligibility(free_enrollment)
        self.assertFalse(eligible)
        self.assertEqual(reason, "NOT_REQUIRED")

    def test_free_enrollment_detail_shows_not_required(self):
        free_enrollment = make_free_enrollment(
            make_student("payfree2", "Fred Free"), self.batch, actor=self.admin
        )
        self.client.force_login(free_enrollment.student.user)
        response = self.client.get(
            reverse("payments:my_payment_detail", args=[free_enrollment.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No payment required")
        self.assertFalse(Payment.objects.filter(enrollment=free_enrollment).exists())


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class ProofSubmissionTests(BasePaymentTests):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def test_submit_proof_sets_submitted_and_never_verifies(self):
        payment = get_or_create_payment(self.enrollment)
        submit_payment_proof(
            payment,
            transaction_id="TXN-1001",
            payment_method=Payment.Method.UPI,
            payment_proof=make_proof_upload(),
            actor=self.student.user,
        )
        payment.refresh_from_db()
        self.enrollment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.SUBMITTED)
        self.assertIsNotNone(payment.submitted_at)
        self.assertEqual(payment.amount_paid, payment.final_amount)
        # Uploading proof never auto-verifies.
        self.assertNotEqual(payment.status, Payment.Status.VERIFIED)
        self.assertEqual(
            self.enrollment.payment_status, Enrollment.PaymentStatus.SUBMITTED
        )
        self.assertTrue(
            AuditLog.objects.filter(action="PAYMENT_PROOF_SUBMITTED").exists()
        )
        self.assertTrue(
            any("proof received" in s.lower() for s in self.email_subjects())
        )

    def test_submit_requires_transaction_id_and_proof(self):
        payment = get_or_create_payment(self.enrollment)
        with self.assertRaisesRegex(ValueError, "transaction reference"):
            submit_payment_proof(
                payment,
                transaction_id="  ",
                payment_method=Payment.Method.UPI,
                payment_proof=make_proof_upload(),
            )
        with self.assertRaisesRegex(ValueError, "proof file is required"):
            submit_payment_proof(
                payment,
                transaction_id="TXN-1002",
                payment_method=Payment.Method.UPI,
                payment_proof=None,
            )

    def test_disallowed_file_type_rejected(self):
        payment = get_or_create_payment(self.enrollment)
        with self.assertRaisesRegex(ValueError, "Unsupported proof file type"):
            submit_payment_proof(
                payment,
                transaction_id="TXN-1003",
                payment_method=Payment.Method.UPI,
                payment_proof=make_proof_upload(name="payload.exe", content_type="application/octet-stream"),
            )

    def test_oversized_file_rejected(self):
        payment = get_or_create_payment(self.enrollment)
        big = make_proof_upload(content=b"x" * (6 * 1024 * 1024))
        with self.assertRaisesRegex(ValueError, "too large"):
            submit_payment_proof(
                payment,
                transaction_id="TXN-1004",
                payment_method=Payment.Method.UPI,
                payment_proof=big,
            )

    def test_duplicate_transaction_reference_blocked(self):
        payment = get_or_create_payment(self.enrollment)
        submit_payment_proof(
            payment,
            transaction_id="TXN-DUP",
            payment_method=Payment.Method.UPI,
            payment_proof=make_proof_upload(),
        )
        other_enrollment = make_paid_enrollment(
            make_student("payother", "Oscar Other"), self.batch, actor=self.admin
        )
        other_payment = get_or_create_payment(other_enrollment)
        with self.assertRaisesRegex(ValueError, "already been used"):
            submit_payment_proof(
                other_payment,
                transaction_id="TXN-DUP",
                payment_method=Payment.Method.UPI,
                payment_proof=make_proof_upload(name="other.pdf"),
            )

    def test_underpaid_amount_rejected(self):
        payment = get_or_create_payment(self.enrollment)
        with self.assertRaisesRegex(ValueError, "less than the amount due"):
            submit_payment_proof(
                payment,
                transaction_id="TXN-1005",
                payment_method=Payment.Method.UPI,
                payment_proof=make_proof_upload(),
                amount_paid=Decimal("100.00"),
            )

    def test_resubmission_after_rejection_allowed(self):
        payment = get_or_create_payment(self.enrollment)
        submit_payment_proof(
            payment,
            transaction_id="TXN-BAD",
            payment_method=Payment.Method.UPI,
            payment_proof=make_proof_upload(),
        )
        reject_payment(
            payment,
            reason="Proof is unreadable.",
            actor=self.admin,
        )
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REJECTED)
        submit_payment_proof(
            payment,
            transaction_id="TXN-GOOD",
            payment_method=Payment.Method.BANK_TRANSFER,
            payment_proof=make_proof_upload(name="corrected.png", content_type="image/png"),
        )
        payment.refresh_from_db()
        self.enrollment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.SUBMITTED)
        self.assertEqual(payment.transaction_id, "TXN-GOOD")
        self.assertEqual(payment.rejection_reason, "")
        self.assertEqual(
            self.enrollment.payment_status, Enrollment.PaymentStatus.SUBMITTED
        )

    def test_verified_payment_cannot_resubmit(self):
        payment = get_or_create_payment(self.enrollment)
        submit_payment_proof(
            payment,
            transaction_id="TXN-OK",
            payment_method=Payment.Method.UPI,
            payment_proof=make_proof_upload(),
        )
        verify_payment(payment, actor=self.admin)
        with self.assertRaisesRegex(ValueError, "cannot be submitted"):
            submit_payment_proof(
                payment,
                transaction_id="TXN-AGAIN",
                payment_method=Payment.Method.UPI,
                payment_proof=make_proof_upload(name="again.pdf"),
            )


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class VerificationTests(BasePaymentTests):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def submitted_payment(self):
        payment = get_or_create_payment(self.enrollment)
        submit_payment_proof(
            payment,
            transaction_id="TXN-VERIFY",
            payment_method=Payment.Method.UPI,
            payment_proof=make_proof_upload(),
        )
        return payment

    def test_manual_verification(self):
        payment = self.submitted_payment()
        verify_payment(payment, actor=self.admin)
        payment.refresh_from_db()
        self.enrollment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.VERIFIED)
        self.assertEqual(payment.verified_by, self.admin)
        self.assertIsNotNone(payment.verified_at)
        self.assertEqual(
            self.enrollment.payment_status, Enrollment.PaymentStatus.VERIFIED
        )
        self.assertTrue(AuditLog.objects.filter(action="PAYMENT_VERIFIED").exists())
        self.assertTrue(
            any("verified" in s.lower() and "payment" in s.lower() for s in self.email_subjects())
        )

    def test_under_review_then_verify(self):
        payment = self.submitted_payment()
        start_payment_review(payment, actor=self.admin)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.UNDER_REVIEW)
        self.assertTrue(
            AuditLog.objects.filter(action="PAYMENT_UNDER_REVIEW").exists()
        )
        verify_payment(payment, actor=self.admin)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.VERIFIED)

    def test_rejection_with_reason(self):
        payment = self.submitted_payment()
        reject_payment(
            payment, reason="Receipt is cropped.", actor=self.admin
        )
        payment.refresh_from_db()
        self.enrollment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REJECTED)
        self.assertEqual(payment.rejection_reason, "Receipt is cropped.")
        self.assertEqual(
            self.enrollment.payment_status, Enrollment.PaymentStatus.REJECTED
        )
        self.assertTrue(AuditLog.objects.filter(action="PAYMENT_REJECTED").exists())
        self.assertTrue(
            any("rejected" in s.lower() and "payment" in s.lower() for s in self.email_subjects())
        )

    def test_rejection_requires_reason(self):
        payment = self.submitted_payment()
        with self.assertRaisesRegex(ValueError, "reason is required"):
            reject_payment(payment, reason="   ")

    def test_unauthorized_verification_rejected(self):
        payment = self.submitted_payment()
        self.client.force_login(self.student.user)
        response = self.client.post(
            reverse("payments:payment_verify", args=[payment.pk])
        )
        self.assertEqual(response.status_code, 403)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.SUBMITTED)
        # Anonymous users are redirected to login.
        self.client.logout()
        response = self.client.post(
            reverse("payments:payment_verify", args=[payment.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response.url)

    def test_certificate_eligibility_update(self):
        """Verification flips the enrollment flag that certificate
        eligibility (Phase 10) requires: VERIFIED or NOT_REQUIRED."""
        payment = self.submitted_payment()
        self.assertNotIn(
            self.enrollment.payment_status,
            (Enrollment.PaymentStatus.VERIFIED, Enrollment.PaymentStatus.NOT_REQUIRED),
        )
        verify_payment(payment, actor=self.admin)
        self.enrollment.refresh_from_db()
        self.assertIn(
            self.enrollment.payment_status,
            (Enrollment.PaymentStatus.VERIFIED, Enrollment.PaymentStatus.NOT_REQUIRED),
        )


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class PaymentViewTests(BasePaymentTests):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def test_my_payments_list_shows_own_enrollments_only(self):
        other_enrollment = make_paid_enrollment(
            make_student("payview", "Vic View"), self.batch, actor=self.admin
        )
        self.client.force_login(self.student.user)
        response = self.client.get(reverse("payments:my_payments"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.enrollment.enrollment_number)
        self.assertNotContains(response, other_enrollment.enrollment_number)

    def test_detail_get_creates_payment_and_emails_instructions_once(self):
        self.client.force_login(self.student.user)
        url = reverse("payments:my_payment_detail", args=[self.enrollment.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        payment = Payment.objects.get(enrollment=self.enrollment)
        self.assertEqual(payment.status, Payment.Status.PENDING)
        instruction_mails = [
            s for s in self.email_subjects() if "instructions" in s.lower()
        ]
        self.assertEqual(len(instruction_mails), 1)
        # Second visit: no duplicate record, no duplicate instructions email.
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Payment.objects.filter(enrollment=self.enrollment).count(), 1)
        instruction_mails = [
            s for s in self.email_subjects() if "instructions" in s.lower()
        ]
        self.assertEqual(len(instruction_mails), 1)

    def test_detail_post_submits_proof(self):
        self.client.force_login(self.student.user)
        response = self.client.post(
            reverse("payments:my_payment_detail", args=[self.enrollment.pk]),
            {
                "transaction_id": "TXN-VIEW",
                "payment_method": Payment.Method.UPI,
                "payment_reference": "app-ref",
                "amount_paid": "",
                "payment_proof": make_proof_upload(),
            },
        )
        self.assertEqual(response.status_code, 302)
        payment = Payment.objects.get(enrollment=self.enrollment)
        self.assertEqual(payment.status, Payment.Status.SUBMITTED)
        self.assertEqual(payment.transaction_id, "TXN-VIEW")

    def test_detail_404_for_other_students_enrollment(self):
        other_enrollment = make_paid_enrollment(
            make_student("payhide", "Hal Hidden"), self.batch, actor=self.admin
        )
        self.client.force_login(self.student.user)
        response = self.client.get(
            reverse("payments:my_payment_detail", args=[other_enrollment.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_admin_list_permissions(self):
        self.client.force_login(self.student.user)
        response = self.client.get(reverse("payments:payment_list"))
        self.assertEqual(response.status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.get(reverse("payments:payment_list"))
        self.assertEqual(response.status_code, 200)

    def test_admin_detail_shows_proof_and_actions(self):
        payment = get_or_create_payment(self.enrollment)
        submit_payment_proof(
            payment,
            transaction_id="TXN-ADMIN",
            payment_method=Payment.Method.UPI,
            payment_proof=make_proof_upload(),
        )
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("payments:payment_detail", args=[payment.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "TXN-ADMIN")
        self.assertContains(response, "Verify payment")
        self.assertContains(response, "Reject with reason")

    def test_admin_verify_view(self):
        payment = get_or_create_payment(self.enrollment)
        submit_payment_proof(
            payment,
            transaction_id="TXN-VIEWOK",
            payment_method=Payment.Method.UPI,
            payment_proof=make_proof_upload(),
        )
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("payments:payment_verify", args=[payment.pk])
        )
        self.assertEqual(response.status_code, 302)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.VERIFIED)
        self.assertEqual(payment.verified_by, self.admin)

    def test_admin_reject_view_requires_reason(self):
        payment = get_or_create_payment(self.enrollment)
        submit_payment_proof(
            payment,
            transaction_id="TXN-VIEWREJ",
            payment_method=Payment.Method.UPI,
            payment_proof=make_proof_upload(),
        )
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("payments:payment_reject", args=[payment.pk]),
            {"rejection_reason": ""},
        )
        self.assertEqual(response.status_code, 302)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.SUBMITTED)
        response = self.client.post(
            reverse("payments:payment_reject", args=[payment.pk]),
            {"rejection_reason": "Blurry receipt."},
        )
        self.assertEqual(response.status_code, 302)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REJECTED)
        self.assertEqual(payment.rejection_reason, "Blurry receipt.")

    def test_student_cannot_access_admin_payment_pages(self):
        payment = get_or_create_payment(self.enrollment)
        self.client.force_login(self.student.user)
        for url in (
            reverse("payments:payment_detail", args=[payment.pk]),
            reverse("payments:payment_verify", args=[payment.pk]),
            reverse("payments:payment_reject", args=[payment.pk]),
            reverse("payments:payment_review", args=[payment.pk]),
        ):
            response = self.client.post(url)
            self.assertEqual(response.status_code, 403, url)
            response = self.client.get(url)
            self.assertEqual(response.status_code, 403, url)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class ProtectedProofFileTests(BasePaymentTests):
    """Phase 14: payment proofs are only reachable through the
    ownership-checked endpoint, never a public /media/ path."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        super().setUp()
        self.payment = get_or_create_payment(self.enrollment)
        submit_payment_proof(
            self.payment,
            transaction_id="TXN-FILE-01",
            payment_method=Payment.Method.UPI,
            payment_proof=make_proof_upload(name="proof.pdf"),
            actor=self.student.user,
        )
        self.other = make_student("payother", "Olive Other")
        self.content_manager = make_user(
            "paycontent", UserModel.Role.ACADEMIC_CONTENT_MANAGER
        )
        self.url = reverse("payments:proof_file", args=[self.payment.pk])

    def test_owner_student_downloads_own_proof(self):
        self.client.force_login(self.student.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("private", response["Cache-Control"])

    def test_other_student_gets_404(self):
        self.client.force_login(self.other.user)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_administrator_downloads_any_proof(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_non_reviewer_staff_gets_403(self):
        self.client.force_login(self.content_manager)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={self.url}")

    def test_unknown_payment_404_for_owner(self):
        self.client.force_login(self.student.user)
        self.assertEqual(
            self.client.get(reverse("payments:proof_file", args=[9999])).status_code,
            404,
        )

    def test_payment_detail_links_protected_endpoint(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("payments:payment_detail", args=[self.payment.pk])
        )
        self.assertContains(response, self.url)
        self.assertNotContains(response, self.payment.payment_proof.url)
