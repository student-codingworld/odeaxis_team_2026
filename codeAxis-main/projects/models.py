"""Project templates, categories, allocations and submissions (spec 11).

Applicable qualifications are stored as a JSON list of codes
(DIPLOMA/BCA/BTECH/OTHER); difficulty is a distinct field resolved by
``programs.qualifications.resolve_difficulty`` (suggested for a single
qualification, explicit when several apply).
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils.text import slugify

from programs.models import Branch, Program
from programs.qualifications import resolve_difficulty, validate_qualifications

# Allocation statuses that are still "open" (one per enrollment at most).
OPEN_ALLOCATION_STATUSES = (
    "ASSIGNED",
    "SUBMITTED",
    "UNDER_REVIEW",
    "REVISION_REQUESTED",
)


class ContentStatus(models.TextChoices):
    """Shared content lifecycle for projects and questions."""

    DRAFT = "DRAFT", "Draft"
    UNDER_REVIEW = "UNDER_REVIEW", "Under review"
    APPROVED = "APPROVED", "Approved"
    ACTIVE = "ACTIVE", "Active"
    INACTIVE = "INACTIVE", "Inactive"
    ARCHIVED = "ARCHIVED", "Archived"


class ProjectCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "project category"
        verbose_name_plural = "project categories"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:100] or "category"
            slug = base
            counter = 2
            while (
                ProjectCategory.objects.filter(slug=slug).exclude(pk=self.pk).exists()
            ):
                slug = f"{base}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)


class ProjectTemplate(models.Model):
    class Difficulty(models.TextChoices):
        EASY = "EASY", "Easy"
        MEDIUM = "MEDIUM", "Medium"
        HARD = "HARD", "Hard"

    title = models.CharField(max_length=200)
    project_code = models.CharField(max_length=30, unique=True)
    program = models.ForeignKey(
        Program, on_delete=models.PROTECT, related_name="project_templates"
    )
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, related_name="project_templates"
    )
    applicable_qualifications = models.JSONField(
        default=list,
        blank=True,
        help_text="List of qualification codes: DIPLOMA, BCA, BTECH, OTHER.",
    )
    category = models.ForeignKey(
        ProjectCategory, on_delete=models.PROTECT, related_name="project_templates"
    )
    difficulty = models.CharField(
        max_length=10,
        choices=Difficulty.choices,
        blank=True,
        help_text=(
            "Suggested automatically for a single qualification; required "
            "when several qualifications apply."
        ),
    )
    description = models.TextField()
    objectives = models.TextField(blank=True)
    requirements = models.TextField(blank=True)
    expected_output = models.TextField(blank=True)
    submission_instructions = models.TextField(blank=True)
    suggested_duration_days = models.PositiveIntegerField(default=7)
    allowed_file_types = models.CharField(
        max_length=100,
        default="pdf,zip",
        help_text="Comma-separated extensions, e.g. pdf,zip,docx",
    )
    maximum_file_size = models.PositiveIntegerField(
        default=10, help_text="Maximum submission file size in MB."
    )
    maximum_marks = models.PositiveIntegerField(default=100)
    passing_marks = models.PositiveIntegerField(default=40)
    supporting_file = models.FileField(
        upload_to="projects/templates/", blank=True, null=True
    )
    content_status = models.CharField(
        max_length=20,
        choices=ContentStatus.choices,
        default=ContentStatus.DRAFT,
        db_index=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title"]
        verbose_name = "project template"
        verbose_name_plural = "project templates"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(passing_marks__lte=models.F("maximum_marks")),
                name="project_passing_marks_within_maximum",
            ),
        ]

    def __str__(self):
        return f"{self.project_code} - {self.title}"

    def clean(self):
        codes = validate_qualifications(self.applicable_qualifications)
        self.applicable_qualifications = codes
        self.difficulty = resolve_difficulty(codes, self.difficulty)
        self.project_code = (self.project_code or "").strip().upper()
        if not self.project_code:
            raise ValidationError({"project_code": "Project code is required."})
        if self.passing_marks > self.maximum_marks:
            raise ValidationError(
                {
                    "passing_marks": (
                        "Passing marks cannot exceed maximum marks."
                    )
                }
            )
        allowed = [
            part.strip().lower().lstrip(".")
            for part in (self.allowed_file_types or "").split(",")
            if part.strip()
        ]
        if not allowed:
            raise ValidationError(
                {
                    "allowed_file_types": (
                        "At least one allowed file type is required."
                    )
                }
            )
        self.allowed_file_types = ",".join(allowed)


class ProjectAllocation(models.Model):
    """A student-specific project assignment (spec section 11).

    The administrator must choose a difficulty; the service randomly picks
    one eligible approved+active template matching the student's program,
    branch, qualification and the selected difficulty.
    """

    class Status(models.TextChoices):
        ASSIGNED = "ASSIGNED", "Assigned"
        SUBMITTED = "SUBMITTED", "Submitted"
        UNDER_REVIEW = "UNDER_REVIEW", "Under review"
        REVISION_REQUESTED = "REVISION_REQUESTED", "Revision requested"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        CANCELLED = "CANCELLED", "Cancelled"

    enrollment = models.ForeignKey(
        "enrollments.Enrollment",
        on_delete=models.CASCADE,
        related_name="project_allocations",
    )
    project_template = models.ForeignKey(
        ProjectTemplate, on_delete=models.PROTECT, related_name="allocations"
    )
    selected_difficulty = models.CharField(
        max_length=10, choices=ProjectTemplate.Difficulty.choices
    )
    allocated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    allocation_date = models.DateTimeField(auto_now_add=True)
    start_date = models.DateTimeField()
    due_date = models.DateTimeField()
    special_instructions = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ASSIGNED,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-allocation_date"]
        verbose_name = "project allocation"
        verbose_name_plural = "project allocations"
        constraints = [
            models.UniqueConstraint(
                fields=["enrollment"],
                condition=Q(status__in=OPEN_ALLOCATION_STATUSES),
                name="unique_open_allocation_per_enrollment",
            ),
            models.CheckConstraint(
                condition=models.Q(due_date__gte=models.F("start_date")),
                name="allocation_due_after_start",
            ),
        ]

    def __str__(self):
        return (
            f"{self.project_template.project_code} -> "
            f"{self.enrollment.enrollment_number} "
            f"({self.get_status_display()})"
        )


class ProjectSubmission(models.Model):
    """Versioned student submission for an allocation (spec section 11).

    Every resubmission creates a new row; earlier versions are preserved.
    ``is_late`` is snapshotted at submission time against the allocation
    deadline.
    """

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted"
        UNDER_REVIEW = "UNDER_REVIEW", "Under review"
        REVISION_REQUESTED = "REVISION_REQUESTED", "Revision requested"
        RESUBMITTED = "RESUBMITTED", "Resubmitted"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    allocation = models.ForeignKey(
        ProjectAllocation, on_delete=models.CASCADE, related_name="submissions"
    )
    submission_file = models.FileField(upload_to="projects/submissions/")
    source_code_link = models.URLField(blank=True)
    live_project_link = models.URLField(blank=True)
    student_notes = models.TextField(blank=True)
    version_number = models.PositiveIntegerField()
    submitted_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.SUBMITTED,
    )
    is_late = models.BooleanField(default=False)
    marks_awarded = models.PositiveIntegerField(null=True, blank=True)
    reviewer_feedback = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    revision_deadline = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["version_number"]
        verbose_name = "project submission"
        verbose_name_plural = "project submissions"
        constraints = [
            models.UniqueConstraint(
                fields=["allocation", "version_number"],
                name="unique_submission_version_per_allocation",
            ),
        ]

    def __str__(self):
        return (
            f"{self.allocation.enrollment.enrollment_number} "
            f"v{self.version_number} ({self.get_status_display()})"
        )
