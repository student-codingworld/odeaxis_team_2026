"""Create the first Super Administrator interactively.

No credentials are hard-coded anywhere: the password is prompted securely
with getpass and validated before the account is created. Run:

    python manage.py create_superadministrator
"""
import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User

UserModel = get_user_model()


class Command(BaseCommand):
    help = "Interactively create a Super Administrator account (first-run setup)."

    def add_arguments(self, parser):
        parser.add_argument("--username", help="Username (prompted if omitted).")
        parser.add_argument("--email", help="Email address (prompted if omitted).")
        parser.add_argument("--first-name", help="First name.")
        parser.add_argument("--last-name", help="Last name.")

    def handle(self, *args, **options):
        if UserModel.objects.filter(role=User.Role.SUPER_ADMINISTRATOR).exists():
            self.stdout.write(
                self.style.WARNING(
                    "A Super Administrator already exists. Creating additional "
                    "super administrators is done from the team management UI."
                )
            )
            return

        username = options.get("username") or self._prompt("Username")
        email = options.get("email") or self._prompt("Email")
        first_name = options.get("first_name") or self._prompt("First name", optional=True)
        last_name = options.get("last_name") or self._prompt("Last name", optional=True)

        if UserModel.objects.filter(username=username).exists():
            raise CommandError(f"Username '{username}' is already taken.")
        if UserModel.objects.filter(email=email).exists():
            raise CommandError(f"Email '{email}' is already registered.")

        password = self._prompt_password()

        user = UserModel.objects.create_superuser(
            username=username,
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name,
        )
        user.role = User.Role.SUPER_ADMINISTRATOR
        user.account_status = User.AccountStatus.ACTIVE
        user.must_change_password = False
        user.save(update_fields=["role", "account_status", "must_change_password"])

        self.stdout.write(
            self.style.SUCCESS(
                f"Super Administrator '{user.username}' created successfully."
            )
        )

    def _prompt(self, label: str, optional: bool = False) -> str:
        while True:
            value = input(f"{label}: ").strip()
            if value or optional:
                return value
            self.stdout.write(self.style.ERROR(f"{label} is required."))

    def _prompt_password(self) -> str:
        while True:
            password = getpass.getpass("Password: ")
            password_confirm = getpass.getpass("Password (again): ")
            if password != password_confirm:
                self.stdout.write(self.style.ERROR("Passwords do not match. Try again."))
                continue
            try:
                validate_password(password)
            except ValidationError as exc:
                for message in exc.messages:
                    self.stdout.write(self.style.ERROR(f"  - {message}"))
                continue
            return password
