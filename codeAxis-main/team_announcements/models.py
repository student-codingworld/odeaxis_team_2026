"""Team greetings and announcements (internal communications module).

Centralized internal communication for festival greetings, birthdays,
work anniversaries, organizational announcements, recognition and custom
occasions. Occasion is free text so new categories never require schema
changes. Lifecycle status (DRAFT/SCHEDULED/ACTIVE/EXPIRED) is derived
on read from timezone-aware start/expiry windows once published.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from .utils import announcement_image_upload_to


class TeamAnnouncement(models.Model):
    class DisplayStyle(models.TextChoices):
        POPUP = "POPUP", "Dashboard popup"
        CARD = "CARD", "Dashboard card"
        BANNER = "BANNER", "Dashboard banner"

    class TargetingMode(models.TextChoices):
        ALL = "ALL", "All authorities"
        ROLES = "ROLES", "Specific roles"
        INDIVIDUALS = "INDIVIDUALS", "Individual authorities"
        ROLES_AND_INDIVIDUALS = (
            "ROLES_AND_INDIVIDUALS",
            "Roles and individuals",
        )

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SCHEDULED = "SCHEDULED", "Scheduled"
        ACTIVE = "ACTIVE", "Active"
        EXPIRED = "EXPIRED", "Expired"

    title = models.CharField(max_length=200)
    message = models.TextField()
    occasion = models.CharField(
        max_length=120,
        help_text="Free-text occasion or category (e.g. Diwali, Birthday, Custom).",
    )
    subtitle = models.CharField(max_length=300, blank=True)
    cta_text = models.CharField(max_length=80, blank=True)
    cta_url = models.URLField(max_length=500, blank=True)
    image = models.ImageField(
        upload_to=announcement_image_upload_to,
        blank=True,
        null=True,
    )
    display_style = models.CharField(
        max_length=20,
        choices=DisplayStyle.choices,
        default=DisplayStyle.POPUP,
    )
    targeting_mode = models.CharField(
        max_length=30,
        choices=TargetingMode.choices,
        default=TargetingMode.ALL,
    )
    # Role keys from accounts.User.Role — stored as a list of strings so
    # newly added roles are usable without schema changes.
    target_roles = models.JSONField(default=list, blank=True)
    target_users = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="targeted_team_announcements",
    )
    start_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    priority = models.PositiveSmallIntegerField(
        default=0,
        help_text="Higher values are displayed first among visible announcements.",
    )
    is_dismissible = models.BooleanField(default=True)
    internal_notes = models.TextField(
        blank=True,
        help_text="Administrative notes. Never shown to recipients.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-priority", "-start_at", "-created_at"]
        verbose_name = "team announcement"
        verbose_name_plural = "team announcements"
        indexes = [
            models.Index(fields=["status", "start_at", "expires_at"]),
            models.Index(fields=["display_style", "status"]),
            models.Index(fields=["-priority", "status"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(start_at__lte=models.F("expires_at")),
                name="team_announcement_window_ordered",
            ),
        ]

    def __str__(self):
        return f"{self.title} ({self.occasion})"

    @property
    def is_draft(self) -> bool:
        return self.status == self.Status.DRAFT

    @property
    def target_role_labels(self) -> list[str]:
        """Human labels for targeted role keys (dynamic from User.Role)."""
        from django.contrib.auth import get_user_model

        mapping = dict(get_user_model().Role.choices)
        return [mapping.get(key, key) for key in (self.target_roles or [])]

    @property
    def targeting_summary(self) -> str:
        if self.targeting_mode == self.TargetingMode.ALL:
            return "All authorities"
        parts = []
        if self.target_roles:
            parts.append(f"{len(self.target_roles)} role(s)")
        if self.pk and self.target_users.exists():
            parts.append(f"{self.target_users.count()} individual(s)")
        if not parts:
            return self.get_targeting_mode_display()
        return ", ".join(parts)

    def clean(self):
        super().clean()
        errors = {}
        if self.start_at and self.expires_at and self.start_at > self.expires_at:
            errors["expires_at"] = "Expiry must not be before publication start."
        if self.targeting_mode in (
            self.TargetingMode.ROLES,
            self.TargetingMode.ROLES_AND_INDIVIDUALS,
        ) and not (self.target_roles or []):
            errors["target_roles"] = "Select at least one role for role targeting."
        if errors:
            raise ValidationError(errors)


class AnnouncementRecipient(models.Model):
    """Per-recipient view/dismiss state for an announcement.

    Dismissal is individual: one user's dismissal never affects others.
    Rows are created on first dashboard view (or lazily when dismissing).
    """

    announcement = models.ForeignKey(
        TeamAnnouncement,
        on_delete=models.CASCADE,
        related_name="recipient_states",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="announcement_recipient_states",
    )
    dismissed_at = models.DateTimeField(null=True, blank=True)
    first_seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "announcement recipient state"
        verbose_name_plural = "announcement recipient states"
        constraints = [
            models.UniqueConstraint(
                fields=["announcement", "user"],
                name="unique_announcement_recipient",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "dismissed_at"]),
            models.Index(fields=["announcement", "dismissed_at"]),
        ]

    def __str__(self):
        state = "dismissed" if self.dismissed_at else "visible"
        return f"{self.announcement_id} -> {self.user_id} ({state})"

    @property
    def is_dismissed(self) -> bool:
        return self.dismissed_at is not None
