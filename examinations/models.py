"""Question bank, options, categories, examination templates,
assignments and attempts (spec 12).

Correct answers (``QuestionOption.is_correct``) are content-manager only
during the attempt; they are revealed on the graded result page after
submission. The assignment persists a permanent question-ID snapshot at
creation time so attempts always use the same set.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.text import slugify

from programs.models import Branch, Program
from programs.qualifications import Difficulty, resolve_difficulty, validate_qualifications
from projects.models import ContentStatus

# Assignment statuses that occupy the "one open assignment per enrollment"
# partial unique constraint.
OPEN_ASSIGNMENT_STATUSES = ("ASSIGNED", "IN_PROGRESS")


class QuestionCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "question category"
        verbose_name_plural = "question categories"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:100] or "category"
            slug = base
            counter = 2
            while (
                QuestionCategory.objects.filter(slug=slug).exclude(pk=self.pk).exists()
            ):
                slug = f"{base}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)


class QuestionBank(models.Model):
    program = models.ForeignKey(
        Program, on_delete=models.PROTECT, related_name="questions"
    )
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, related_name="questions"
    )
    applicable_qualifications = models.JSONField(
        default=list,
        blank=True,
        help_text="List of qualification codes: DIPLOMA, BCA, BTECH, OTHER.",
    )
    category = models.ForeignKey(
        QuestionCategory, on_delete=models.PROTECT, related_name="questions"
    )
    question_text = models.TextField()
    explanation = models.TextField(blank=True)
    difficulty = models.CharField(
        max_length=10,
        choices=Difficulty.CHOICES,
        blank=True,
        help_text=(
            "Suggested automatically for a single qualification; required "
            "when several qualifications apply."
        ),
    )
    marks = models.PositiveIntegerField(default=1)
    negative_marks = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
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
        ordering = ["-created_at"]
        verbose_name = "question"
        verbose_name_plural = "questions"

    def __str__(self):
        return self.question_text[:80]

    def clean(self):
        codes = validate_qualifications(self.applicable_qualifications)
        self.applicable_qualifications = codes
        self.difficulty = resolve_difficulty(codes, self.difficulty)
        if not (self.question_text or "").strip():
            raise ValidationError({"question_text": "Question text is required."})
        self.question_text = self.question_text.strip()
        self.explanation = (self.explanation or "").strip()

    @property
    def correct_option(self):
        return next(
            (option for option in self.options.all() if option.is_correct), None
        )


class QuestionOption(models.Model):
    question = models.ForeignKey(
        QuestionBank, on_delete=models.CASCADE, related_name="options"
    )
    option_text = models.CharField(max_length=500)
    is_correct = models.BooleanField(default=False)

    class Meta:
        ordering = ["id"]
        verbose_name = "question option"
        verbose_name_plural = "question options"

    def __str__(self):
        marker = " (correct)" if self.is_correct else ""
        return f"{self.option_text}{marker}"


class ExaminationTemplate(models.Model):
    TOTAL_QUESTIONS = 20

    program = models.ForeignKey(
        Program, on_delete=models.PROTECT, related_name="examination_templates"
    )
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, related_name="examination_templates"
    )
    question_category = models.ForeignKey(
        QuestionCategory,
        on_delete=models.PROTECT,
        related_name="examination_templates",
    )
    title = models.CharField(max_length=200)
    instructions = models.TextField(blank=True)
    total_questions = models.PositiveIntegerField(
        default=TOTAL_QUESTIONS, editable=False
    )
    time_limit_minutes = models.PositiveIntegerField(default=60)
    passing_percentage = models.PositiveIntegerField(
        default=50, validators=[MinValueValidator(1), MaxValueValidator(100)]
    )
    maximum_attempts = models.PositiveIntegerField(default=1)
    randomize_questions = models.BooleanField(default=True)
    randomize_options = models.BooleanField(default=True)
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title"]
        verbose_name = "examination template"
        verbose_name_plural = "examination templates"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(total_questions=20),
                name="exam_template_total_questions_20",
            ),
        ]

    def __str__(self):
        return self.title

    def clean(self):
        self.total_questions = self.TOTAL_QUESTIONS
        if not self.title.strip():
            raise ValidationError({"title": "Title is required."})
        self.title = self.title.strip()
        if self.passing_percentage < 1 or self.passing_percentage > 100:
            raise ValidationError(
                {"passing_percentage": "Passing percentage must be 1-100."}
            )
        if self.time_limit_minutes < 1:
            raise ValidationError(
                {"time_limit_minutes": "Time limit must be at least 1 minute."}
            )
        if self.maximum_attempts < 1:
            raise ValidationError(
                {"maximum_attempts": "Maximum attempts must be at least 1."}
            )


class ExaminationAssignment(models.Model):
    """Administrator-assigned examination with a permanent question set.

    The selected difficulty and the 20-question snapshot are persisted at
    creation time and never change on refresh or retry.
    """

    class Status(models.TextChoices):
        ASSIGNED = "ASSIGNED", "Assigned"
        IN_PROGRESS = "IN_PROGRESS", "In progress"
        COMPLETED = "COMPLETED", "Completed"
        EXPIRED = "EXPIRED", "Expired"
        CANCELLED = "CANCELLED", "Cancelled"

    enrollment = models.ForeignKey(
        "enrollments.Enrollment",
        on_delete=models.CASCADE,
        related_name="examination_assignments",
    )
    template = models.ForeignKey(
        ExaminationTemplate, on_delete=models.PROTECT, related_name="assignments"
    )
    selected_difficulty = models.CharField(
        max_length=10, choices=Difficulty.CHOICES
    )
    question_snapshot = models.JSONField(
        default=list,
        help_text="Ordered list of question IDs fixed at assignment time.",
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ASSIGNED,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-assigned_at"]
        verbose_name = "examination assignment"
        verbose_name_plural = "examination assignments"
        constraints = [
            models.UniqueConstraint(
                fields=["enrollment"],
                condition=Q(status__in=OPEN_ASSIGNMENT_STATUSES),
                name="unique_open_assignment_per_enrollment",
            ),
        ]

    def __str__(self):
        return (
            f"{self.enrollment.enrollment_number} - {self.template.title} "
            f"({self.get_status_display()})"
        )

    @property
    def question_count(self):
        return len(self.question_snapshot or [])


class ExamAttempt(models.Model):
    """One timed attempt of an assignment. Grading happens server-side."""

    class Status(models.TextChoices):
        IN_PROGRESS = "IN_PROGRESS", "In progress"
        SUBMITTED = "SUBMITTED", "Submitted"
        GRADED = "GRADED", "Graded"
        EXPIRED = "EXPIRED", "Expired"
        ABANDONED = "ABANDONED", "Abandoned"

    assignment = models.ForeignKey(
        ExaminationAssignment, on_delete=models.CASCADE, related_name="attempts"
    )
    attempt_number = models.PositiveIntegerField()
    started_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    submitted_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.IN_PROGRESS,
    )
    total_marks = models.PositiveIntegerField(default=0)
    marks_obtained = models.DecimalField(
        max_digits=7, decimal_places=2, default=0
    )
    percentage = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    passed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["attempt_number"]
        verbose_name = "exam attempt"
        verbose_name_plural = "exam attempts"
        constraints = [
            models.UniqueConstraint(
                fields=["assignment", "attempt_number"],
                name="unique_attempt_number_per_assignment",
            ),
        ]

    def __str__(self):
        return (
            f"{self.assignment.enrollment.enrollment_number} "
            f"attempt {self.attempt_number} ({self.get_status_display()})"
        )


class AttemptQuestion(models.Model):
    """One question of one attempt, in display order, with mark snapshots."""

    attempt = models.ForeignKey(
        ExamAttempt, on_delete=models.CASCADE, related_name="attempt_questions"
    )
    question = models.ForeignKey(
        QuestionBank, on_delete=models.PROTECT, related_name="attempt_questions"
    )
    question_order = models.PositiveIntegerField()
    marks = models.PositiveIntegerField(default=1)
    negative_marks = models.DecimalField(
        max_digits=5, decimal_places=2, default=0
    )

    class Meta:
        ordering = ["question_order"]
        verbose_name = "attempt question"
        verbose_name_plural = "attempt questions"
        constraints = [
            models.UniqueConstraint(
                fields=["attempt", "question_order"],
                name="unique_question_order_per_attempt",
            ),
            models.UniqueConstraint(
                fields=["attempt", "question"],
                name="unique_question_per_attempt",
            ),
        ]

    def __str__(self):
        return f"Q{self.question_order} of attempt {self.attempt_id}"


class StudentAnswer(models.Model):
    """A student's selected option for one attempt question.

    Correctness is never stored here - it is computed server-side at
    grading time so students can never see the answer before submission.
    """

    attempt = models.ForeignKey(
        ExamAttempt, on_delete=models.CASCADE, related_name="answers"
    )
    question = models.ForeignKey(
        QuestionBank, on_delete=models.PROTECT, related_name="student_answers"
    )
    selected_option = models.ForeignKey(
        QuestionOption, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["question_id"]
        verbose_name = "student answer"
        verbose_name_plural = "student answers"
        constraints = [
            models.UniqueConstraint(
                fields=["attempt", "question"],
                name="unique_answer_per_attempt_question",
            ),
        ]

    def __str__(self):
        return (
            f"Answer for Q{self.question_id} on attempt {self.attempt_id}"
        )
