"""Email verification for accounts provisioned by Super Administrators."""
import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import TeamEmailOTP, User
from accounts.services import (
    TEAM_EMAIL_OTP_MAX_ATTEMPTS,
    TEAM_EMAIL_OTP_RESEND_COOLDOWN_SECONDS,
    create_team_account,
    verify_team_email_otp,
)
from notifications.models import EmailDeliveryLog, Notification
from notifications.services import WorkflowEvent

UserModel = get_user_model()


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class TeamEmailOTPTests(TestCase):
    def setUp(self):
        self.admin = UserModel.objects.create_user(
            username="otp-super",
            email="otp-super@example.com",
            password="S3cure!TestPassw0rd",
            role=User.Role.SUPER_ADMINISTRATOR,
        )
        mail.outbox.clear()
        self.user, self.temporary_password = create_team_account(
            username="otp-admin",
            email="otp-admin@example.com",
            role=User.Role.ADMINISTRATOR,
            created_by=self.admin,
        )
        self.otp = TeamEmailOTP.objects.get(user=self.user)
        self.code = re.search(r"(?<!\d)\d{6}(?!\d)", mail.outbox[-1].body).group()
        self.verify_url = reverse("accounts:verify_team_email")

    def test_creation_emails_otp_and_keeps_only_hash(self):
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[0].to, ["otp-admin@example.com"])
        self.assertIn(self.temporary_password, mail.outbox[0].body)
        self.assertIn("first-time login", mail.outbox[0].body)
        self.assertEqual(mail.outbox[-1].to, ["otp-admin@example.com"])
        self.assertEqual(
            EmailDeliveryLog.objects.filter(
                event=WorkflowEvent.TEAM_ACCOUNT_OTP,
                status=EmailDeliveryLog.Status.SENT,
            ).count(),
            1,
        )
        self.assertNotEqual(self.otp.code_hash, self.code)
        self.assertNotIn(self.code, self.otp.code_hash)
        self.assertNotIn(self.temporary_password, mail.outbox[-1].body)
        account_notification = Notification.objects.get(
            event=WorkflowEvent.TEAM_ACCOUNT_CREATED, recipient=self.user
        )
        self.assertNotIn(self.temporary_password, account_notification.message)

    def test_unverified_team_account_cannot_log_in_until_otp_verified(self):
        client = Client()
        self.assertFalse(
            client.login(username="otp-admin", password=self.temporary_password)
        )

        response = client.post(
            self.verify_url,
            {"action": "verify", "email": self.user.email, "code": self.code},
        )

        self.assertRedirects(response, reverse("accounts:login"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_email_verified)
        self.assertTrue(
            client.login(username="otp-admin", password=self.temporary_password)
        )

    def test_verification_code_is_single_use(self):
        client = Client()
        client.post(
            self.verify_url,
            {"action": "verify", "email": self.user.email, "code": self.code},
        )
        response = client.post(
            self.verify_url,
            {"action": "verify", "email": self.user.email, "code": self.code},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "invalid, expired, or already used")

    def test_expired_code_is_rejected(self):
        self.otp.expires_at = timezone.now() - timedelta(seconds=1)
        self.otp.save(update_fields=["expires_at"])

        self.assertFalse(verify_team_email_otp(self.user.email, self.code))
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_email_verified)

    def test_invalid_code_attempts_are_limited(self):
        incorrect_code = "000000" if self.code != "000000" else "000001"
        for _ in range(TEAM_EMAIL_OTP_MAX_ATTEMPTS):
            self.assertFalse(
                verify_team_email_otp(self.user.email, incorrect_code)
            )

        self.otp.refresh_from_db()
        self.assertEqual(self.otp.attempts, TEAM_EMAIL_OTP_MAX_ATTEMPTS)
        self.assertIsNotNone(self.otp.used_at)
        self.assertFalse(verify_team_email_otp(self.user.email, self.code))

    def test_resend_creates_new_code_and_invalidates_old_code(self):
        self.otp.created_at = timezone.now() - timedelta(
            seconds=TEAM_EMAIL_OTP_RESEND_COOLDOWN_SECONDS + 1
        )
        self.otp.save(update_fields=["created_at"])
        response = self.client.post(
            self.verify_url,
            {"action": "resend", "email": self.user.email},
        )

        self.assertRedirects(response, self.verify_url)
        self.otp.refresh_from_db()
        self.assertIsNotNone(self.otp.used_at)
        new_otp = TeamEmailOTP.objects.filter(user=self.user).first()
        self.assertNotEqual(new_otp.pk, self.otp.pk)
        self.assertFalse(verify_team_email_otp(self.user.email, self.code))

    def test_resend_response_does_not_disclose_unknown_accounts(self):
        response = self.client.post(
            self.verify_url,
            {"action": "resend", "email": "unknown@example.com"},
            follow=True,
        )

        self.assertEqual(response.redirect_chain[0][0], self.verify_url)
        self.assertContains(
            response,
            "If this address has an eligible account",
        )
