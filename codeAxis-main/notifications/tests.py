"""Phase 11: central email service with HTML layouts, attachments, delivery
logging, failure handling, retry, notifications and no workflow corruption."""
import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from campaigns.tests import make_batch, make_campaign, make_program, make_user
from certificates.services import issue_certificate, reissue_certificate, revoke_certificate
from certificates.tests import make_certificate_template, make_certifiable_enrollment
from enrollments.models import Enrollment
from notifications.models import EmailDeliveryLog, EmailTemplate, Notification
from notifications.services import (
    WorkflowEvent,
    emit_workflow_event,
    mark_all_read,
    mark_notification_read,
    notifications_for,
    retry_email_delivery,
    render_placeholders,
    unread_count,
)
from projects.tests import make_student

UserModel = get_user_model()

MEDIA_ROOT = tempfile.mkdtemp(prefix="codeaxis-p11-media-")


class PlaceholderRenderingTests(TestCase):
    def test_known_tokens_replaced(self):
        result = render_placeholders(
            "Hello {{ student_name }} - {{program_name}}", {"student_name": "Ada", "program_name": "CSE"}
        )
        self.assertEqual(result, "Hello Ada - CSE")

    def test_unknown_tokens_become_blank(self):
        result = render_placeholders("Hi {{missing}}!", {})
        self.assertEqual(result, "Hi !")

    def test_empty_text(self):
        self.assertEqual(render_placeholders("", {}), "")
        self.assertEqual(render_placeholders(None, {}), "")


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class EmailServiceTests(TestCase):
    def setUp(self):
        self.user = make_user("p11user", UserModel.Role.STUDENT)
        self.recipient = self.user.email

    def test_event_creation_without_template(self):
        EmailTemplate.objects.filter(
            event=WorkflowEvent.REGISTRATION_RECEIVED
        ).delete()
        ok = emit_workflow_event(
            WorkflowEvent.REGISTRATION_RECEIVED,
            recipient=self.recipient,
            subject="Registration received",
            message="Thanks for registering.",
            notification_recipient=self.user,
        )
        self.assertTrue(ok)
        log = EmailDeliveryLog.objects.get(event=WorkflowEvent.REGISTRATION_RECEIVED)
        self.assertEqual(log.status, EmailDeliveryLog.Status.SENT)
        self.assertEqual(log.attempts, 1)
        self.assertIsNotNone(log.sent_at)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Registration received", mail.outbox[0].subject)
        self.assertIn("Thanks for registering.", mail.outbox[0].body)
        notification = Notification.objects.get(recipient=self.user)
        self.assertEqual(notification.event, WorkflowEvent.REGISTRATION_RECEIVED)
        self.assertFalse(notification.is_read)

    def test_registration_received_uses_branded_responsive_template(self):
        ok = emit_workflow_event(
            WorkflowEvent.REGISTRATION_RECEIVED,
            recipient=self.recipient,
            subject="Registration received",
            message="Original plain-text message.",
            context={"student_name": "Ada"},
        )

        self.assertTrue(ok)
        message = mail.outbox[0]
        self.assertEqual(message.subject, "[CodeAxis] Registration received")
        self.assertIn("Hello Ada,", message.body)
        self.assertIn("We have received your CodeAxis registration.", message.body)
        self.assertIn("pending administrator activation.", message.body)
        html_parts = [part for part in message.alternatives if part[1] == "text/html"]
        self.assertEqual(len(html_parts), 1)
        html_body = html_parts[0][0]
        self.assertIn("Registration received", html_body)
        self.assertIn("Hello Ada,", html_body)
        self.assertIn("Application", html_body)
        self.assertIn("Received", html_body)
        self.assertIn("Account Status", html_body)
        self.assertIn("Pending Administrator Review", html_body)
        self.assertIn("Team CodeAxis", html_body)
        self.assertIn("images/branding/image.png", html_body)
        self.assertIn("@media only screen and (max-width: 600px)", html_body)

    def test_email_rendering_with_template(self):
        EmailTemplate.objects.create(
            event=WorkflowEvent.STUDENT_ACTIVATED,
            name="Welcome",
            subject="Welcome {{student_name}}",
            html_body="<p>Hello {{student_name}}, enrollment {{enrollment_number}}.</p>",
            text_body="Hello {{student_name}}, enrollment {{enrollment_number}}.",
            is_active=True,
        )
        ok = emit_workflow_event(
            WorkflowEvent.STUDENT_ACTIVATED,
            recipient=self.recipient,
            subject="ignored",
            message="ignored",
            context={"student_name": "Ada", "enrollment_number": "ENR-1"},
        )
        self.assertTrue(ok)
        log = EmailDeliveryLog.objects.get(event=WorkflowEvent.STUDENT_ACTIVATED)
        self.assertEqual(log.status, EmailDeliveryLog.Status.SENT)
        self.assertEqual(log.subject, "Welcome Ada")
        self.assertIsNotNone(log.email_template)
        message = mail.outbox[0]
        self.assertEqual(message.subject, "Welcome Ada")
        # HTML alternative is present and branded.
        html_parts = [p for p in message.alternatives if p[1] == "text/html"]
        self.assertEqual(len(html_parts), 1)
        self.assertIn("CodeAxis", html_parts[0][0])
        self.assertIn("Hello Ada, enrollment ENR-1.", html_parts[0][0])
        self.assertIn("Hello Ada, enrollment ENR-1.", message.body)

    def test_only_one_active_template_per_event(self):
        EmailTemplate.objects.create(
            event=WorkflowEvent.PAYMENT_VERIFIED, name="A", subject="A", html_body="<p>A</p>", is_active=True
        )
        with self.assertRaises(Exception):
            EmailTemplate.objects.create(
                event=WorkflowEvent.PAYMENT_VERIFIED, name="B", subject="B", html_body="<p>B</p>", is_active=True
            )

    def test_inactive_template_falls_back_to_plain(self):
        EmailTemplate.objects.create(
            event=WorkflowEvent.PAYMENT_VERIFIED, name="A", subject="A", html_body="<p>A</p>", is_active=False
        )
        emit_workflow_event(
            WorkflowEvent.PAYMENT_VERIFIED,
            recipient=self.recipient,
            subject="Payment verified",
            message="Your payment is verified.",
        )
        message = mail.outbox[0]
        self.assertEqual(message.subject, "[CodeAxis] Payment verified")
        self.assertFalse(getattr(message, "alternatives", []))
        log = EmailDeliveryLog.objects.get(event=WorkflowEvent.PAYMENT_VERIFIED)
        self.assertIsNone(log.email_template)

    def test_failure_handling(self):
        with self.settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
            # Force a failure by monkeypatching EmailMessage.send
            from django.core import mail as mail_module

            original = mail_module.EmailMessage.send
            mail_module.EmailMessage.send = classmethod(
                lambda cls, *a, **k: (_ for _ in ()).throw(OSError("boom"))
            )
            try:
                ok = emit_workflow_event(
                    WorkflowEvent.PAYMENT_REJECTED,
                    recipient=self.recipient,
                    subject="Payment rejected",
                    message="Sorry.",
                )
            finally:
                mail_module.EmailMessage.send = original
        self.assertFalse(ok)
        log = EmailDeliveryLog.objects.get(event=WorkflowEvent.PAYMENT_REJECTED)
        self.assertEqual(log.status, EmailDeliveryLog.Status.FAILED)
        self.assertIn("boom", log.last_error)
        self.assertEqual(log.attempts, 1)
        self.assertIsNone(log.sent_at)

    def test_no_workflow_corruption_after_email_failure(self):
        """The workflow object must still be created when email fails."""
        from django.core import mail as mail_module

        original = mail_module.EmailMessage.send
        original_multi = mail_module.EmailMultiAlternatives.send
        mail_module.EmailMessage.send = classmethod(
            lambda cls, *a, **k: (_ for _ in ()).throw(OSError("down"))
        )
        mail_module.EmailMultiAlternatives.send = classmethod(
            lambda cls, *a, **k: (_ for _ in ()).throw(OSError("down"))
        )
        try:
            ok = emit_workflow_event(
                WorkflowEvent.PAYMENT_INSTRUCTIONS,
                recipient=self.recipient,
                subject="Payment instructions",
                message="Pay now.",
            )
        finally:
            mail_module.EmailMessage.send = original
            mail_module.EmailMultiAlternatives.send = original_multi
        self.assertFalse(ok)
        # No exception was raised; a FAILED log row exists for retry.
        self.assertTrue(
            EmailDeliveryLog.objects.filter(
                event=WorkflowEvent.PAYMENT_INSTRUCTIONS,
                status=EmailDeliveryLog.Status.FAILED,
            ).exists()
        )

    def test_retry_failed_delivery(self):
        from django.core import mail as mail_module

        original = mail_module.EmailMessage.send
        mail_module.EmailMessage.send = classmethod(
            lambda cls, *a, **k: (_ for _ in ()).throw(OSError("down"))
        )
        try:
            emit_workflow_event(
                WorkflowEvent.PAYMENT_VERIFIED,
                recipient=self.recipient,
                subject="Payment verified",
                message="Verified.",
            )
        finally:
            mail_module.EmailMessage.send = original
        log = EmailDeliveryLog.objects.get(event=WorkflowEvent.PAYMENT_VERIFIED)
        self.assertEqual(log.status, EmailDeliveryLog.Status.FAILED)
        admin = make_user("p11admin", UserModel.Role.ADMINISTRATOR)
        success = retry_email_delivery(log, actor=admin)
        self.assertTrue(success)
        log.refresh_from_db()
        self.assertEqual(log.status, EmailDeliveryLog.Status.SENT)
        self.assertEqual(log.attempts, 2)
        self.assertIsNotNone(log.sent_at)
        self.assertTrue(
            AuditLog.objects.filter(action="EMAIL_DELIVERY_RETRIED").exists()
        )
        # The re-sent email used the original subject.
        self.assertTrue(
            any("Payment verified" in m.subject for m in mail.outbox)
        )

    def test_retry_of_successful_delivery_still_sends(self):
        emit_workflow_event(
            WorkflowEvent.PROJECT_APPROVED,
            recipient=self.recipient,
            subject="Project approved",
            message="Approved.",
        )
        log = EmailDeliveryLog.objects.get(event=WorkflowEvent.PROJECT_APPROVED)
        admin = make_user("p11admin2", UserModel.Role.ADMINISTRATOR)
        success = retry_email_delivery(log, actor=admin)
        self.assertTrue(success)
        log.refresh_from_db()
        self.assertEqual(log.attempts, 2)

    def test_empty_recipient_skipped(self):
        ok = emit_workflow_event(
            WorkflowEvent.REGISTRATION_RECEIVED,
            recipient="",
            subject="x",
            message="y",
        )
        self.assertFalse(ok)
        self.assertEqual(EmailDeliveryLog.objects.count(), 0)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class CertificateAttachmentTests(TestCase):
    """Certificate-issued emails carry the PDF, JPG and QR attachments."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.campaign = make_campaign(is_published=True)
        self.program = make_program()
        self.batch = make_batch(self.campaign, self.program)
        self.admin = make_user("p11admin", UserModel.Role.ADMINISTRATOR)
        self.student = make_student("p11student", "Pat Attach", branch=self.program.branch)
        self.enrollment = make_certifiable_enrollment(
            self.student, self.batch, admin=self.admin
        )
        self.template = make_certificate_template()

    def test_issue_email_has_pdf_jpg_qr_attachments(self):
        certificate = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        log = EmailDeliveryLog.objects.get(event=WorkflowEvent.CERTIFICATE_ISSUED)
        self.assertEqual(log.status, EmailDeliveryLog.Status.SENT)
        self.assertIn(".pdf", log.attachment_names)
        self.assertIn(".jpg", log.attachment_names)
        self.assertIn("-qr.png", log.attachment_names)
        message = mail.outbox[-1]
        attachment_names = [a[0] for a in message.attachments]
        self.assertTrue(any(n.endswith(".pdf") for n in attachment_names))
        self.assertTrue(any(n.endswith(".jpg") for n in attachment_names))
        self.assertTrue(any(n.endswith("-qr.png") for n in attachment_names))
        # PDF bytes are real PDF content.
        pdf_attachment = next(a for a in message.attachments if a[0].endswith(".pdf"))
        self.assertTrue(pdf_attachment[1].startswith(b"%PDF"))
        # In-app notification was created.
        self.assertTrue(
            Notification.objects.filter(
                event=WorkflowEvent.CERTIFICATE_ISSUED, recipient=self.student.user
            ).exists()
        )

    def test_revoke_email_has_notification(self):
        certificate = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        revoke_certificate(certificate, reason="Error.", actor=self.admin)
        self.assertTrue(
            Notification.objects.filter(
                event=WorkflowEvent.CERTIFICATE_REVOKED, recipient=self.student.user
            ).exists()
        )
        log = EmailDeliveryLog.objects.get(event=WorkflowEvent.CERTIFICATE_REVOKED)
        self.assertEqual(log.status, EmailDeliveryLog.Status.SENT)

    def test_reissue_uses_correct_event(self):
        old = issue_certificate(
            self.enrollment, template=self.template, actor=self.admin
        )
        mail.outbox.clear()
        new = reissue_certificate(old, actor=self.admin)
        # CERTIFICATE_ISSUED (from inner issue) then CERTIFICATE_REISSUED.
        events = list(
            EmailDeliveryLog.objects.filter(
                event__in=[WorkflowEvent.CERTIFICATE_ISSUED, WorkflowEvent.CERTIFICATE_REISSUED]
            ).values_list("event", flat=True)
        )
        self.assertIn(WorkflowEvent.CERTIFICATE_REISSUED, events)
        subjects = [m.subject for m in mail.outbox]
        self.assertTrue(any("reissued" in s.lower() for s in subjects))


class NotificationPermissionTests(TestCase):
    def setUp(self):
        self.user = make_user("p11notif", UserModel.Role.STUDENT)
        self.other = make_user("p11other", UserModel.Role.STUDENT)
        self.admin = make_user("p11adm", UserModel.Role.ADMINISTRATOR)

    def test_my_notifications_shows_own_only(self):
        Notification.objects.create(
            recipient=self.user, event="X", title="Yours", message="m"
        )
        Notification.objects.create(
            recipient=self.other, event="X", title="Theirs", message="m"
        )
        self.client.force_login(self.user)
        response = self.client.get(reverse("notifications:my_notifications"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Yours")
        self.assertNotContains(response, "Theirs")

    def test_role_wide_notification_visible(self):
        Notification.objects.create(
            recipient_role=UserModel.Role.ADMINISTRATOR,
            event="X",
            title="All admins",
            message="m",
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse("notifications:my_notifications"))
        self.assertContains(response, "All admins")
        # A student should not see the admin-role notification.
        self.client.force_login(self.user)
        response = self.client.get(reverse("notifications:my_notifications"))
        self.assertNotContains(response, "All admins")

    def test_mark_read_ownership(self):
        notification = Notification.objects.create(
            recipient=self.other, event="X", title="T", message="m"
        )
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("notifications:mark_read", args=[notification.pk]), follow=True
        )
        notification.refresh_from_db()
        self.assertFalse(notification.is_read)
        self.assertContains(response, "only mark your own")

    def test_mark_all_read(self):
        for i in range(3):
            Notification.objects.create(
                recipient=self.user, event="X", title=f"T{i}", message="m"
            )
        self.client.force_login(self.user)
        self.client.post(reverse("notifications:mark_all_read"))
        self.assertEqual(unread_count(self.user), 0)

    def test_delivery_panel_permissions(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("notifications:delivery_list"))
        self.assertEqual(response.status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.get(reverse("notifications:delivery_list"))
        self.assertEqual(response.status_code, 200)

    def test_delivery_retry_permissions(self):
        log = EmailDeliveryLog.objects.create(
            event="X", recipient="a@b.c", subject="s", status=EmailDeliveryLog.Status.FAILED
        )
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("notifications:delivery_retry", args=[log.pk])
        )
        self.assertEqual(response.status_code, 403)

    def test_my_notifications_search_filters(self):
        Notification.objects.create(
            recipient=self.user,
            event="X",
            title="Project deadline",
            message="Submit your report soon",
        )
        Notification.objects.create(
            recipient=self.user,
            event="X",
            title="Payment receipt",
            message="Your payment was verified",
        )
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("notifications:my_notifications"), {"q": "deadline"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="id_notification_q"')
        self.assertContains(response, "Project deadline")
        self.assertNotContains(response, "Payment receipt")




class WorkflowEventConstantTests(TestCase):
    def test_all_spec_events_present(self):
        expected = [
            "REGISTRATION_RECEIVED",
            "STUDENT_ACTIVATED",
            "REGISTRATION_REJECTED",
            "ENROLLMENT_CONFIRMED",
            "PROJECT_ALLOCATED",
            "PROJECT_DEADLINE_CHANGED",
            "PROJECT_SUBMISSION_RECEIVED",
            "RESUBMISSION_RECEIVED",
            "REVISION_REQUESTED",
            "PROJECT_APPROVED",
            "PROJECT_REJECTED",
            "EXAMINATION_ASSIGNED",
            "EXAMINATION_RESULT",
            "PAYMENT_INSTRUCTIONS",
            "PAYMENT_PROOF_RECEIVED",
            "PAYMENT_VERIFIED",
            "PAYMENT_REJECTED",
            "CERTIFICATE_ISSUED",
            "CERTIFICATE_REVOKED",
            "CERTIFICATE_REISSUED",
            "TEAM_ACCOUNT_CREATED",
            "TEAM_ACCOUNT_OTP",
            "PASSWORD_RESET",
        ]
        for name in expected:
            self.assertTrue(hasattr(WorkflowEvent, name), name)
            self.assertEqual(getattr(WorkflowEvent, name), name)


class AccountWorkflowEmailTests(TestCase):
    def setUp(self):
        self.admin = make_user("p11super", UserModel.Role.SUPER_ADMINISTRATOR)

    def test_team_account_created_emits_email_and_notification(self):
        from accounts.services import create_team_account

        user, temp_pw = create_team_account(
            username="newstaff",
            email="newstaff@example.com",
            role=UserModel.Role.ADMINISTRATOR,
            created_by=self.admin,
        )
        log = EmailDeliveryLog.objects.get(event=WorkflowEvent.TEAM_ACCOUNT_CREATED)
        self.assertEqual(log.status, EmailDeliveryLog.Status.SENT)
        self.assertEqual(log.recipient, "newstaff@example.com")
        self.assertTrue(
            Notification.objects.filter(
                event=WorkflowEvent.TEAM_ACCOUNT_CREATED, recipient=user
            ).exists()
        )
        # Provisioning credentials are emailed, but not persisted in the
        # in-app notification.
        self.assertIn(temp_pw, mail.outbox[0].body)
        notification = Notification.objects.get(
            event=WorkflowEvent.TEAM_ACCOUNT_CREATED, recipient=user
        )
        self.assertNotIn(temp_pw, notification.message)

    def test_active_account_template_cannot_omit_temporary_password(self):
        from accounts.services import create_team_account

        EmailTemplate.objects.create(
            event=WorkflowEvent.TEAM_ACCOUNT_CREATED,
            name="Custom team setup",
            subject="Welcome {{username}}",
            html_body="<p>Your account is ready.</p>",
            text_body="Your account is ready.",
        )
        mail.outbox.clear()
        _user, temp_pw = create_team_account(
            username="templatedstaff",
            email="templatedstaff@example.com",
            role=UserModel.Role.ADMINISTRATOR,
            created_by=self.admin,
        )

        account_email = mail.outbox[0]
        self.assertIn(temp_pw, account_email.body)
        self.assertIn(temp_pw, account_email.alternatives[0][0])

    def test_password_reset_emits_email(self):
        from accounts.services import reset_user_password

        target = make_user("p11reset", UserModel.Role.ADMINISTRATOR)
        mail.outbox.clear()
        temp_pw = reset_user_password(target, actor=self.admin)
        log = EmailDeliveryLog.objects.get(event=WorkflowEvent.PASSWORD_RESET)
        self.assertEqual(log.status, EmailDeliveryLog.Status.SENT)
        self.assertNotIn(temp_pw, mail.outbox[-1].body)


class ResubmissionAndDeadlineEventsTests(TestCase):
    """RESUBMISSION_RECEIVED and PROJECT_DEADLINE_CHANGED fire correctly."""

    def setUp(self):
        from projects.tests import approve_template, make_category, make_template

        self.campaign = make_campaign(is_published=True)
        self.program = make_program()
        self.batch = make_batch(self.campaign, self.program)
        self.admin = make_user("p11proj", UserModel.Role.ADMINISTRATOR)
        self.student = make_student("p11projstu", "Riley Resub", branch=self.program.branch)
        self.enrollment = make_certifiable_enrollment(
            self.student, self.batch, admin=self.admin
        )
        # make_certifiable_enrollment already created an APPROVED allocation
        # for the exam path; we need a fresh ASSIGNED allocation for submissions.
        from projects.models import ProjectAllocation, ProjectTemplate

        from django.utils import timezone as tz
        from datetime import timedelta as td

        project = approve_template(
            make_template(self.program, self.program.branch, make_category("P11 Sub Cat"))
        )
        self.allocation = ProjectAllocation.objects.create(
            enrollment=self.enrollment,
            project_template=project,
            selected_difficulty="MEDIUM",
            start_date=tz.now(),
            due_date=tz.now() + td(days=7),
            status=ProjectAllocation.Status.ASSIGNED,
        )

    def _make_submission(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from projects.models import ProjectSubmission
        from projects.services import submit_project_submission

        upload = SimpleUploadedFile("sub.pdf", b"%PDF-1.4 x", content_type="application/pdf")
        return submit_project_submission(self.allocation, submission_file=upload)

    def test_first_submission_is_not_resubmission_event(self):
        self._make_submission()
        self.assertFalse(
            EmailDeliveryLog.objects.filter(
                event=WorkflowEvent.RESUBMISSION_RECEIVED
            ).exists()
        )
        self.assertTrue(
            EmailDeliveryLog.objects.filter(
                event=WorkflowEvent.PROJECT_SUBMISSION_RECEIVED
            ).exists()
        )

    def test_second_submission_fires_resubmission_event(self):
        from projects.services import request_revision

        first = self._make_submission()
        request_revision(
            first,
            actor=self.admin,
            feedback="Please improve.",
            revision_deadline=timezone.now() + timedelta(days=3),
        )
        mail.outbox.clear()
        from django.core.files.uploadedfile import SimpleUploadedFile

        from projects.services import submit_project_submission

        upload = SimpleUploadedFile("sub2.pdf", b"%PDF-1.4 y", content_type="application/pdf")
        submit_project_submission(self.allocation, submission_file=upload)
        self.assertTrue(
            EmailDeliveryLog.objects.filter(
                event=WorkflowEvent.RESUBMISSION_RECEIVED
            ).exists()
        )

    def test_revision_fires_deadline_changed_event(self):
        from projects.services import request_revision

        first = self._make_submission()
        deadline = timezone.now() + timedelta(days=5)
        mail.outbox.clear()
        request_revision(
            first, actor=self.admin, feedback="Fix it.", revision_deadline=deadline
        )
        self.assertTrue(
            EmailDeliveryLog.objects.filter(
                event=WorkflowEvent.PROJECT_DEADLINE_CHANGED
            ).exists()
        )
