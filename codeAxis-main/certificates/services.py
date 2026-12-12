"""Certificate eligibility, numbering, issuance, revocation and reissue
(spec sections 14-15).

Eligibility is one reusable service: active student, seat-holding
enrollment, approved project, passed examination, payment verified or
not required, and no live certificate yet. Issuance snapshots every
displayed value, renders PDF/JPG/QR from the chosen template and never
re-derives historical data from the (mutable) catalogue.
"""
import logging
import secrets
from dataclasses import dataclass, field
from datetime import date

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q
from django.urls import reverse
from django.utils import timezone

from audit.services import log_audit
from enrollments.models import Enrollment
from examinations.models import ExamAttempt
from notifications.services import WorkflowEvent, emit_workflow_event
from projects.models import ContentStatus, ProjectAllocation
from students.models import StudentProfile

from .models import LIVE_STATUSES, Certificate, CertificateTemplate, _extract_placeholders  # noqa: F401
from .rendering import render_certificate_files, resolve_placeholders

logger = logging.getLogger(__name__)

# Template lifecycle - same shape as the projects/examinations content
# portals (spec: controlled content with review before activation).
TEMPLATE_TRANSITIONS = {
    "submit": (
        {ContentStatus.DRAFT},
        ContentStatus.UNDER_REVIEW,
        "CERTIFICATE_TEMPLATE_SUBMITTED",
    ),
    "approve": (
        {ContentStatus.UNDER_REVIEW},
        ContentStatus.APPROVED,
        "CERTIFICATE_TEMPLATE_APPROVED",
    ),
    "reject": (
        {ContentStatus.UNDER_REVIEW},
        ContentStatus.DRAFT,
        "CERTIFICATE_TEMPLATE_REJECTED",
    ),
    "activate": (
        {ContentStatus.APPROVED, ContentStatus.INACTIVE},
        ContentStatus.ACTIVE,
        "CERTIFICATE_TEMPLATE_ACTIVATED",
    ),
    "deactivate": (
        {ContentStatus.ACTIVE},
        ContentStatus.INACTIVE,
        "CERTIFICATE_TEMPLATE_DEACTIVATED",
    ),
    "archive": (
        {ContentStatus.APPROVED, ContentStatus.ACTIVE, ContentStatus.INACTIVE},
        ContentStatus.ARCHIVED,
        "CERTIFICATE_TEMPLATE_ARCHIVED",
    ),
    "revert": (
        {ContentStatus.ARCHIVED},
        ContentStatus.DRAFT,
        "CERTIFICATE_TEMPLATE_REVERTED",
    ),
}

TEMPLATE_PAST_TENSE = {
    "submit": "submitted",
    "approve": "approved",
    "reject": "rejected",
    "activate": "activated",
    "deactivate": "deactivated",
    "archive": "archived",
    "revert": "reverted",
}


@dataclass(frozen=True)
class EligibilityResult:
    eligible: bool
    missing: list[str] = field(default_factory=list)
    existing: list[Certificate] = field(default_factory=list)

    @property
    def blocking_reasons(self) -> list[str]:
        return [MISSING_LABELS.get(item, item) for item in self.missing]


MISSING_LABELS = {
    "student_active": "The student account is not active.",
    "enrollment_confirmed": "The enrollment is not active or completed.",
    "project_approved": "The project has not been approved yet.",
    "examination_passed": "The examination has not been passed yet.",
    "payment_verified": "The payment is not verified yet.",
    "payment_due": (
        "No certification payment is due (already paid, refunded or "
        "not required)."
    ),
    "no_live_certificate": "A certificate is already issued for this enrollment.",
}

# Enrollment payment statuses for which a certification payment is still
# owed (i.e. everything except verified / refunded / not-required).
PAYMENT_DUE_STATUSES = (
    Enrollment.PaymentStatus.PENDING,
    Enrollment.PaymentStatus.SUBMITTED,
    Enrollment.PaymentStatus.UNDER_REVIEW,
    Enrollment.PaymentStatus.REJECTED,
    Enrollment.PaymentStatus.FAILED,
)


def _passed_exam_exists(enrollment) -> bool:
    return ExamAttempt.objects.filter(
        assignment__enrollment=enrollment, passed=True
    ).exists()


def _approved_project_exists(enrollment) -> bool:
    return ProjectAllocation.objects.filter(
        enrollment=enrollment, status=ProjectAllocation.Status.APPROVED
    ).exists()


def certificate_eligibility(enrollment) -> EligibilityResult:
    """Reusable certificate eligibility check (spec section 15)."""
    missing: list[str] = []
    student = enrollment.student
    if student.status != StudentProfile.Status.ACTIVE:
        missing.append("student_active")
    if enrollment.status not in (
        Enrollment.Status.ACTIVE,
        Enrollment.Status.COMPLETED,
    ):
        missing.append("enrollment_confirmed")
    if not _approved_project_exists(enrollment):
        missing.append("project_approved")
    if not _passed_exam_exists(enrollment):
        missing.append("examination_passed")
    if enrollment.payment_status not in (
        Enrollment.PaymentStatus.VERIFIED,
        Enrollment.PaymentStatus.NOT_REQUIRED,
    ):
        missing.append("payment_verified")

    existing = list(
        Certificate.objects.filter(enrollment=enrollment).select_related("template")
    )
    if any(certificate.is_live for certificate in existing):
        missing.append("no_live_certificate")

    return EligibilityResult(
        eligible=not missing, missing=missing, existing=existing
    )


def eligible_enrollments_queryset():
    """ORM query for enrollments that pass every eligibility rule."""
    live_certificates = Certificate.objects.filter(
        enrollment=OuterRef("pk"), status__in=LIVE_STATUSES
    )
    passed_attempts = ExamAttempt.objects.filter(
        assignment__enrollment=OuterRef("pk"), passed=True
    )
    approved_projects = ProjectAllocation.objects.filter(
        enrollment=OuterRef("pk"), status=ProjectAllocation.Status.APPROVED
    )
    return (
        Enrollment.objects.filter(
            status__in=(Enrollment.Status.ACTIVE, Enrollment.Status.COMPLETED),
            payment_status__in=(
                Enrollment.PaymentStatus.VERIFIED,
                Enrollment.PaymentStatus.NOT_REQUIRED,
            ),
            student__status=StudentProfile.Status.ACTIVE,
        )
        .annotate(
            has_live_certificate=Exists(live_certificates),
            has_passed_exam=Exists(passed_attempts),
            has_approved_project=Exists(approved_projects),
        )
        .filter(
            has_live_certificate=False,
            has_passed_exam=True,
            has_approved_project=True,
        )
        .select_related("student__user", "batch__program", "batch__campaign")
        .order_by("-enrollment_date")
    )


def certification_payment_eligibility(
    enrollment,
    *,
    project_approved: bool | None = None,
    exam_passed: bool | None = None,
    live_certificate: bool | None = None,
) -> EligibilityResult:
    """Pre-payment certification eligibility (payment-notification spec).

    Same rules as :func:`certificate_eligibility` except the payment must
    still be *due* (not verified/refunded/not-required) - this is the state
    in which a student qualifies for the certification payment request
    email, before any payment has been verified.

    The optional keyword overrides let annotated querysets reuse these exact
    rules without issuing extra queries (see
    :func:`certification_payment_eligible_queryset`).
    """
    missing: list[str] = []
    student = enrollment.student
    if student.status != StudentProfile.Status.ACTIVE:
        missing.append("student_active")
    if enrollment.status not in (
        Enrollment.Status.ACTIVE,
        Enrollment.Status.COMPLETED,
    ):
        missing.append("enrollment_confirmed")

    if project_approved is None:
        project_approved = _approved_project_exists(enrollment)
    if not project_approved:
        missing.append("project_approved")

    if exam_passed is None:
        exam_passed = _passed_exam_exists(enrollment)
    if not exam_passed:
        missing.append("examination_passed")

    if enrollment.payment_status not in PAYMENT_DUE_STATUSES:
        missing.append("payment_due")

    existing: list[Certificate] = []
    if live_certificate is None:
        existing = list(
            Certificate.objects.filter(enrollment=enrollment).select_related(
                "template"
            )
        )
        live_certificate = any(certificate.is_live for certificate in existing)
    if live_certificate:
        missing.append("no_live_certificate")

    return EligibilityResult(
        eligible=not missing, missing=missing, existing=existing
    )


def certification_payment_eligible_queryset():
    """ORM query for enrollments that qualify for a payment request email."""
    passed_attempts = ExamAttempt.objects.filter(
        assignment__enrollment=OuterRef("pk"), passed=True
    )
    approved_projects = ProjectAllocation.objects.filter(
        enrollment=OuterRef("pk"), status=ProjectAllocation.Status.APPROVED
    )
    live_certificates = Certificate.objects.filter(
        enrollment=OuterRef("pk"), status__in=LIVE_STATUSES
    )
    return (
        Enrollment.objects.filter(
            status__in=(Enrollment.Status.ACTIVE, Enrollment.Status.COMPLETED),
            payment_status__in=PAYMENT_DUE_STATUSES,
            student__status=StudentProfile.Status.ACTIVE,
        )
        .annotate(
            has_live_certificate=Exists(live_certificates),
            has_passed_exam=Exists(passed_attempts),
            has_approved_project=Exists(approved_projects),
        )
        .filter(
            has_live_certificate=False,
            has_passed_exam=True,
            has_approved_project=True,
        )
        .select_related("student__user", "batch__program", "batch__campaign")
        .order_by("-enrollment_date")
    )


def next_certificate_number(program_code: str, *, at: date | None = None) -> str:
    """CA-{YEAR}-{PROGRAM CODE}-{5-digit sequence} for that program+year."""
    at = at or timezone.localdate()
    program_code = (program_code or "GEN").strip().upper() or "GEN"
    used = Certificate.objects.filter(
        program_code_snapshot=program_code, issue_date__year=at.year
    ).count()
    return f"CA-{at.year}-{program_code}-{used + 1:05d}"


def build_placeholder_context(enrollment, *, certificate=None, request=None) -> dict:
    """Values for the controlled placeholders at issuance time."""
    batch = enrollment.batch
    program = batch.program
    student = enrollment.student

    project_name = ""
    allocation = (
        ProjectAllocation.objects.filter(
            enrollment=enrollment, status=ProjectAllocation.Status.APPROVED
        )
        .select_related("project_template")
        .first()
    )
    if allocation and allocation.project_template:
            project_name = allocation.project_template.title

    passed_attempt = (
        ExamAttempt.objects.filter(
            assignment__enrollment=enrollment, passed=True
        )
        .order_by("-submitted_at")
        .first()
    )
    score = f"{passed_attempt.percentage:g}" if passed_attempt else ""

    issue_date = (
        certificate.issue_date if certificate else timezone.localdate()
    )
    duration = (
        f"{batch.start_date:%d %b %Y} - {batch.end_date:%d %b %Y}"
        if batch.start_date and batch.end_date
        else ""
    )
    duration_days = (
        str((batch.end_date.date() - batch.start_date.date()).days + 1)
        if batch.start_date and batch.end_date
        else ""
    )

    certificate_number = (
        certificate.certificate_number if certificate else "PENDING"
    )
    verification_code = (
        certificate.verification_code if certificate else ""
    )
    from django.conf import settings

    verify_path = reverse("certificates:verify")
    base = (settings.SITE_BASE_URL or "").rstrip("/")
    if verification_code:
        verification_url = f"{base}{verify_path}?code={verification_code}"
    else:
        verification_url = f"{base}{verify_path}"

    return {
        "student_name": student.full_name,
        "college_name": student.college_name,
        "program_name": program.name,
        "campaign_name": batch.campaign.name,
        "batch_name": batch.name,
        "project_name": project_name,
        "start_date": f"{batch.start_date:%d %b %Y}" if batch.start_date else "",
        "end_date": f"{batch.end_date:%d %b %Y}" if batch.end_date else "",
        "duration": duration,
        "duration_days": duration_days,
        "score": score,
        "issue_date": f"{issue_date:%d %b %Y}",
        "certificate_number": certificate_number,
        "verification_url": verification_url,
    }


@transaction.atomic
def issue_certificate(
    enrollment, *, template: CertificateTemplate, actor=None, request=None
) -> Certificate:
    """Issue a certificate for an eligible enrollment.

    Renders PDF/JPG/QR from the template, snapshots every displayed
    value and blocks duplicate live issuance both in the service and at
    the database level.
    """
    result = certificate_eligibility(enrollment)
    if not result.eligible:
        raise ValueError(
            "This enrollment is not eligible for a certificate: "
            + " ".join(result.blocking_reasons)
        )
    if template.content_status != ContentStatus.ACTIVE:
        raise ValueError(
            "Only an active certificate template can issue certificates."
        )

    program = enrollment.batch.program
    certificate = Certificate(
        enrollment=enrollment,
        template=template,
        certificate_number=next_certificate_number(program.program_code),
        verification_code=secrets.token_urlsafe(16),
        student_name_snapshot=enrollment.student.full_name,
        program_name_snapshot=program.name,
        program_code_snapshot=program.program_code,
        campaign_name_snapshot=enrollment.batch.campaign.name,
        batch_name_snapshot=enrollment.batch.name,
        issue_date=timezone.localdate(),
        status=Certificate.Status.VALID,
        issued_by=actor,
    )

    # Render before writing files or creating the database row. A failed
    # renderer therefore cannot leave a partial certificate issuance behind.
    context = build_placeholder_context(enrollment, certificate=certificate, request=request)
    certificate.project_name_snapshot = context.get("project_name", "")
    score = context.get("score", "")
    if score:
        from decimal import Decimal

        certificate.score_snapshot = Decimal(score)

    pdf_bytes, jpg_bytes, qr_bytes = render_certificate_files(
        template=template, context=context
    )
    stem = certificate.certificate_number
    stored_files = []
    try:
        certificate.save(force_insert=True)
        for field_name, filename, content in (
            ("pdf_file", f"{stem}.pdf", pdf_bytes),
            ("jpg_file", f"{stem}.jpg", jpg_bytes),
            ("qr_code", f"{stem}-qr.png", qr_bytes),
        ):
            file_field = getattr(certificate, field_name)
            file_field.save(filename, ContentFile(content), save=False)
            stored_files.append((file_field.storage, file_field.name))
        certificate.save(
            update_fields=[
                "pdf_file",
                "jpg_file",
                "qr_code",
                "project_name_snapshot",
                "score_snapshot",
                "updated_at",
            ]
        )
    except Exception:
        for storage, filename in stored_files:
            try:
                storage.delete(filename)
            except Exception:
                logger.exception(
                    "Failed to clean up incomplete certificate file %s.",
                    filename,
                )
        raise

    enrollment.certificate_status = "ISSUED"
    enrollment.save(update_fields=["certificate_status", "updated_at"])

    log_audit(
        action="CERTIFICATE_ISSUED",
        request=request,
        user=actor,
        entity=certificate,
        description=(
            f"Certificate {certificate.certificate_number} issued to "
            f"'{certificate.student_name_snapshot}' for enrollment "
            f"{enrollment.enrollment_number}."
        ),
        new_value={
            "certificate_number": certificate.certificate_number,
            "status": certificate.status,
        },
    )
    emit_workflow_event(
        WorkflowEvent.CERTIFICATE_ISSUED,
        recipient=enrollment.student.user.email,
        subject="Your certificate is ready",
        message=(
            f"Hello {enrollment.student.full_name},\n\n"
            f"Congratulations! Your certificate "
            f"({certificate.certificate_number}) for "
            f"{certificate.program_name_snapshot} has been issued.\n"
            f"Verify it any time at "
            f"{context['verification_url']}\n\n- The CodeAxis team"
        ),
        context=context,
        attachments=_certificate_attachments(certificate),
        notification_recipient=enrollment.student.user,
        notification_link=reverse("certificates:my_certificates"),
        request=request,
    )
    return certificate


def _certificate_attachments(certificate) -> list:
    """(filename, bytes, mimetype) triples for the issued certificate files."""
    attachments = []
    try:
        if certificate.pdf_file:
            attachments.append(
                (
                    f"{certificate.certificate_number}.pdf",
                    certificate.pdf_file.open("rb").read(),
                    "application/pdf",
                )
            )
        if certificate.jpg_file:
            attachments.append(
                (
                    f"{certificate.certificate_number}.jpg",
                    certificate.jpg_file.open("rb").read(),
                    "image/jpeg",
                )
            )
        if certificate.qr_code:
            attachments.append(
                (
                    f"{certificate.certificate_number}-qr.png",
                    certificate.qr_code.open("rb").read(),
                    "image/png",
                )
            )
    except Exception:
        logger.exception(
            "Failed to attach certificate files for %s.",
            certificate.certificate_number,
        )
    return attachments


@transaction.atomic
def revoke_certificate(
    certificate: Certificate, *, reason: str, actor=None, request=None
) -> Certificate:
    """Revoke a VALID certificate. Reason required."""
    if certificate.status != Certificate.Status.VALID:
        raise ValueError("Only a valid certificate can be revoked.")
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("A revocation reason is required.")

    certificate.status = Certificate.Status.REVOKED
    certificate.revoked_at = timezone.now()
    certificate.revoked_by = actor
    certificate.revocation_reason = reason
    certificate.save(
        update_fields=[
            "status",
            "revoked_at",
            "revoked_by",
            "revocation_reason",
            "updated_at",
        ]
    )

    enrollment = certificate.enrollment
    enrollment.certificate_status = "REVOKED"
    enrollment.save(update_fields=["certificate_status", "updated_at"])

    log_audit(
        action="CERTIFICATE_REVOKED",
        request=request,
        user=actor,
        entity=certificate,
        description=(
            f"Certificate {certificate.certificate_number} revoked: {reason}"
        ),
        old_value={"status": Certificate.Status.VALID},
        new_value={"status": Certificate.Status.REVOKED, "reason": reason},
    )
    emit_workflow_event(
        WorkflowEvent.CERTIFICATE_REVOKED,
        recipient=enrollment.student.user.email,
        subject="Certificate revoked",
        message=(
            f"Hello {enrollment.student.full_name},\n\n"
            f"Your certificate {certificate.certificate_number} has been "
            f"revoked.\n\nReason: {reason}\n\n- The CodeAxis team"
        ),
        context={
            "student_name": enrollment.student.full_name,
            "certificate_number": certificate.certificate_number,
            "program_name": certificate.program_name_snapshot,
            "reason": reason,
        },
        notification_recipient=enrollment.student.user,
        notification_link=reverse("certificates:my_certificates"),
        request=request,
    )
    return certificate


@transaction.atomic
def reissue_certificate(
    certificate: Certificate,
    *,
    template: CertificateTemplate | None = None,
    actor=None,
    request=None,
) -> Certificate:
    """Reissue: the old certificate becomes REISSUED and a fresh VALID
    certificate is rendered (optionally from a different template)."""
    if certificate.status not in (
        Certificate.Status.VALID,
        Certificate.Status.REVOKED,
    ):
        raise ValueError(
            "Only valid or revoked certificates can be reissued."
        )
    template = template or certificate.template
    if template.content_status != ContentStatus.ACTIVE:
        raise ValueError(
            "Only an active certificate template can issue certificates."
        )

    certificate.status = Certificate.Status.REISSUED
    certificate.save(update_fields=["status", "updated_at"])

    enrollment = certificate.enrollment
    new_certificate = issue_certificate(
        enrollment, template=template, actor=actor, request=request
    )
    new_certificate.reissued_by_certificate = certificate
    new_certificate.save(update_fields=["reissued_by_certificate", "updated_at"])

    log_audit(
        action="CERTIFICATE_REISSUED",
        request=request,
        user=actor,
        entity=new_certificate,
        description=(
            f"Certificate {certificate.certificate_number} reissued as "
            f"{new_certificate.certificate_number}."
        ),
        old_value={"certificate_number": certificate.certificate_number},
        new_value={"certificate_number": new_certificate.certificate_number},
    )
    emit_workflow_event(
        WorkflowEvent.CERTIFICATE_REISSUED,
        recipient=enrollment.student.user.email,
        subject="Certificate reissued",
        message=(
            f"Hello {enrollment.student.full_name},\n\n"
            f"Your certificate has been reissued. "
            f"New certificate number: "
            f"{new_certificate.certificate_number}.\n\n- The CodeAxis team"
        ),
        context={
            "student_name": enrollment.student.full_name,
            "certificate_number": new_certificate.certificate_number,
            "old_certificate_number": certificate.certificate_number,
            "program_name": new_certificate.program_name_snapshot,
        },
        attachments=_certificate_attachments(new_certificate),
        notification_recipient=enrollment.student.user,
        notification_link=reverse("certificates:my_certificates"),
        request=request,
    )
    return new_certificate


@transaction.atomic
def transition_template(
    template: CertificateTemplate,
    action: str,
    *,
    actor=None,
    reason: str = "",
    request=None,
) -> CertificateTemplate:
    """Apply a lifecycle action to a certificate template."""
    if action not in TEMPLATE_TRANSITIONS:
        raise ValueError(f"Unknown certificate template action '{action}'.")
    allowed_sources, target, audit_action = TEMPLATE_TRANSITIONS[action]
    old_status = template.content_status
    if template.content_status not in allowed_sources:
        raise ValueError(
            f"A {template.get_content_status_display().lower()} template "
            f"cannot be {TEMPLATE_PAST_TENSE[action]}."
        )
    template.content_status = target
    update_fields = ["content_status", "updated_at"]
    if action == "approve":
        template.approved_by = actor
        template.approved_at = timezone.now()
        update_fields += ["approved_by", "approved_at"]
    template.save(update_fields=update_fields)
    log_audit(
        action=audit_action,
        request=request,
        user=actor,
        entity=template,
        description=(
            f"Certificate template '{template.template_code}' "
            f"{target.replace('_', ' ').lower()}."
            + (f" Reason: {reason}" if reason else "")
        ),
        old_value={"content_status": old_status},
        new_value={"content_status": target, "reason": reason},
    )
    return template


def _template_preview_context() -> dict:
    """Sample student details shared by JPG and PDF template previews."""
    demo_context = {
        "student_name": "Sample Student",
        "college_name": "Sample University",
        "program_name": "Sample Program",
        "campaign_name": "Sample Campaign",
        "batch_name": "Sample Batch",
        "project_name": "Sample Project",
        "start_date": "01 Jan 2026",
        "end_date": "28 Feb 2026",
        "duration": "01 Jan 2026 - 28 Feb 2026",
        "duration_days": "59",
        "score": "92",
        "issue_date": f"{timezone.localdate():%d %b %Y}",
        "certificate_number": "CA-2026-DEMO-00001",
        "verification_url": "https://example.com/verify-certificate/?code=demo",
    }
    return demo_context


def render_template_preview_files(template: CertificateTemplate) -> tuple[bytes, bytes]:
    """Return a sample PDF and its matching JPG without issuing a certificate."""
    pdf_bytes, jpg_bytes, _qr_bytes = render_certificate_files(
        template=template,
        context=_template_preview_context(),
    )
    return pdf_bytes, jpg_bytes


def render_template_preview(template: CertificateTemplate) -> bytes:
    """Render the existing demo-JPG preview route without issuing a certificate."""
    _pdf_bytes, jpg_bytes = render_template_preview_files(template)
    return jpg_bytes


# Re-export for templates/views.
__all__ = [
    "EligibilityResult",
    "build_placeholder_context",
    "certificate_eligibility",
    "eligible_enrollments_queryset",
    "issue_certificate",
    "next_certificate_number",
    "reissue_certificate",
    "render_template_preview",
    "revoke_certificate",
    "transition_template",
    "render_template_preview_files",
    "resolve_placeholders",
]
