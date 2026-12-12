"""Student profiles: registration data, qualification and workflow status.

The academic qualification (DIPLOMA/BCA/BTECH/OTHER) is distinct from the
CodeAxis Program/Branch taxonomy.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from programs.models import Branch


class StudentProfile(models.Model):
    class CourseQualification(models.TextChoices):
        DIPLOMA = "DIPLOMA", "Diploma"
        BCA = "BCA", "BCA"
        BTECH = "BTECH", "B.Tech"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACTIVE = "ACTIVE", "Active"
        REJECT = "REJECT", "Rejected"
        SUSPENDED = "SUSPENDED", "Suspended"
        INACTIVE = "INACTIVE", "Inactive"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_profile",
    )
    full_name = models.CharField(max_length=120)
    phone_number = models.CharField(max_length=20, blank=True)
    enrollment_number = models.CharField(
        max_length=30, unique=True, null=True, blank=True
    )
    current_course_or_qualification = models.CharField(
        max_length=20,
        choices=CourseQualification.choices,
    )
    other_course_name = models.CharField(
        max_length=100,
        blank=True,
        help_text="Required when the qualification is 'Other'.",
    )
    college_name = models.CharField(max_length=150, blank=True)
    college_address = models.TextField(blank=True)
    academic_year = models.CharField(
        max_length=20, blank=True, help_text='e.g. "2025-26"'
    )
    semester = models.CharField(max_length=10, blank=True)
    branch = models.ForeignKey(
        Branch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="students",
    )
    profile_photo = models.ImageField(
        upload_to="students/photos/", blank=True, null=True
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    status_reason = models.TextField(
        blank=True,
        help_text="Administrator reason for rejection or suspension.",
    )
    activated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    activated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "student profile"
        verbose_name_plural = "student profiles"

    def __str__(self):
        return f"{self.full_name} ({self.get_status_display()})"

    def clean(self):
        super().clean()
        if (
            self.current_course_or_qualification
            == self.CourseQualification.OTHER
            and not (self.other_course_name or "").strip()
        ):
            raise ValidationError(
                {
                    "other_course_name": (
                        "Please enter your course name when 'Other' is selected."
                    )
                }
            )

    @property
    def display_course(self) -> str:
        if self.current_course_or_qualification == self.CourseQualification.OTHER:
            return self.other_course_name or "Other"
        return self.get_current_course_or_qualification_display()
