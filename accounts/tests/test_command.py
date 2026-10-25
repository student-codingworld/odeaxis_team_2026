"""Tests for the create_superadministrator management command."""
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from accounts.models import User

UserModel = get_user_model()


class CreateSuperAdministratorCommandTests(TestCase):
    def _run(self, answers, passwords):
        """Run the command feeding mocked prompts."""
        stdin_answers = iter(answers)
        password_iter = iter(passwords)
        with patch("builtins.input", side_effect=lambda *a: next(stdin_answers)), patch(
            "getpass.getpass", side_effect=lambda *a: next(password_iter)
        ):
            call_command("create_superadministrator", stdout=StringIO())

    def test_creates_first_super_administrator(self):
        self._run(
            answers=["root", "root@example.com", "Root", "Admin"],
            passwords=["Very$ecurePass1", "Very$ecurePass1"],
        )
        user = UserModel.objects.get(username="root")
        self.assertEqual(user.role, User.Role.SUPER_ADMINISTRATOR)
        self.assertEqual(user.account_status, User.AccountStatus.ACTIVE)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.check_password("Very$ecurePass1"))
        self.assertFalse(user.must_change_password)

    def test_refuses_when_superuser_exists(self):
        UserModel.objects.create_user(
            username="existing",
            email="existing@example.com",
            password="x",
            role=User.Role.SUPER_ADMINISTRATOR,
        )
        stdout = StringIO()
        with patch("builtins.input") as mock_input, patch("getpass.getpass") as mock_gp:
            call_command("create_superadministrator", stdout=stdout)
        mock_input.assert_not_called()
        mock_gp.assert_not_called()
        self.assertIn("already exists", stdout.getvalue())
        self.assertEqual(UserModel.objects.count(), 1)

    def test_rejects_mismatched_passwords_then_accepts(self):
        # First attempt: mismatch. Second: valid. First/last name are optional
        # prompts (empty answers).
        self._run(
            answers=["root2", "root2@example.com", "", ""],
            passwords=["Valid$Pass123", "different", "Valid$Pass123", "Valid$Pass123"],
        )
        user = UserModel.objects.get(username="root2")
        self.assertTrue(user.check_password("Valid$Pass123"))
