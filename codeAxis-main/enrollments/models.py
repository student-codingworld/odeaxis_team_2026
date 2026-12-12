"""Internship applications and enrollments (spec section 10).

``student`` is the StudentProfile (the student's domain record). Partial
unique constraints enforce "one open application per batch" and "no
duplicate active enrollment per batch" at the database level.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

# Application statuses that must not be duplicated for the same batch.
OPEN_APPLICATION_STATUSES = (
    "SUBMITTED",
    "UNDER_REVIEW",
    "APPROVED",
    "WAITLISTED",
)

# Enrollment statuses that hold a capacity seat (used by Phase 4 capacity
# checks and by the duplicate-enrollment constraint).
SEAT_HOLDING_STATUSES = ("ACTIVE", "COMPLETED")


class InternshipApplication(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted"
        UNDER_REVIEW = "UNDER_REVIEW", "Under review"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        WAITLISTED = "WAITLISTED", "Waitlisted"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    student = models.ForeignKey(
        "students.StudentProfile",
        on_delete=models.CASCADE,
        related_name="applications",
    )
    batch = models.ForeignKey(
        "campaigns.InternshipBatch",
        on_delete=models.CASCADE,
        related_name="applications",
    )
    application_number = models.CharField(max_length=30, unique=True)
    application_date = models.DateTimeField(auto_now_add=True)
    statement = models.TextField()
    supporting_document = models.FileField(
        upload_to="applications/documents/", blank=True, null=True
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.SUBMITTED,
        db_index=True,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "internship application"
        verbose_name_plural = "internship applications"
        constraints = [
            models.UniqueConstraint(
                fields=["student", "batch"],
                condition=Q(status__in=OPEN_APPLICATION_STATUSES),
                name="unique_open_application_per_batch",
            ),
        ]

    def __str__(self):
        return f"{self.application_number} ({self.get_status_display()})"


class Enrollment(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        COMPLETED = "COMPLETED", "Completed"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"
        CANCELLED = "CANCELLED", "Cancelled"

    class PaymentStatus(models.TextChoices):
        NOT_REQUIRED = "NOT_REQUIRED", "Not required"
        PENDING = "PENDING", "Pending"
        SUBMITTED = "SUBMITTED", "Submitted"
        UNDER_REVIEW = "UNDER_REVIEW", "Under review"
        VERIFIED = "VERIFIED", "Verified"
        REJECTED = "REJECTED", "Rejected"
        REFUNDED = "REFUNDED", "Refunded"
        FAILED = "FAILED", "Failed"

    student = models.ForeignKey(
        "students.StudentProfile",
        on_delete=models.CASCADE,
        related_name="enrollments",
    )
    batch = models.ForeignKey(
        "campaigns.InternshipBatch",
        on_delete=models.PROTECT,
        related_name="enrollments",
    )
    application = models.ForeignKey(
        InternshipApplication,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="enrollments",
    )
    enrollment_number = models.CharField(max_length=30, unique=True)
    enrollment_date = models.DateTimeField(auto_now_add=True)
    original_price_snapshot = models.DecimalField(
        max_digits=10, decimal_places=2, default=0
    )
    offer_name_snapshot = models.CharField(max_length=150, blank=True)
    discount_snapshot = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    final_price_snapshot = models.DecimalField(
        max_digits=10, decimal_places=2, default=0
    )
    currency_snapshot = models.CharField(max_length=10, default="INR")
    # Extension: direct offer link powers per-student usage limits; the
    # snapshots above remain the historical record.
    offer = models.ForeignKey(
        "pricing.InternshipOffer",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="enrollments",
    )
    payment_status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
    )
    # Statuses for later phases get real choices when those phases land.
    project_status = models.CharField(max_length=20, default="NOT_STARTED")
    examination_status = models.CharField(max_length=20, default="NOT_STARTED")
    certificate_status = models.CharField(max_length=20, default="NOT_STARTED")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-enrollment_date"]
        verbose_name = "enrollment"
        verbose_name_plural = "enrollments"
        constraints = [
            models.UniqueConstraint(
                fields=["student", "batch"],
                condition=Q(status__in=SEAT_HOLDING_STATUSES),
                name="unique_active_enrollment_per_batch",
            ),
        ]

    def __str__(self):
        return f"{self.enrollment_number} ({self.student.full_name})"

    @property
    def is_free(self) -> bool:
        return self.final_price_snapshot == 0
