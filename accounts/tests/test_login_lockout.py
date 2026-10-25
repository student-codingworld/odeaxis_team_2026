"""Phase 14: brute-force login lockout tests.

Covers username lockout, IP lockout, window expiry, reset-on-success,
the generic-vs-lockout messaging split and that no password material is
ever stored.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog

from ..models import LoginAttempt
from ..security import LOCKOUT_MESSAGE, is_locked_out, record_attempt
from .test_auth import PASSWORD, make_user

UserModel = get_user_model()

LOCKOUT_URL = reverse("accounts:login")


@override_settings(LOGIN_MAX_ATTEMPTS=3, LOGIN_MAX_IP_ATTEMPTS=20)
class UsernameLockoutTests(TestCase):
    def _attempt(self, username, password):
        return self.client.post(
            LOCKOUT_URL, {"username": username, "password": password}
        )

    def test_locks_after_max_failures_even_with_correct_password(self):
        user = make_user("lockstu", UserModel.Role.STUDENT)
        for _ in range(3):
            self.assertEqual(self._attempt("lockstu", "wrong-password").status_code, 200)
        response = self._attempt("lockstu", PASSWORD)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, LOCKOUT_MESSAGE)
        self.assertIsNone(self.client.session.get("_auth_user_id"))
        self.assertNotContains(response, "Invalid username or password")

    def test_lockout_is_audited_with_denied_status(self):
        make_user("lockaudit", UserModel.Role.STUDENT)
        for _ in range(3):
            self._attempt("lockaudit", "wrong-password")
        self._attempt("lockaudit", PASSWORD)
        entry = (
            AuditLog.objects.filter(action="LOGIN_LOCKED")
            .order_by("-timestamp")
            .first()
        )
        self.assertIsNotNone(entry)
        self.assertEqual(entry.result_status, AuditLog.ResultStatus.DENIED)
        self.assertIn("lockaudit", entry.description)

    def test_blocked_attempts_do_not_extend_lockout_window(self):
        make_user("lockexpires", UserModel.Role.STUDENT)
        for _ in range(3):
            self._attempt("lockexpires", "wrong-password")

        blocked = self._attempt("lockexpires", PASSWORD)
        self.assertContains(blocked, LOCKOUT_MESSAGE)
        self.assertEqual(
            LoginAttempt.objects.filter(
                username="lockexpires", successful=False
            ).count(),
            3,
        )

        LoginAttempt.objects.filter(
            username="lockexpires", successful=False
        ).update(created_at=timezone.now() - timedelta(minutes=16))
        response = self._attempt("lockexpires", PASSWORD)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.client.session.get("_auth_user_id"), str(make_user_pk("lockexpires"))
        )

    def test_get_login_page_still_renders_when_locked(self):
        make_user("lockget", UserModel.Role.STUDENT)
        for _ in range(3):
            self._attempt("lockget", "wrong-password")
        response = self.client.get(LOCKOUT_URL)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, LOCKOUT_MESSAGE)

    def test_invalid_credentials_message_is_not_lockout_message(self):
        make_user("lockgeneric", UserModel.Role.STUDENT)
        response = self._attempt("lockgeneric", "wrong-password")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Invalid username or password")
        self.assertNotContains(response, LOCKOUT_MESSAGE)

    def test_successful_login_clears_failure_history(self):
        make_user("lockreset", UserModel.Role.STUDENT)
        self._attempt("lockreset", "wrong-password")
        self._attempt("lockreset", "wrong-password")
        self.assertEqual(self._attempt("lockreset", PASSWORD).status_code, 302)
        self.assertFalse(
            LoginAttempt.objects.filter(
                username="lockreset", successful=False
            ).exists()
        )
        # Fresh failures start counting from zero again.
        self._attempt("lockreset", "wrong-password")
        self._attempt("lockreset", "wrong-password")
        response = self._attempt("lockreset", PASSWORD)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.client.session.get("_auth_user_id"), str(make_user_pk("lockreset"))
        )


def make_user_pk(username):
    return UserModel.objects.get(username=username).pk


@override_settings(LOGIN_MAX_ATTEMPTS=5, LOGIN_MAX_IP_ATTEMPTS=2)
class IpLockoutTests(TestCase):
    def _attempt(self, username, password):
        return self.client.post(
            LOCKOUT_URL, {"username": username, "password": password}
        )

    def test_ip_locks_after_ip_threshold_across_usernames(self):
        make_user("spray1", UserModel.Role.STUDENT)
        make_user("spray2", UserModel.Role.STUDENT)
        make_user("spray3", UserModel.Role.STUDENT)
        self._attempt("spray1", "wrong-password")
        self._attempt("spray2", "wrong-password")
        response = self._attempt("spray3", PASSWORD)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, LOCKOUT_MESSAGE)
        self.assertIsNone(self.client.session.get("_auth_user_id"))

    def test_ip_lockout_does_not_store_passwords(self):
        make_user("spraysafe", UserModel.Role.STUDENT)
        self._attempt("spraysafe", "S3cret!Probe1")
        for attempt in LoginAttempt.objects.all():
            fields = [f.name for f in LoginAttempt._meta.get_fields()]
            self.assertNotIn("password", fields)
            self.assertNotIn("S3cret!Probe1", str(attempt.__dict__.values()))


class LockoutWindowTests(TestCase):
    def test_expired_failures_do_not_lock(self):
        record_attempt("ageduser", "198.51.100.7", successful=False)
        LoginAttempt.objects.filter(username="ageduser").update(
            created_at=timezone.now() - timedelta(minutes=45)
        )
        self.assertFalse(is_locked_out("ageduser", None))

    def test_recent_failures_lock(self):
        record_attempt("freshuser", "198.51.100.8", successful=False)
        record_attempt("freshuser", "198.51.100.8", successful=False)
        with override_settings(LOGIN_MAX_ATTEMPTS=2):
            self.assertTrue(is_locked_out("freshuser", None))

    def test_prune_drops_rows_outside_window(self):
        record_attempt("pruneuser", None, successful=False)
        LoginAttempt.objects.filter(username="pruneuser").update(
            created_at=timezone.now() - timedelta(hours=3)
        )
        record_attempt("pruneuser2", None, successful=False)
        self.assertFalse(
            LoginAttempt.objects.filter(username="pruneuser").exists()
        )
        self.assertTrue(
            LoginAttempt.objects.filter(username="pruneuser2").exists()
        )
