"""Notification, EmailTemplate and EmailDeliveryLog models (spec section 17).

Email failures never corrupt workflow state - the central service logs every
attempt and administrators can retry from the delivery panel.
"""
from django.conf import settings
from django.db import models


class EmailTemplate(models.Model):
    """Managed HTML/plain-text email template for a workflow event.

    Only one template may be ACTIVE per event; the central service renders
    the active template when available and falls back to the caller-supplied
    plain-text subject/message when no active template exists.
    """

    EVENT_CHOICES = [
        ("REGISTRATION_RECEIVED", "Registration received"),
        ("STUDENT_ACTIVATED", "Student activated"),
        ("REGISTRATION_REJECTED", "Registration rejected"),
        ("ENROLLMENT_CONFIRMED", "Enrollment confirmed"),
        ("PROJECT_ALLOCATED", "Project allocated"),
        ("PROJECT_DEADLINE_CHANGED", "Project deadline changed"),
        ("PROJECT_SUBMISSION_RECEIVED", "Project submission received"),
        ("RESUBMISSION_RECEIVED", "Resubmission received"),
        ("REVISION_REQUESTED", "Revision requested"),
        ("PROJECT_APPROVED", "Project approved"),
        ("PROJECT_REJECTED", "Project rejected"),
        ("EXAMINATION_ASSIGNED", "Examination assigned"),
        ("EXAMINATION_RESULT", "Examination result"),
        ("PAYMENT_INSTRUCTIONS", "Payment instructions"),
        ("PAYMENT_PROOF_RECEIVED", "Payment proof received"),
        ("PAYMENT_VERIFIED", "Payment verified"),
        ("PAYMENT_REJECTED", "Payment rejected"),
        ("CERTIFICATION_PAYMENT", "Certification payment request"),
        ("CERTIFICATE_ISSUED", "Certificate issued"),
        ("CERTIFICATE_REVOKED", "Certificate revoked"),
        ("CERTIFICATE_REISSUED", "Certificate reissued"),
        ("TEAM_ACCOUNT_CREATED", "Team account created"),
        ("TEAM_ACCOUNT_OTP", "Team account email verification code"),
        ("PASSWORD_RESET", "Password reset"),
        ("AMBASSADOR_APPLICATION_RECEIVED", "Ambassador application received"),
        ("AMBASSADOR_APPLICATION_ACTIVATED", "Ambassador application activated"),
        ("AMBASSADOR_APPLICATION_REJECTED", "Ambassador application rejected"),
        ("AMBASSADOR_STATUS_CHANGED", "Ambassador status changed"),
        ("AMBASSADOR_REFERRAL_RECORDED", "Ambassador referral recorded"),
        ("AMBASSADOR_REWARD_CREDITED", "Ambassador reward credited"),
        ("AMBASSADOR_MILESTONE_BONUS_CREDITED", "Ambassador milestone bonus credited"),
        ("AMBASSADOR_CERTIFICATE_ELIGIBLE", "Ambassador certificate eligible"),
        ("AMBASSADOR_CERTIFICATE_ISSUED", "Ambassador certificate issued"),
        ("AMBASSADOR_TIER_UPGRADED", "Ambassador reward tier upgraded"),
        ("AMBASSADOR_MANUAL_ADJUSTMENT", "Ambassador manual adjustment"),
        ("AMBASSADOR_WITHDRAWAL_REQUESTED", "Ambassador withdrawal requested"),
        ("AMBASSADOR_WITHDRAWAL_STATUS_CHANGED", "Ambassador withdrawal status changed"),
        ("AMBASSADOR_WITHDRAWAL_PAID", "Ambassador withdrawal paid"),
        ("AMBASSADOR_PROGRAM_PAUSED", "Ambassador program paused"),
        ("AMBASSADOR_PROGRAM_ACTIVATED", "Ambassador program activated"),
    ]

    event = models.CharField(max_length=64, choices=EVENT_CHOICES)
    name = models.CharField(max_length=120)
    subject = models.CharField(max_length=200)
    html_body = models.TextField(
        help_text="HTML body. Use {{variable}} placeholders; rendered inside the CodeAxis email layout."
    )
    text_body = models.TextField(
        blank=True,
        help_text="Plain-text fallback. Leave blank to derive from the HTML body.",
    )
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["event", "name"]
        verbose_name = "email template"
        verbose_name_plural = "email templates"
        constraints = [
            models.UniqueConstraint(
                condition=models.Q(is_active=True),
                fields=["event"],
                name="unique_active_template_per_event",
            )
        ]

    def __str__(self):
        return f"{self.get_event_display()} - {self.name}"


class Notification(models.Model):
    """In-app notification for a user or an entire role.

    A personal notification sets ``recipient``. A role-wide notification sets
    ``recipient_role`` only and is visible to every user holding that role.
    """

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
    )
    recipient_role = models.CharField(max_length=40, blank=True)
    event = models.CharField(max_length=64)
    title = models.CharField(max_length=200)
    message = models.TextField()
    link = models.CharField(max_length=300, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "notification"
        verbose_name_plural = "notifications"
        indexes = [
            models.Index(fields=["recipient", "is_read"]),
            models.Index(fields=["recipient_role", "is_read"]),
        ]

    def __str__(self):
        target = self.recipient or self.recipient_role or "anonymous"
        return f"{self.event} -> {target}"

    @property
    def target_display(self) -> str:
        if self.recipient:
            return self.recipient.email
        return self.recipient_role or "—"


class EmailDeliveryLog(models.Model):
    """One row per workflow email attempt. Administrators can retry failures."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SENT = "SENT", "Sent"
        FAILED = "FAILED", "Failed"
        RETRYING = "RETRYING", "Retrying"

    class SendingMethod(models.TextChoices):
        AUTOMATIC = "AUTOMATIC", "Automatic"
        MANUAL = "MANUAL", "Manual"

    event = models.CharField(max_length=64)
    recipient = models.EmailField()
    subject = models.CharField(max_length=255)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PENDING
    )
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.TextField(blank=True)
    attachment_names = models.CharField(max_length=500, blank=True)
    enrollment = models.ForeignKey(
        "enrollments.Enrollment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="email_delivery_logs",
        help_text="Enrollment this delivery belongs to (certification payment notifications).",
    )
    sending_method = models.CharField(
        max_length=12,
        choices=SendingMethod.choices,
        default=SendingMethod.AUTOMATIC,
    )
    initiated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text="Administrator who manually sent this notification.",
    )
    email_template = models.ForeignKey(
        EmailTemplate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="delivery_logs",
    )
    notification = models.ForeignKey(
        Notification,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="delivery_logs",
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "email delivery log"
        verbose_name_plural = "email delivery logs"
        indexes = [
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["event", "status"]),
            models.Index(fields=["event", "enrollment"]),
        ]

    def __str__(self):
        return f"{self.event} -> {self.recipient} ({self.status})"
