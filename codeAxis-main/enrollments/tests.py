"""Phase 5: application submission, review workflow, enrollment approval,
capacity/waitlist, price snapshots and student ownership tests."""
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from campaigns.tests import make_batch, make_campaign, make_program, make_user
from pricing.models import InternshipOffer
from pricing.services import calculate_price, is_offer_eligible
from pricing.tests import make_offer, set_price
from students.models import StudentProfile

from .models import Enrollment, InternshipApplication
from .services import (
    approve_application,
    next_application_number,
    next_enrollment_number,
    reject_application,
    start_review,
    submit_application,
    waitlist_application,
    withdraw_application,
)

UserModel = get_user_model()

PASSWORD = "S3cure!TestPassw0rd"

MEDIA_ROOT = tempfile.mkdtemp(prefix="codeaxis-p14-enr-media-")


def make_student(username, full_name="Test Student", status=None):
    status = status or StudentProfile.Status.ACTIVE
    user = UserModel.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=PASSWORD,
        role=UserModel.Role.STUDENT,
    )
    return StudentProfile.objects.create(
        user=user,
        full_name=full_name,
        current_course_or_qualification="BCA",
        college_name="Test College",
        status=status,
    )


class BaseEnrollmentTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.campaign = make_campaign(is_published=True)
        self.program = make_program()
        self.batch = make_batch(self.campaign, self.program)
        self.admin = make_user("enradmin", UserModel.Role.ADMINISTRATOR)
        self.student = make_student("enrstudent", "Alice Student")
        self.other = make_student("enrother", "Bob Other")


class NumberGenerationTests(BaseEnrollmentTests):
    def test_application_number_format(self):
        self.assertRegex(
            next_application_number(),
            rf"^APP-{timezone.now().year}-\d{{5}}$",
        )

    def test_enrollment_number_format(self):
        self.assertRegex(
            next_enrollment_number(),
            rf"^ENR-{timezone.now().year}-\d{{5}}$",
        )

    def test_application_numbers_are_sequential(self):
        first = submit_application(
            student=self.student, batch=self.batch, statement="First statement"
        )
        second = submit_application(
            student=self.other, batch=self.batch, statement="Second statement"
        )
        n1 = int(first.application_number.rsplit("-", 1)[-1])
        n2 = int(second.application_number.rsplit("-", 1)[-1])
        self.assertEqual(n2, n1 + 1)


class ApplicationSubmissionTests(BaseEnrollmentTests):
    def test_submit_creates_submitted_application_with_audit(self):
        application = submit_application(
            student=self.student, batch=self.batch, statement="I want to learn."
        )
        self.assertEqual(application.status, InternshipApplication.Status.SUBMITTED)
        self.assertEqual(application.student, self.student)
        self.assertEqual(application.batch, self.batch)
        self.assertTrue(
            AuditLog.objects.filter(
                action="APPLICATION_SUBMITTED", entity_id=str(application.pk)
            ).exists()
        )

    def test_pending_profile_cannot_apply(self):
        pending = make_student("enrpending", status=StudentProfile.Status.PENDING)
        with self.assertRaisesRegex(ValueError, "activated"):
            submit_application(
                student=pending, batch=self.batch, statement="Let me in please."
            )

    def test_duplicate_open_application_blocked(self):
        submit_application(
            student=self.student, batch=self.batch, statement="First try here."
        )
        with self.assertRaisesRegex(ValueError, "already have an open application"):
            submit_application(
                student=self.student, batch=self.batch, statement="Second try here."
            )

    def test_rejected_application_allows_reapplication(self):
        application = submit_application(
            student=self.student, batch=self.batch, statement="First try here."
        )
        reject_application(application, actor=self.admin, reason="Incomplete")
        retry = submit_application(
            student=self.student, batch=self.batch, statement="Second try here."
        )
        self.assertEqual(retry.status, InternshipApplication.Status.SUBMITTED)
        self.assertNotEqual(retry.pk, application.pk)

    def test_existing_enrollment_blocks_application(self):
        Enrollment.objects.create(
            student=self.student,
            batch=self.batch,
            enrollment_number=next_enrollment_number(),
        )
        with self.assertRaisesRegex(ValueError, "already enrolled"):
            submit_application(
                student=self.student, batch=self.batch, statement="Too late now."
            )

    def test_closed_registration_blocks_submission(self):
        self.batch.registration_start = self.now - timedelta(days=10)
        self.batch.registration_end = self.now - timedelta(days=1)
        self.batch.save()
        with self.assertRaisesRegex(ValueError, "closed"):
            submit_application(
                student=self.student, batch=self.batch, statement="Window shut."
            )

    def test_unpublished_campaign_blocks_submission(self):
        self.campaign.is_published = False
        self.campaign.save()
        with self.assertRaisesRegex(ValueError, "not published"):
            submit_application(
                student=self.student, batch=self.batch, statement="Hidden batch."
            )

    def test_full_batch_without_waitlist_blocks_submission(self):
        self.batch.maximum_students = 1
        self.batch.allow_waitlist = False
        self.batch.save()
        Enrollment.objects.create(
            student=self.other,
            batch=self.batch,
            enrollment_number=next_enrollment_number(),
        )
        with self.assertRaisesRegex(ValueError, "full"):
            submit_application(
                student=self.student, batch=self.batch, statement="No room left."
            )


class ApplicationApprovalTests(BaseEnrollmentTests):
    def test_approval_creates_enrollment_with_snapshots(self):
        set_price(self.batch, original="1000.00", base="800.00")
        make_offer(self.batch)
        application = submit_application(
            student=self.student, batch=self.batch, statement="Ready to join."
        )
        enrollment = approve_application(application, actor=self.admin)

        self.assertEqual(enrollment.student, self.student)
        self.assertEqual(enrollment.batch, self.batch)
        self.assertEqual(enrollment.application, application)
        self.assertRegex(
            enrollment.enrollment_number,
            rf"^ENR-{timezone.now().year}-\d{{5}}$",
        )
        self.assertEqual(enrollment.original_price_snapshot, Decimal("1000.00"))
        self.assertEqual(enrollment.discount_snapshot, Decimal("100.00"))
        self.assertEqual(enrollment.final_price_snapshot, Decimal("700.00"))
        self.assertEqual(enrollment.offer_name_snapshot, "Early Bird 100")
        self.assertEqual(enrollment.currency_snapshot, "INR")
        self.assertEqual(
            enrollment.payment_status, Enrollment.PaymentStatus.PENDING
        )
        self.assertEqual(enrollment.status, Enrollment.Status.ACTIVE)

        application.refresh_from_db()
        self.assertEqual(application.status, InternshipApplication.Status.APPROVED)
        self.assertEqual(application.reviewed_by, self.admin)
        self.assertIsNotNone(application.reviewed_at)

    def test_approval_creates_audit_records_and_email(self):
        set_price(self.batch, original="500.00", base="500.00")
        application = submit_application(
            student=self.student, batch=self.batch, statement="Audit me please."
        )
        enrollment = approve_application(application, actor=self.admin)
        self.assertTrue(
            AuditLog.objects.filter(
                action="APPLICATION_APPROVED", entity_id=str(application.pk)
            ).exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(
                action="ENROLLMENT_CREATED", entity_id=str(enrollment.pk)
            ).exists()
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Enrollment confirmed", mail.outbox[0].subject)

    def test_free_batch_enrollment_is_not_required_payment(self):
        set_price(self.batch, original="0.00", base="0.00", is_free=True)
        application = submit_application(
            student=self.student, batch=self.batch, statement="Free batch apply."
        )
        enrollment = approve_application(application, actor=self.admin)
        self.assertEqual(
            enrollment.payment_status, Enrollment.PaymentStatus.NOT_REQUIRED
        )
        self.assertEqual(enrollment.final_price_snapshot, Decimal("0.00"))

    def test_approval_without_price_blocked(self):
        application = submit_application(
            student=self.student, batch=self.batch, statement="No price set yet."
        )
        with self.assertRaisesRegex(ValueError, "No price has been configured"):
            approve_application(application, actor=self.admin)

    def test_approval_after_registration_window_closed_still_allowed(self):
        set_price(self.batch, original="500.00", base="500.00")
        application = submit_application(
            student=self.student, batch=self.batch, statement="Apply while open."
        )
        self.batch.registration_start = self.now - timedelta(days=10)
        self.batch.registration_end = self.now - timedelta(days=1)
        self.batch.save()
        enrollment = approve_application(application, actor=self.admin)
        self.assertEqual(enrollment.status, Enrollment.Status.ACTIVE)

    def test_approval_when_batch_filled_by_others_blocked(self):
        set_price(self.batch, original="500.00", base="500.00")
        application = submit_application(
            student=self.student, batch=self.batch, statement="Before it fills."
        )
        self.batch.maximum_students = 1
        self.batch.save()
        Enrollment.objects.create(
            student=self.other,
            batch=self.batch,
            enrollment_number=next_enrollment_number(),
        )
        with self.assertRaisesRegex(ValueError, "Cannot confirm enrollment"):
            approve_application(application, actor=self.admin)
        application.refresh_from_db()
        self.assertEqual(application.status, InternshipApplication.Status.SUBMITTED)
        self.assertFalse(Enrollment.objects.filter(student=self.student).exists())

    def test_cannot_approve_terminal_application(self):
        application = submit_application(
            student=self.student, batch=self.batch, statement="Will be rejected."
        )
        reject_application(application, actor=self.admin, reason="No")
        with self.assertRaisesRegex(ValueError, "rejected"):
            approve_application(application, actor=self.admin)

    def test_approval_blocks_second_application_for_same_batch(self):
        set_price(self.batch, original="500.00", base="500.00")
        application = submit_application(
            student=self.student, batch=self.batch, statement="First application."
        )
        approve_application(application, actor=self.admin)
        with self.assertRaisesRegex(ValueError, "already enrolled"):
            submit_application(
                student=self.student,
                batch=self.batch,
                statement="Second application."
            )

    def test_approval_increments_offer_usage_count(self):
        set_price(self.batch, original="1000.00", base="800.00")
        offer = make_offer(self.batch)
        application = submit_application(
            student=self.student, batch=self.batch, statement="Use the offer."
        )
        enrollment = approve_application(application, actor=self.admin)
        offer.refresh_from_db()
        self.assertEqual(offer.usage_count, 1)
        self.assertEqual(enrollment.offer, offer)

    def test_per_student_usage_counts_confirmed_enrollments(self):
        set_price(self.batch, original="1000.00", base="800.00")
        offer = make_offer(self.batch, per_student_limit=1)
        application = submit_application(
            student=self.student, batch=self.batch, statement="Limit test."
        )
        approve_application(application, actor=self.admin)
        eligible, code = is_offer_eligible(
            offer, batch=self.batch, student=self.student
        )
        self.assertFalse(eligible)
        self.assertEqual(code, "PER_STUDENT_LIMIT_REACHED")


class PriceSnapshotTests(BaseEnrollmentTests):
    def test_snapshot_survives_later_price_change(self):
        from pricing.services import set_batch_price

        set_price(self.batch, original="1000.00", base="800.00")
        application = submit_application(
            student=self.student, batch=self.batch, statement="Snapshot test."
        )
        enrollment = approve_application(application, actor=self.admin)

        set_batch_price(
            self.batch,
            currency="INR",
            original_price=Decimal("1200.00"),
            base_price=Decimal("1000.00"),
            is_free=False,
        )
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.final_price_snapshot, Decimal("800.00"))
        self.assertEqual(enrollment.original_price_snapshot, Decimal("1000.00"))
        quote = calculate_price(self.batch)
        self.assertEqual(quote.final_price, Decimal("1000.00"))


class ReviewWorkflowTests(BaseEnrollmentTests):
    def test_start_review_moves_to_under_review(self):
        application = submit_application(
            student=self.student, batch=self.batch, statement="Review me soon."
        )
        start_review(application, actor=self.admin)
        application.refresh_from_db()
        self.assertEqual(application.status, InternshipApplication.Status.UNDER_REVIEW)
        self.assertEqual(application.reviewed_by, self.admin)
        self.assertTrue(
            AuditLog.objects.filter(action="APPLICATION_UNDER_REVIEW").exists()
        )

    def test_start_review_on_terminal_application_blocked(self):
        application = submit_application(
            student=self.student, batch=self.batch, statement="Will withdraw now."
        )
        withdraw_application(application, actor=self.student.user)
        with self.assertRaisesRegex(ValueError, "withdrawn"):
            start_review(application, actor=self.admin)

    def test_reject_stores_reason_and_reviewer(self):
        application = submit_application(
            student=self.student, batch=self.batch, statement="Please reject me."
        )
        reject_application(application, actor=self.admin, reason="Statement too short")
        application.refresh_from_db()
        self.assertEqual(application.status, InternshipApplication.Status.REJECTED)
        self.assertEqual(application.review_notes, "Statement too short")
        self.assertEqual(application.reviewed_by, self.admin)
        self.assertIsNotNone(application.reviewed_at)
        self.assertTrue(
            AuditLog.objects.filter(action="APPLICATION_REJECTED").exists()
        )

    def test_reject_terminal_application_blocked(self):
        application = submit_application(
            student=self.student, batch=self.batch, statement="Double reject test."
        )
        reject_application(application, actor=self.admin, reason="first")
        with self.assertRaisesRegex(ValueError, "rejected"):
            reject_application(application, actor=self.admin, reason="second")

    def test_waitlist_service_moves_status(self):
        application = submit_application(
            student=self.student, batch=self.batch, statement="Waitlist please."
        )
        waitlist_application(application, actor=self.admin, reason="full batch")
        application.refresh_from_db()
        self.assertEqual(application.status, InternshipApplication.Status.WAITLISTED)
        self.assertTrue(
            AuditLog.objects.filter(action="APPLICATION_WAITLISTED").exists()
        )

    def test_withdraw_open_application(self):
        application = submit_application(
            student=self.student, batch=self.batch, statement="Changed my mind."
        )
        withdraw_application(application, actor=self.student.user)
        application.refresh_from_db()
        self.assertEqual(application.status, InternshipApplication.Status.WITHDRAWN)
        self.assertTrue(
            AuditLog.objects.filter(action="APPLICATION_WITHDRAWN").exists()
        )

    def test_withdraw_approved_application_blocked(self):
        set_price(self.batch, is_free=True, original="0.00", base="0.00")
        application = submit_application(
            student=self.student, batch=self.batch, statement="Approved already."
        )
        approve_application(application, actor=self.admin)
        with self.assertRaisesRegex(ValueError, "approved"):
            withdraw_application(application, actor=self.student.user)


class WaitlistAndCapacityTests(BaseEnrollmentTests):
    def test_full_batch_auto_waitlists_when_allowed(self):
        self.batch.maximum_students = 1
        self.batch.allow_waitlist = True
        self.batch.save()
        Enrollment.objects.create(
            student=self.other,
            batch=self.batch,
            enrollment_number=next_enrollment_number(),
        )
        application = submit_application(
            student=self.student, batch=self.batch, statement="Waitlist me."
        )
        self.assertEqual(application.status, InternshipApplication.Status.WAITLISTED)

    def test_waitlisted_application_can_still_be_approved_when_seat_frees(self):
        set_price(self.batch, is_free=True, original="0.00", base="0.00")
        self.batch.maximum_students = 1
        self.batch.allow_waitlist = True
        self.batch.save()
        filler = Enrollment.objects.create(
            student=self.other,
            batch=self.batch,
            enrollment_number=next_enrollment_number(),
        )
        application = submit_application(
            student=self.student, batch=self.batch, statement="Waitlist approve."
        )
        self.assertEqual(application.status, InternshipApplication.Status.WAITLISTED)
        filler.status = Enrollment.Status.CANCELLED
        filler.save(update_fields=["status"])
        enrollment = approve_application(application, actor=self.admin)
        self.assertEqual(enrollment.status, Enrollment.Status.ACTIVE)

    def test_enrolled_count_counts_only_seat_holding_statuses(self):
        from campaigns.services import enrolled_count

        enrollment = Enrollment.objects.create(
            student=self.student,
            batch=self.batch,
            enrollment_number=next_enrollment_number(),
        )
        self.assertEqual(enrolled_count(self.batch), 1)
        enrollment.status = Enrollment.Status.CANCELLED
        enrollment.save(update_fields=["status"])
        self.assertEqual(enrolled_count(self.batch), 0)
        enrollment.status = Enrollment.Status.WITHDRAWN
        enrollment.save(update_fields=["status"])
        self.assertEqual(enrolled_count(self.batch), 0)
        enrollment.status = Enrollment.Status.ACTIVE
        enrollment.save(update_fields=["status"])
        self.assertEqual(enrolled_count(self.batch), 1)


class ApplicationViewTests(BaseEnrollmentTests):
    def apply_url(self):
        return reverse("enrollments:apply", args=[self.batch.pk])

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(self.apply_url())
        self.assertRedirects(
            response, f"{reverse('accounts:login')}?next={self.apply_url()}"
        )

    def test_student_can_open_apply_page(self):
        self.client.force_login(self.student.user)
        response = self.client.get(self.apply_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Apply to")

    def test_team_role_gets_403_on_apply_page(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.apply_url())
        self.assertEqual(response.status_code, 403)

    def test_apply_post_creates_application(self):
        self.client.force_login(self.student.user)
        response = self.client.post(
            self.apply_url(), {"statement": "I am eager to build projects."}
        )
        self.assertRedirects(response, reverse("enrollments:my_applications"))
        application = InternshipApplication.objects.get(student=self.student)
        self.assertEqual(application.status, InternshipApplication.Status.SUBMITTED)

    def test_apply_post_with_blank_statement_renders_errors(self):
        self.client.force_login(self.student.user)
        response = self.client.post(self.apply_url(), {"statement": "   "})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "statement", status_code=200)
        self.assertFalse(InternshipApplication.objects.exists())

    def test_apply_post_when_full_shows_error(self):
        self.batch.maximum_students = 1
        self.batch.allow_waitlist = False
        self.batch.save()
        Enrollment.objects.create(
            student=self.other,
            batch=self.batch,
            enrollment_number=next_enrollment_number(),
        )
        self.client.force_login(self.student.user)
        response = self.client.post(
            self.apply_url(), {"statement": "Trying for a full batch."}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "full")
        self.assertFalse(
            InternshipApplication.objects.filter(student=self.student).exists()
        )


class StudentOwnershipTests(BaseEnrollmentTests):
    def test_withdraw_other_students_application_returns_404(self):
        application = submit_application(
            student=self.student, batch=self.batch, statement="Mine only statement."
        )
        self.client.force_login(self.other.user)
        url = reverse("enrollments:withdraw", args=[application.pk])
        response = self.client.post(url)
        self.assertEqual(response.status_code, 404)
        application.refresh_from_db()
        self.assertEqual(application.status, InternshipApplication.Status.SUBMITTED)

    def test_my_applications_list_shows_only_own(self):
        mine = submit_application(
            student=self.student, batch=self.batch, statement="My own statement."
        )
        theirs = submit_application(
            student=self.other, batch=self.batch, statement="Their own statement."
        )
        self.client.force_login(self.student.user)
        response = self.client.get(reverse("enrollments:my_applications"))
        self.assertContains(response, mine.application_number)
        self.assertNotContains(response, theirs.application_number)

    def test_withdraw_own_application_via_view(self):
        application = submit_application(
            student=self.student, batch=self.batch, statement="Withdraw me now."
        )
        self.client.force_login(self.student.user)
        url = reverse("enrollments:withdraw", args=[application.pk])
        response = self.client.post(url)
        self.assertRedirects(response, reverse("enrollments:my_applications"))
        application.refresh_from_db()
        self.assertEqual(application.status, InternshipApplication.Status.WITHDRAWN)

    def test_my_enrollments_page_shows_confirmed_enrollment(self):
        set_price(self.batch, is_free=True, original="0.00", base="0.00")
        application = submit_application(
            student=self.student, batch=self.batch, statement="Show my enrollment."
        )
        enrollment = approve_application(application, actor=self.admin)
        self.client.force_login(self.student.user)
        response = self.client.get(reverse("enrollments:my_enrollments"))
        self.assertContains(response, enrollment.enrollment_number)

    def test_student_cannot_open_review_queue(self):
        self.client.force_login(self.student.user)
        response = self.client.get(reverse("enrollments:admin_list"))
        self.assertEqual(response.status_code, 403)

    def test_other_student_cannot_open_application_detail(self):
        application = submit_application(
            student=self.student, batch=self.batch, statement="Private statement."
        )
        self.client.force_login(self.other.user)
        response = self.client.get(
            reverse("enrollments:admin_detail", args=[application.pk])
        )
        self.assertEqual(response.status_code, 403)


class AdministratorReviewViewTests(BaseEnrollmentTests):
    def setUp(self):
        super().setUp()
        self.application = submit_application(
            student=self.student,
            batch=self.batch,
            statement="Administrator will review this.",
        )
        self.client.force_login(self.admin)

    def test_review_queue_renders(self):
        response = self.client.get(reverse("enrollments:admin_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.application.application_number)

    def test_review_queue_filters_by_status(self):
        response = self.client.get(
            reverse("enrollments:admin_list"), {"status": "SUBMITTED"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.application.application_number)
        response = self.client.get(
            reverse("enrollments:admin_list"), {"status": "APPROVED"}
        )
        self.assertNotContains(response, self.application.application_number)

    def test_detail_renders_with_action_forms(self):
        response = self.client.get(
            reverse("enrollments:admin_detail", args=[self.application.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Approve")

    def test_offer_manager_cannot_review(self):
        offer_manager = make_user("enroffmgr", UserModel.Role.INTERNSHIP_OFFER_MANAGER)
        self.client.force_login(offer_manager)
        response = self.client.get(reverse("enrollments:admin_list"))
        self.assertEqual(response.status_code, 403)

    def test_approve_action_via_view_confirms_enrollment(self):
        set_price(self.batch, is_free=True, original="0.00", base="0.00")
        url = reverse("enrollments:approve", args=[self.application.pk])
        response = self.client.post(url)
        self.assertRedirects(
            response, reverse("enrollments:admin_detail", args=[self.application.pk])
        )
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, InternshipApplication.Status.APPROVED)
        self.assertTrue(Enrollment.objects.filter(student=self.student).exists())

    def test_approve_action_without_price_shows_error(self):
        url = reverse("enrollments:approve", args=[self.application.pk])
        response = self.client.post(url, follow=True)
        self.assertContains(response, "No price has been configured")
        self.application.refresh_from_db()
        self.assertEqual(
            self.application.status, InternshipApplication.Status.SUBMITTED
        )

    def test_reject_action_requires_reason(self):
        url = reverse("enrollments:reject", args=[self.application.pk])
        response = self.client.post(url, follow=True)
        self.assertContains(response, "reason is required")
        self.application.refresh_from_db()
        self.assertEqual(
            self.application.status, InternshipApplication.Status.SUBMITTED
        )

    def test_reject_action_with_reason(self):
        url = reverse("enrollments:reject", args=[self.application.pk])
        response = self.client.post(url, {"reason": "Does not meet criteria"})
        self.assertRedirects(
            response, reverse("enrollments:admin_detail", args=[self.application.pk])
        )
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, InternshipApplication.Status.REJECTED)
        self.assertEqual(self.application.review_notes, "Does not meet criteria")

    def test_review_action_moves_status(self):
        url = reverse("enrollments:review", args=[self.application.pk])
        response = self.client.post(url)
        self.assertRedirects(
            response, reverse("enrollments:admin_detail", args=[self.application.pk])
        )
        self.application.refresh_from_db()
        self.assertEqual(
            self.application.status, InternshipApplication.Status.UNDER_REVIEW
        )

    def test_waitlist_action_moves_status(self):
        url = reverse("enrollments:waitlist", args=[self.application.pk])
        response = self.client.post(url, {"reason": "Batch nearly full"})
        self.assertRedirects(
            response, reverse("enrollments:admin_detail", args=[self.application.pk])
        )
        self.application.refresh_from_db()
        self.assertEqual(
            self.application.status, InternshipApplication.Status.WAITLISTED
        )


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class ApplicationDocumentAccessTests(BaseEnrollmentTests):
    """Phase 14: application supporting documents are private media."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        super().setUp()
        self.application = InternshipApplication.objects.create(
            student=self.student,
            batch=self.batch,
            application_number=next_application_number(),
            statement="Attaching my resume.",
            supporting_document=SimpleUploadedFile(
                "resume.pdf", b"%PDF-1.4 resume", content_type="application/pdf"
            ),
        )
        self.url = reverse(
            "enrollments:application_document", args=[self.application.pk]
        )

    def test_owner_student_downloads_document(self):
        self.client.force_login(self.student.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")

    def test_other_student_gets_404(self):
        self.client.force_login(self.other.user)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_reviewer_admin_downloads_document(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_content_manager_gets_403(self):
        manager = make_user("enrcontentdoc", UserModel.Role.ACADEMIC_CONTENT_MANAGER)
        self.client.force_login(manager)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_anonymous_redirects_to_login(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={self.url}")

    def test_missing_file_404(self):
        self.application.supporting_document.delete(save=True)
        self.client.force_login(self.student.user)
        self.assertEqual(self.client.get(self.url).status_code, 404)
