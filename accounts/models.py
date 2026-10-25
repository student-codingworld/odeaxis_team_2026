"""Accounts app - custom user model, roles, authentication and team access."""
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    """CodeAxis user with role and workflow account status.

    The role determines the dashboard, navigation and server-side
    authorization. Account status drives authentication eligibility.
    """

    class Role(models.TextChoices):
        SUPER_ADMINISTRATOR = "SUPER_ADMINISTRATOR", "Super Administrator"
        ADMINISTRATOR = "ADMINISTRATOR", "Administrator"
        INTERNSHIP_OFFER_MANAGER = (
            "INTERNSHIP_OFFER_MANAGER",
            "Internship Offer Manager",
        )
        ACADEMIC_CONTENT_MANAGER = (
            "ACADEMIC_CONTENT_MANAGER",
            "Academic Content Manager",
        )
        REPORTING_AUDIT_VIEWER = "REPORTING_AUDIT_VIEWER", "Reporting & Audit Viewer"
        STUDENT = "STUDENT", "Student"
        AMBASSADOR = "AMBASSADOR", "Ambassador"
        AMBASSADOR_MANAGER = "AMBASSADOR_MANAGER", "Ambassador Manager"

    class AccountStatus(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        INACTIVE = "INACTIVE", "Inactive"
        SUSPENDED = "SUSPENDED", "Suspended"
        LOCKED = "LOCKED", "Locked"

    email = models.EmailField(unique=True)
    is_email_verified = models.BooleanField(default=True)
    role = models.CharField(max_length=40, choices=Role.choices)
    must_change_password = models.BooleanField(default=False)
    account_status = models.CharField(
        max_length=20,
        choices=AccountStatus.choices,
        default=AccountStatus.ACTIVE,
    )

    class Meta:
        verbose_name = "user"
        verbose_name_plural = "users"
        ordering = ["username"]

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"

    @property
    def is_authenticated_team_member(self) -> bool:
        return self.role not in (self.Role.STUDENT, self.Role.AMBASSADOR)

    def has_role(self, *roles: str) -> bool:
        return self.role in roles


class TeamEmailOTP(models.Model):
    """Hashed one-time verification codes for newly provisioned team accounts."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="email_verification_codes",
    )
    code_hash = models.CharField(max_length=128)
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "created_at"])]

    def __str__(self):
        return f"Email verification for {self.user_id} at {self.created_at:%Y-%m-%d %H:%M:%S}"


class LoginAttempt(models.Model):
    """Sign-in attempt trail that powers brute-force lockout (Phase 14).

    Stores only the attempted username, client IP and outcome.
    Passwords are never recorded.
    """

    username = models.CharField(max_length=150, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True, db_index=True)
    successful = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "login attempt"
        verbose_name_plural = "login attempts"
        indexes = [
            models.Index(fields=["username", "successful", "created_at"]),
            models.Index(fields=["ip_address", "successful", "created_at"]),
        ]

    def __str__(self):
        outcome = "success" if self.successful else "failure"
        return f"{self.username} ({outcome}) @ {self.created_at:%Y-%m-%d %H:%M:%S}"
