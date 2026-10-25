"""Internship campaigns and batches.

Seasonal/program-commercial variation lives here (spec section 8), never on
Program itself. Campaign lifecycle status is date-derived: it is recomputed
on every save and refreshed by list views so it can never go stale.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils.text import slugify


class InternshipCampaign(models.Model):
    class CampaignType(models.TextChoices):
        SUMMER = "SUMMER", "Summer"
        WINTER = "WINTER", "Winter"
        REGULAR = "REGULAR", "Regular"
        PILOT = "PILOT", "Pilot"
        BOOTCAMP = "BOOTCAMP", "Bootcamp"
        SPECIAL = "SPECIAL", "Special"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SCHEDULED = "SCHEDULED", "Scheduled"
        REGISTRATION_OPEN = "REGISTRATION_OPEN", "Registration open"
        REGISTRATION_CLOSED = "REGISTRATION_CLOSED", "Registration closed"
        IN_PROGRESS = "IN_PROGRESS", "In progress"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"
        ARCHIVED = "ARCHIVED", "Archived"

    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=170, unique=True, blank=True)
    campaign_code = models.CharField(max_length=30, unique=True)
    campaign_type = models.CharField(
        max_length=20, choices=CampaignType.choices, default=CampaignType.REGULAR
    )
    short_description = models.CharField(max_length=250)
    full_description = models.TextField(blank=True)
    banner_image = models.ImageField(
        upload_to="campaigns/banners/", blank=True, null=True
    )
    mobile_banner_image = models.ImageField(
        upload_to="campaigns/banners/mobile/", blank=True, null=True
    )
    display_start = models.DateTimeField()
    display_end = models.DateTimeField()
    registration_start = models.DateTimeField()
    registration_end = models.DateTimeField()
    is_featured = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False)
    registration_paused = models.BooleanField(default=False)
    is_cancelled = models.BooleanField(default=False)
    cancellation_reason = models.TextField(blank=True)
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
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
        ordering = ["-display_start", "name"]
        verbose_name = "internship campaign"
        verbose_name_plural = "internship campaigns"
        constraints = [
            models.CheckConstraint(
                condition=Q(display_start__lte=F("display_end")),
                name="campaign_display_window_ordered",
            ),
            models.CheckConstraint(
                condition=Q(registration_start__lte=F("registration_end")),
                name="campaign_registration_window_ordered",
            ),
        ]

    def __str__(self):
        return f"{self.campaign_code} - {self.name}"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:150] or "campaign"
            slug = base
            counter = 2
            while (
                InternshipCampaign.objects.filter(slug=slug).exclude(pk=self.pk).exists()
            ):
                slug = f"{base}-{counter}"
                counter += 1
            self.slug = slug
        self.campaign_code = self.campaign_code.strip().upper()
        from .services import calculate_campaign_status

        self.status = calculate_campaign_status(self)
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        errors = {}
        if self.display_start and self.display_end and self.display_start > self.display_end:
            errors["display_end"] = "Display end must not be before display start."
        if (
            self.registration_start
            and self.registration_end
            and self.registration_start > self.registration_end
        ):
            errors["registration_end"] = (
                "Registration end must not be before registration start."
            )
        if (
            self.display_start
            and self.display_end
            and self.registration_start
            and self.registration_end
            and (
                self.registration_start < self.display_start
                or self.registration_end > self.display_end
            )
        ):
            errors["registration_start"] = (
                "Registration window must fall inside the display window."
            )
        if self.is_cancelled and not (self.cancellation_reason or "").strip():
            errors["cancellation_reason"] = (
                "A cancellation reason is required for a cancelled campaign."
            )
        if errors:
            raise ValidationError(errors)


class InternshipBatch(models.Model):
    class Status(models.TextChoices):
        UPCOMING = "UPCOMING", "Upcoming"
        ACTIVE = "ACTIVE", "Active"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    campaign = models.ForeignKey(
        InternshipCampaign,
        on_delete=models.CASCADE,
        related_name="batches",
    )
    program = models.ForeignKey(
        "programs.Program",
        on_delete=models.PROTECT,
        related_name="batches",
    )
    batch_code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    start_date = models.DateTimeField()
    end_date = models.DateTimeField()
    registration_start = models.DateTimeField()
    registration_end = models.DateTimeField()
    maximum_students = models.PositiveIntegerField(default=30)
    allow_waitlist = models.BooleanField(default=True)
    # certificate_template / project_template / examination_template FKs are
    # added together with their models (Phases 6/8/10).
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.UPCOMING
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["start_date", "name"]
        verbose_name = "internship batch"
        verbose_name_plural = "internship batches"
        constraints = [
            models.CheckConstraint(
                condition=Q(start_date__lte=F("end_date")),
                name="batch_schedule_window_ordered",
            ),
            models.CheckConstraint(
                condition=Q(registration_start__lte=F("registration_end")),
                name="batch_registration_window_ordered",
            ),
            models.CheckConstraint(
                condition=Q(maximum_students__gt=0),
                name="batch_maximum_students_positive",
            ),
        ]

    def __str__(self):
        return f"{self.batch_code} - {self.name}"

    def clean(self):
        super().clean()
        errors = {}
        if self.start_date and self.end_date and self.start_date > self.end_date:
            errors["end_date"] = "End date must not be before start date."
        if (
            self.registration_start
            and self.registration_end
            and self.registration_start > self.registration_end
        ):
            errors["registration_end"] = (
                "Registration end must not be before registration start."
            )
        if errors:
            raise ValidationError(errors)
