"""Certificate templates and issued certificates (spec sections 14-16).

CertificateTemplate carries the controlled-placeholder layout; issued
Certificate rows snapshot the student/program/campaign/batch names and
score at issuance time so historical certificates remain unchanged after
later template or catalogue edits. Issuance is blocked for enrollments
that already hold a live (VALID/EXPIRED) certificate.
"""
import secrets
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q

from .layouts import default_pdf_layout, validate_pdf_layout
from .validators import validate_certificate_template_pdf
from projects.models import ContentStatus

# Controlled placeholders usable in template text (spec section 14).
ALLOWED_PLACEHOLDERS = frozenset(
    {
        "student_name",
        "college_name",
        "program_name",
        "campaign_name",
        "batch_name",
        "project_name",
        "start_date",
        "end_date",
        "duration",
        "duration_days",
        "score",
        "issue_date",
        "certificate_number",
        "verification_url",
    }
)

hex_color_validator = RegexValidator(
    r"^#?[0-9A-Fa-f]{6}$", "Use a hex color like #0B2545."
)


def certificate_template_pdf_upload_path(instance, filename):
    """Keep uploaded source PDFs on non-guessable private media paths."""
    return f"certificates/templates/pdf/{uuid.uuid4().hex}.pdf"


# Certificate statuses that count as "live" (block a second issuance).
LIVE_STATUSES = ("VALID", "EXPIRED")


def default_verification_code() -> str:
    """URL-safe verification token short enough for the 40-char column."""
    return secrets.token_urlsafe(16)


class CertificateTemplate(models.Model):
    class CertificateType(models.TextChoices):
        INTERNSHIP = "INTERNSHIP", "Internship"
        COURSE_COMPLETION = "COURSE_COMPLETION", "Course completion"
        PROJECT_COMPLETION = "PROJECT_COMPLETION", "Project completion"
        BOOTCAMP = "BOOTCAMP", "Bootcamp"
        PARTICIPATION = "PARTICIPATION", "Participation"
        CUSTOM = "CUSTOM", "Custom"

    class Orientation(models.TextChoices):
        LANDSCAPE = "LANDSCAPE", "Landscape"
        PORTRAIT = "PORTRAIT", "Portrait"

    class PdfFontFamily(models.TextChoices):
        HELVETICA = "Helvetica", "Helvetica"
        TIMES = "Times", "Times"
        COURIER = "Courier", "Courier"

    class PdfFontStyle(models.TextChoices):
        NORMAL = "normal", "Regular"
        BOLD = "bold", "Bold"
        ITALIC = "italic", "Italic"
        BOLD_ITALIC = "bold_italic", "Bold italic"

    name = models.CharField(max_length=150)
    template_code = models.CharField(max_length=30, unique=True)
    certificate_type = models.CharField(
        max_length=30, choices=CertificateType.choices, default=CertificateType.INTERNSHIP
    )
    title = models.CharField(max_length=200, default="Certificate of Completion")
    subtitle = models.CharField(max_length=200, blank=True)
    body_text = models.TextField(
        blank=True,
        help_text="Supports the controlled placeholders below.",
    )
    footer_text = models.CharField(max_length=300, blank=True)
    background_image = models.ImageField(
        upload_to="certificates/templates/backgrounds/", blank=True, null=True
    )
    pdf_template = models.FileField(
        upload_to=certificate_template_pdf_upload_path,
        blank=True,
        null=True,
        validators=[validate_certificate_template_pdf],
        help_text="Optional one-page PDF background, up to 10 MB.",
    )
    pdf_layout = models.JSONField(default=default_pdf_layout, blank=True)
    pdf_font_family = models.CharField(
        max_length=20,
        choices=PdfFontFamily.choices,
        default=PdfFontFamily.HELVETICA,
    )
    pdf_font_style = models.CharField(
        max_length=20,
        choices=PdfFontStyle.choices,
        default=PdfFontStyle.NORMAL,
    )
    pdf_font_size = models.PositiveSmallIntegerField(
        default=24,
        validators=[MinValueValidator(6), MaxValueValidator(96)],
    )
    logo = models.ImageField(
        upload_to="certificates/templates/logos/", blank=True, null=True
    )
    signature_image = models.ImageField(
        upload_to="certificates/templates/signatures/", blank=True, null=True
    )
    primary_color = models.CharField(
        max_length=7, default="#0B2545", validators=[hex_color_validator]
    )
    secondary_color = models.CharField(
        max_length=7, default="#1B4F91", validators=[hex_color_validator]
    )
    text_color = models.CharField(
        max_length=7, default="#1A1A2E", validators=[hex_color_validator]
    )
    signatory_name = models.CharField(max_length=120, blank=True)
    signatory_designation = models.CharField(max_length=120, blank=True)
    organization_name = models.CharField(max_length=150, default="CodeAxis")
    show_program = models.BooleanField(default=True)
    show_campaign = models.BooleanField(default=True)
    show_batch = models.BooleanField(default=True)
    show_duration = models.BooleanField(default=True)
    show_score = models.BooleanField(default=True)
    show_issue_date = models.BooleanField(default=True)
    show_certificate_id = models.BooleanField(default=True)
    show_qr = models.BooleanField(default=True)
    page_orientation = models.CharField(
        max_length=10,
        choices=Orientation.choices,
        default=Orientation.LANDSCAPE,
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
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "certificate template"
        verbose_name_plural = "certificate templates"

    def __str__(self):
        return f"{self.template_code} - {self.name}"

    def clean(self):
        super().clean()
        errors = {}
        for field in ("title", "subtitle", "body_text", "footer_text"):
            value = getattr(self, field, "") or ""
            for token in _extract_placeholders(value):
                if token not in ALLOWED_PLACEHOLDERS:
                    errors[field] = (
                        f"Unknown placeholder '{{{{{token}}}}}'. Allowed: "
                        + ", ".join(sorted(ALLOWED_PLACEHOLDERS))
                    )
                    break
        try:
            validate_pdf_layout(self.pdf_layout)
        except ValidationError as exc:
            errors["pdf_layout"] = exc.messages
        if errors:
            raise ValidationError(errors)


def _extract_placeholders(text: str) -> list[str]:
    """Return the token names inside {{...}} occurrences."""
    import re

    return re.findall(r"\{\{\s*([a-z_]+)\s*\}\}", text or "")


class Certificate(models.Model):
    class Status(models.TextChoices):
        VALID = "VALID", "Valid"
        REVOKED = "REVOKED", "Revoked"
        EXPIRED = "EXPIRED", "Expired"
        REISSUED = "REISSUED", "Reissued"

    enrollment = models.ForeignKey(
        "enrollments.Enrollment",
        on_delete=models.CASCADE,
        related_name="certificates",
    )
    template = models.ForeignKey(
        CertificateTemplate,
        on_delete=models.PROTECT,
        related_name="certificates",
    )
    certificate_number = models.CharField(max_length=40, unique=True)
    verification_code = models.CharField(
        max_length=40, unique=True, default=default_verification_code
    )
    student_name_snapshot = models.CharField(max_length=120)
    program_name_snapshot = models.CharField(max_length=150)
    program_code_snapshot = models.CharField(max_length=30)
    campaign_name_snapshot = models.CharField(max_length=150)
    batch_name_snapshot = models.CharField(max_length=150)
    project_name_snapshot = models.CharField(max_length=150, blank=True)
    score_snapshot = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    issue_date = models.DateField()
    pdf_file = models.FileField(
        upload_to="certificates/files/pdf/", blank=True, null=True
    )
    jpg_file = models.FileField(
        upload_to="certificates/files/jpg/", blank=True, null=True
    )
    qr_code = models.FileField(
        upload_to="certificates/files/qr/", blank=True, null=True
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.VALID,
        db_index=True,
    )
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    issued_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    revocation_reason = models.TextField(blank=True)
    reissued_by_certificate = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="replacement_certificates",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-issue_date", "-pk"]
        verbose_name = "certificate"
        verbose_name_plural = "certificates"
        constraints = [
            models.UniqueConstraint(
                fields=["enrollment"],
                condition=Q(status__in=LIVE_STATUSES),
                name="unique_live_certificate_per_enrollment",
            ),
        ]

    def __str__(self):
        return f"{self.certificate_number} ({self.get_status_display()})"

    @property
    def is_live(self) -> bool:
        return self.status in LIVE_STATUSES
