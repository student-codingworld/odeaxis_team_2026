"""Payment lifecycle services (spec section 13).

Rules enforced here:
- free enrollments never need a payment (NOT_REQUIRED, no record)
- the payment record snapshots the enrollment's price at creation time
- uploading a proof never auto-verifies payment
- verification is a manual administrator action
- duplicate transaction references are detected
- the enrollment's payment_status always mirrors the payment status

Also hosts the certification payment notification (payment-notification
spec): eligibility-checked automatic/manual sending of the payment request
email with the real configured QR image attached.
"""
import logging
import os
import urllib.request
from decimal import Decimal
from io import BytesIO
from urllib.parse import urljoin

from django.conf import settings
from django.contrib.staticfiles import finders
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from audit.models import AuditLog
from audit.services import log_audit
from certificates.services import certification_payment_eligibility
from enrollments.models import Enrollment
from examinations.models import ExamAttempt
from notifications.services import (
    EmailDeliveryLog,
    WorkflowEvent,
    emit_workflow_event,
)
from projects.models import ProjectAllocation

from .models import Payment

PROOF_ALLOWED_EXTENSIONS = ("pdf", "jpg", "jpeg", "png")
PROOF_MAX_SIZE_MB = 5

# Statuses from which a student may (re)submit proof.
RESUBMITTABLE_STATUSES = (
    Payment.Status.PENDING,
    Payment.Status.REJECTED,
    Payment.Status.FAILED,
)
# Statuses an administrator may decide on (verify or reject).
DECIDABLE_STATUSES = (
    Payment.Status.SUBMITTED,
    Payment.Status.UNDER_REVIEW,
)


def payment_eligibility(enrollment) -> tuple[bool, str]:
    """Whether a payment record may be created for this enrollment."""
    if enrollment.payment_status == Enrollment.PaymentStatus.NOT_REQUIRED:
        return False, "NOT_REQUIRED"
    if enrollment.status not in (
        Enrollment.Status.ACTIVE,
        Enrollment.Status.COMPLETED,
    ):
        return False, "ENROLLMENT_NOT_ACTIVE"
    if enrollment.payment_status == Enrollment.PaymentStatus.VERIFIED:
        return False, "ALREADY_VERIFIED"
    return True, "ELIGIBLE"


def _validate_proof_file(proof) -> None:
    """Extension + size validation for the uploaded proof file."""
    name = (proof.name or "").lower()
    extension = os.path.splitext(name)[1].lstrip(".")
    if extension not in PROOF_ALLOWED_EXTENSIONS:
        allowed = ", ".join(PROOF_ALLOWED_EXTENSIONS)
        raise ValueError(
            f"Unsupported proof file type '.{extension or 'unknown'}'. "
            f"Accepted types: {allowed}."
        )
    if proof.size > PROOF_MAX_SIZE_MB * 1024 * 1024:
        raise ValueError(
            f"Proof file is too large (max {PROOF_MAX_SIZE_MB} MB)."
        )


def _payment_instructions_email(payment: Payment, *, request=None) -> None:
    enrollment = payment.enrollment
    subject = "Payment instructions"
    message = (
        f"Hello {enrollment.student.full_name},\n\n"
        f"Amount due for batch '{enrollment.batch.name}': "
        f"{payment.final_amount} {payment.currency}."
    )
    from django.conf import settings

    if settings.PAYMENT_INSTRUCTIONS:
        message += f"\n\n{settings.PAYMENT_INSTRUCTIONS}"
    if settings.PAYMENT_QR_IMAGE_URL:
        message += f"\n\nPayment QR: {settings.PAYMENT_QR_IMAGE_URL}"
    message += (
        "\n\nUpload your payment proof from My payments on your dashboard."
        "\n\n- The CodeAxis team"
    )
    emit_workflow_event(
        WorkflowEvent.PAYMENT_INSTRUCTIONS,
        recipient=enrollment.student.user.email,
        subject=subject,
        message=message,
        context={
            "student_name": enrollment.student.full_name,
            "batch_name": enrollment.batch.name,
            "final_amount": str(payment.final_amount),
            "currency": payment.currency,
            "payment_instructions": settings.PAYMENT_INSTRUCTIONS or "",
            "payment_qr_url": settings.PAYMENT_QR_IMAGE_URL or "",
        },
        notification_recipient=enrollment.student.user,
        notification_link=reverse("payments:my_payments"),
        request=request,
    )


@transaction.atomic
def get_or_create_payment(enrollment, *, request=None) -> Payment:
    """Return the enrollment's payment record, creating it (with the
    enrollment's price snapshots) on first use.

    Free enrollments never get a payment record. The PAYMENT_INSTRUCTIONS
    email (with the configured QR/instructions) is emitted once, when the
    record is first created.
    """
    eligible, reason = payment_eligibility(enrollment)
    if reason == "NOT_REQUIRED" or enrollment.is_free:
        raise ValueError(
            "This enrollment is free - no payment is required."
        )
    if reason == "ALREADY_VERIFIED":
        existing = Payment.objects.filter(enrollment=enrollment).first()
        if existing is not None:
            return existing
        raise ValueError("This enrollment's payment is already verified.")
    if reason == "ENROLLMENT_NOT_ACTIVE":
        raise ValueError(
            "Payments can only be managed for active or completed enrollments."
        )

    existing = Payment.objects.filter(enrollment=enrollment).first()
    if existing is not None:
        return existing

    payment = Payment.objects.create(
        enrollment=enrollment,
        original_amount=enrollment.original_price_snapshot,
        discount_amount=enrollment.discount_snapshot,
        final_amount=enrollment.final_price_snapshot,
        currency=enrollment.currency_snapshot,
        status=Payment.Status.PENDING,
    )
    log_audit(
        action="PAYMENT_CREATED",
        request=request,
        user=None,
        entity=payment,
        description=(
            f"Payment record created for enrollment "
            f"{enrollment.enrollment_number} "
            f"(due {payment.final_amount} {payment.currency})."
        ),
        new_value={
            "final_amount": str(payment.final_amount),
            "currency": payment.currency,
        },
    )
    _payment_instructions_email(payment, request=request)
    return payment


@transaction.atomic
def submit_payment_proof(
    payment: Payment,
    *,
    transaction_id: str,
    payment_method: str,
    payment_proof,
    payment_reference: str = "",
    amount_paid: Decimal | None = None,
    actor=None,
    request=None,
) -> Payment:
    """Record (or correct) a proof submission. Never verifies the payment.

    Moves PENDING/REJECTED/FAILED -> SUBMITTED and mirrors the status onto
    the enrollment. Duplicate transaction references (used by any other
    payment) are rejected.
    """
    if payment.status not in RESUBMITTABLE_STATUSES:
        raise ValueError(
            "Proof cannot be submitted while the payment is "
            f"{payment.get_status_display().lower()}."
        )

    transaction_id = (transaction_id or "").strip()
    if not transaction_id:
        raise ValueError("A transaction reference is required.")
    if not (payment_method or "").strip():
        raise ValueError("A payment method is required.")
    if payment_proof is None:
        raise ValueError("A payment proof file is required.")
    _validate_proof_file(payment_proof)

    paid = amount_paid if amount_paid is not None else payment.final_amount
    if paid < payment.final_amount:
        raise ValueError(
            f"Amount paid ({paid}) is less than the amount due "
            f"({payment.final_amount} {payment.currency})."
        )

    duplicate = (
        Payment.objects.filter(transaction_id=transaction_id)
        .exclude(pk=payment.pk)
        .exists()
    )
    if duplicate:
        raise ValueError(
            "That transaction reference has already been used by another "
            "payment."
        )

    payment.transaction_id = transaction_id
    payment.payment_method = payment_method
    payment.payment_reference = (payment_reference or "").strip()
    payment.payment_proof = payment_proof
    payment.amount_paid = paid
    payment.submitted_at = timezone.now()
    payment.status = Payment.Status.SUBMITTED
    payment.rejection_reason = ""
    try:
        with transaction.atomic():
            payment.save()
    except IntegrityError as exc:
        raise ValueError(
            "That transaction reference has already been used by another "
            "payment."
        ) from exc

    enrollment = payment.enrollment
    enrollment.payment_status = Enrollment.PaymentStatus.SUBMITTED
    enrollment.save(update_fields=["payment_status", "updated_at"])

    log_audit(
        action="PAYMENT_PROOF_SUBMITTED",
        request=request,
        user=actor,
        entity=payment,
        description=(
            f"Payment proof submitted for enrollment "
            f"{enrollment.enrollment_number} "
            f"(transaction {transaction_id})."
        ),
        new_value={
            "status": Payment.Status.SUBMITTED,
            "transaction_id": transaction_id,
            "amount_paid": str(paid),
        },
    )
    emit_workflow_event(
        WorkflowEvent.PAYMENT_PROOF_RECEIVED,
        recipient=enrollment.student.user.email,
        subject="Payment proof received",
        message=(
            f"Hello {enrollment.student.full_name},\n\n"
            f"We received your payment proof for enrollment "
            f"{enrollment.enrollment_number} (transaction {transaction_id}). "
            f"Our team will verify it shortly - verification is manual and "
            f"may take 1-2 working days.\n\n- The CodeAxis team"
        ),
        context={
            "student_name": enrollment.student.full_name,
            "enrollment_number": enrollment.enrollment_number,
            "transaction_id": transaction_id,
        },
        notification_recipient=enrollment.student.user,
        notification_link=reverse("payments:my_payments"),
        request=request,
    )
    return payment


@transaction.atomic
def start_payment_review(
    payment: Payment, *, actor=None, request=None
) -> Payment:
    """Move SUBMITTED -> UNDER_REVIEW (administrator opened the file)."""
    if payment.status != Payment.Status.SUBMITTED:
        raise ValueError(
            "Only submitted payments can be moved under review."
        )
    payment.status = Payment.Status.UNDER_REVIEW
    payment.save(update_fields=["status", "updated_at"])
    log_audit(
        action="PAYMENT_UNDER_REVIEW",
        request=request,
        user=actor,
        entity=payment,
        description=(
            f"Payment for enrollment "
            f"{payment.enrollment.enrollment_number} under review."
        ),
        old_value={"status": Payment.Status.SUBMITTED},
        new_value={"status": Payment.Status.UNDER_REVIEW},
    )
    return payment


@transaction.atomic
def verify_payment(
    payment: Payment, *, actor=None, request=None
) -> Payment:
    """Manually verify a submitted/under-review payment.

    This is the only path to VERIFIED; proof uploads never call it.
    """
    if payment.status not in DECIDABLE_STATUSES:
        raise ValueError(
            "Only submitted or under-review payments can be verified."
        )
    if payment.amount_paid < payment.final_amount:
        raise ValueError(
            f"Amount paid ({payment.amount_paid}) is less than the amount "
            f"due ({payment.final_amount} {payment.currency})."
        )

    payment.status = Payment.Status.VERIFIED
    payment.verified_by = actor
    payment.verified_at = timezone.now()
    payment.save(update_fields=["status", "verified_by", "verified_at", "updated_at"])

    enrollment = payment.enrollment
    enrollment.payment_status = Enrollment.PaymentStatus.VERIFIED
    enrollment.save(update_fields=["payment_status", "updated_at"])

    log_audit(
        action="PAYMENT_VERIFIED",
        request=request,
        user=actor,
        entity=payment,
        description=(
            f"Payment for enrollment "
            f"{enrollment.enrollment_number} verified "
            f"({payment.amount_paid} {payment.currency})."
        ),
        old_value={"status": payment.get_status_display()},
        new_value={"status": Payment.Status.VERIFIED},
    )
    emit_workflow_event(
        WorkflowEvent.PAYMENT_VERIFIED,
        recipient=enrollment.student.user.email,
        subject="Payment verified",
        message=(
            f"Hello {enrollment.student.full_name},\n\n"
            f"Your payment for enrollment {enrollment.enrollment_number} "
            f"has been verified ({payment.amount_paid} {payment.currency}). "
            f"Your certificate eligibility has been updated.\n\n"
            f"- The CodeAxis team"
        ),
        context={
            "student_name": enrollment.student.full_name,
            "enrollment_number": enrollment.enrollment_number,
            "amount_paid": str(payment.amount_paid),
            "currency": payment.currency,
        },
        notification_recipient=enrollment.student.user,
        notification_link=reverse("payments:my_payments"),
        request=request,
    )
    # Ambassador reward hook: exception-isolated so a reward failure never
    # rolls back or duplicates the verified payment. The reward service is
    # idempotent and safe to re-invoke from other milestone events.
    try:
        from ambassadors.services import process_referral_rewards

        process_referral_rewards(enrollment, actor=actor, request=request)
    except Exception:
        import logging

        logging.getLogger(__name__).exception(
            "Ambassador reward hook failed after payment verification for enrollment %s",
            enrollment.pk,
        )
    return payment


@transaction.atomic
def reject_payment(
    payment: Payment, *, reason: str, actor=None, request=None
) -> Payment:
    """Reject a submitted/under-review payment with a required reason.

    The student can then upload a corrected proof.
    """
    if payment.status not in DECIDABLE_STATUSES:
        raise ValueError(
            "Only submitted or under-review payments can be rejected."
        )
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("A rejection reason is required.")

    payment.status = Payment.Status.REJECTED
    payment.rejection_reason = reason
    payment.save(update_fields=["status", "rejection_reason", "updated_at"])

    enrollment = payment.enrollment
    enrollment.payment_status = Enrollment.PaymentStatus.REJECTED
    enrollment.save(update_fields=["payment_status", "updated_at"])

    log_audit(
        action="PAYMENT_REJECTED",
        request=request,
        user=actor,
        entity=payment,
        description=(
            f"Payment for enrollment "
            f"{enrollment.enrollment_number} rejected: {reason}"
        ),
        old_value={"status": payment.get_status_display()},
        new_value={"status": Payment.Status.REJECTED, "reason": reason},
    )
    emit_workflow_event(
        WorkflowEvent.PAYMENT_REJECTED,
        recipient=enrollment.student.user.email,
        subject="Payment rejected",
        message=(
            f"Hello {enrollment.student.full_name},\n\n"
            f"Your payment for enrollment {enrollment.enrollment_number} "
            f"was rejected.\n\nReason: {reason}\n\n"
            f"You can upload a corrected proof from My payments.\n\n"
            f"- The CodeAxis team"
        ),
        context={
            "student_name": enrollment.student.full_name,
            "enrollment_number": enrollment.enrollment_number,
            "reason": reason,
        },
        notification_recipient=enrollment.student.user,
        notification_link=reverse("payments:my_payments"),
        request=request,
    )
    return payment


# --- Certification payment notification (payment-notification spec) --------

logger = logging.getLogger(__name__)

CERTIFICATION_PAYMENT_SUBJECT = (
    "Your CodeAxis Certification Eligibility Is Confirmed \u2013 "
    "Complete Your Payment"
)
PAYMENT_QR_FILENAME = "codeaxis_payment_qr.png"
DEFAULT_PAYMENT_INSTRUCTIONS = (
    "Pay the certification fee using the CodeAxis payment QR code, then "
    "upload your payment proof from My payments on your dashboard."
)


class PaymentQRImageError(ValueError):
    """The configured payment QR image is missing or unreadable."""


def configured_payment_qr_url() -> str:
    """``PAYMENT_QR_IMAGE_URL`` with inline ``#`` comments stripped."""
    url = (settings.PAYMENT_QR_IMAGE_URL or "").strip()
    if "#" in url:
        url = url.split("#", maxsplit=1)[0].rstrip()
    return url


def _qr_as_png(data: bytes) -> bytes:
    """Validate the QR image and normalise it to PNG bytes.

    The configured asset may carry a ``.png`` name while being JPEG data;
    the email attachment must be a genuine, readable PNG so the filename
    and mimetype always match the content.
    """
    try:
        image = Image.open(BytesIO(data))
        image.load()
    except Exception as exc:
        raise PaymentQRImageError(
            f"The configured payment QR image is not a readable image ({exc})."
        ) from exc
    if image.format == "PNG":
        return data
    if image.mode not in ("RGB", "RGBA", "L", "P"):
        image = image.convert("RGB")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def resolve_payment_qr_image() -> bytes:
    """Load the real configured CodeAxis payment QR image as PNG bytes.

    Resolution order:
    1. A ``/static/...`` path inside ``PAYMENT_QR_IMAGE_URL`` is read from
       the staticfiles finders (the same asset the site serves - no
       network access required).
    2. Any other absolute http(s) URL is downloaded with a short timeout.

    Raises :class:`PaymentQRImageError` with a clear message otherwise.
    Callers must never send the payment email with a missing or broken
    QR image.
    """
    url = configured_payment_qr_url()
    if not url:
        raise PaymentQRImageError(
            "PAYMENT_QR_IMAGE_URL is not configured, so the payment QR "
            "image cannot be attached."
        )

    data = None
    path = url.split("?", 1)[0]
    if "/static/" in path:
        static_name = path.split("/static/", 1)[1].lstrip("/")
        found = finders.find(static_name)
        if found:
            with open(found, "rb") as handle:
                data = handle.read()
    if data is None and url.startswith(("http://", "https://")):
        try:
            with urllib.request.urlopen(url, timeout=10) as response:
                data = response.read()
        except Exception as exc:
            raise PaymentQRImageError(
                "The configured payment QR image could not be downloaded "
                f"({exc})."
            ) from exc
    if not data:
        raise PaymentQRImageError(
            "The configured payment QR image could not be located. Check "
            "PAYMENT_QR_IMAGE_URL and the static asset, then retry."
        )
    return _qr_as_png(data)


def _certification_payment_context(enrollment) -> dict:
    """Dynamic student/program/payment details for the email (no hardcoding)."""
    student = enrollment.student
    batch = enrollment.batch
    passed_attempt = (
        ExamAttempt.objects.filter(
            assignment__enrollment=enrollment, passed=True
        )
        .select_related("assignment__template")
        .order_by("-submitted_at")
        .first()
    )
    approved_allocation = (
        ProjectAllocation.objects.filter(
            enrollment=enrollment,
            status=ProjectAllocation.Status.APPROVED,
        )
        .select_related("project_template")
        .first()
    )
    payment_page_url = urljoin(
        settings.SITE_BASE_URL.rstrip("/") + "/",
        reverse("payments:my_payments"),
    )
    return {
        "student_name": student.full_name,
        "student_email": student.user.email,
        "enrollment_number": enrollment.enrollment_number,
        "program_name": batch.program.name,
        "batch_name": batch.name,
        "project_title": (
            approved_allocation.project_template.title
            if approved_allocation
            else ""
        ),
        "exam_title": (
            passed_attempt.assignment.template.title if passed_attempt else ""
        ),
        "exam_percentage": (
            f"{passed_attempt.percentage:g}" if passed_attempt else ""
        ),
        "final_amount": str(enrollment.final_price_snapshot),
        "currency": enrollment.currency_snapshot,
        "payment_instructions": (
            settings.PAYMENT_INSTRUCTIONS or DEFAULT_PAYMENT_INSTRUCTIONS
        ),
        "payment_qr_url": configured_payment_qr_url(),
        "payment_page_url": payment_page_url,
    }


def _certification_payment_message(context: dict) -> str:
    """Plain-text body (also the fallback when no email template is active)."""
    exam_line = context["exam_title"] or "the certification examination"
    if context["exam_percentage"]:
        exam_line += f" ({context['exam_percentage']}%)"
    qr_line = f"attached as {PAYMENT_QR_FILENAME}"
    if context["payment_qr_url"]:
        qr_line += f", also available at {context['payment_qr_url']}"
    return (
        f"Hello {context['student_name']},\n\n"
        "Congratulations! Your CodeAxis certification eligibility is "
        "confirmed - your project has been approved and you have passed "
        "the certification examination.\n\n"
        f"Enrollment: {context['enrollment_number']}\n"
        f"Registered email: {context['student_email']}\n"
        f"Program: {context['program_name']} ({context['batch_name']})\n"
        f"Project: {context['project_title'] or 'approved'}\n"
        f"Examination: {exam_line} - passed\n\n"
        f"Certification payment due: {context['final_amount']} "
        f"{context['currency']}\n\n"
        "To complete your payment:\n"
        f"1. Scan the CodeAxis payment QR code ({qr_line}).\n"
        "2. Upload your payment proof from My payments on your dashboard: "
        f"{context['payment_page_url']}\n\n"
        f"{context['payment_instructions']}\n\n"
        "- The CodeAxis team"
    )


def _audit_manual_payment_email(
    enrollment, *, actor, request, result_status, description, new_value=None
) -> None:
    log_audit(
        action="CERTIFICATION_PAYMENT_EMAIL",
        request=request,
        user=actor,
        entity=enrollment,
        description=description,
        result_status=result_status,
        new_value=new_value
        or {"sending_method": EmailDeliveryLog.SendingMethod.MANUAL},
    )


def _record_qr_failure(
    enrollment, *, error: str, sending_method, initiated_by
) -> EmailDeliveryLog:
    """Persist a clearly-reported failure when the QR image is unavailable."""
    return EmailDeliveryLog.objects.create(
        event=WorkflowEvent.CERTIFICATION_PAYMENT,
        recipient=enrollment.student.user.email,
        subject=CERTIFICATION_PAYMENT_SUBJECT[:255],
        status=EmailDeliveryLog.Status.FAILED,
        last_error=error[:2000],
        enrollment=enrollment,
        sending_method=sending_method,
        initiated_by=initiated_by,
    )


def send_certification_payment_email(
    enrollment,
    *,
    sending_method: str = EmailDeliveryLog.SendingMethod.AUTOMATIC,
    actor=None,
    request=None,
    allow_duplicate: bool = False,
) -> bool:
    """Send the certification payment email with the real QR image attached.

    Server-side eligibility is always re-checked first. Automatic sends are
    idempotent: at most one delivered email per enrollment (unless
    ``allow_duplicate`` is set, which the administrator resend uses).

    Returns True only after the email backend confirms delivery. Manual
    (administrator) sends raise ``ValueError`` with a user-facing reason on
    any failure so the UI never shows a false success; automatic sends
    never raise.
    """
    automatic = sending_method == EmailDeliveryLog.SendingMethod.AUTOMATIC
    student = enrollment.student

    result = certification_payment_eligibility(enrollment)
    if not result.eligible:
        reason = " ".join(result.blocking_reasons) or "Unknown requirement."
        if automatic:
            return False
        _audit_manual_payment_email(
            enrollment,
            actor=actor,
            request=request,
            result_status=AuditLog.ResultStatus.DENIED,
            description=(
                f"Certification payment email blocked for "
                f"{enrollment.enrollment_number}: {reason}"
            ),
            new_value={"eligible": False, "missing": result.missing},
        )
        raise ValueError(
            "Student is no longer eligible for a certification payment "
            f"email: {reason}"
        )

    if automatic and not allow_duplicate:
        already_sent = EmailDeliveryLog.objects.filter(
            event=WorkflowEvent.CERTIFICATION_PAYMENT,
            enrollment=enrollment,
            status=EmailDeliveryLog.Status.SENT,
        ).exists()
        if already_sent:
            return False

    try:
        qr_bytes = resolve_payment_qr_image()
    except PaymentQRImageError as exc:
        _record_qr_failure(
            enrollment,
            error=str(exc),
            sending_method=sending_method,
            initiated_by=actor,
        )
        if automatic:
            logger.error(
                "Certification payment email for enrollment %s not sent: %s",
                enrollment.enrollment_number,
                exc,
            )
            return False
        _audit_manual_payment_email(
            enrollment,
            actor=actor,
            request=request,
            result_status=AuditLog.ResultStatus.FAILURE,
            description=(
                f"Certification payment email for "
                f"{enrollment.enrollment_number} failed - QR image "
                f"unavailable: {exc}"
            ),
            new_value={"qr_error": str(exc)[:500]},
        )
        raise

    context = _certification_payment_context(enrollment)
    success = emit_workflow_event(
        WorkflowEvent.CERTIFICATION_PAYMENT,
        recipient=student.user.email,
        subject=CERTIFICATION_PAYMENT_SUBJECT,
        message=_certification_payment_message(context),
        context=context,
        attachments=[(PAYMENT_QR_FILENAME, qr_bytes, "image/png")],
        notification_recipient=student.user,
        notification_message=(
            f"You are eligible for certification. Complete your payment of "
            f"{context['final_amount']} {context['currency']} to receive "
            f"your certificate."
        ),
        notification_link=reverse("payments:my_payments"),
        enrollment=enrollment,
        sending_method=sending_method,
        initiated_by=actor,
        request=request,
    )
    if automatic:
        return success

    if success:
        _audit_manual_payment_email(
            enrollment,
            actor=actor,
            request=request,
            result_status=AuditLog.ResultStatus.SUCCESS,
            description=(
                f"Certification payment email sent to "
                f"{student.user.email} for "
                f"{enrollment.enrollment_number}."
            ),
            new_value={
                "recipient": student.user.email,
                "amount": context["final_amount"],
                "currency": context["currency"],
            },
        )
        return True

    last_error = (
        EmailDeliveryLog.objects.filter(
            event=WorkflowEvent.CERTIFICATION_PAYMENT, enrollment=enrollment
        )
        .order_by("-created_at")
        .values_list("last_error", flat=True)
        .first()
        or "Unknown email backend error."
    )
    _audit_manual_payment_email(
        enrollment,
        actor=actor,
        request=request,
        result_status=AuditLog.ResultStatus.FAILURE,
        description=(
            f"Certification payment email for "
            f"{enrollment.enrollment_number} failed: {last_error}"
        ),
        new_value={"error": last_error[:500]},
    )
    raise ValueError(f"Email sending failed: {last_error}")


def maybe_send_certification_payment_email(enrollment, *, request=None) -> bool:
    """Automatic trigger used after quiz grading and project approval.

    - re-fetches the enrollment so only committed state is evaluated,
    - fires only while the certification payment is still pending,
    - idempotent: never duplicates a delivered notification,
    - never raises, so a notification problem can never affect the
      workflow that triggered it (quiz results, project approvals).
    """
    try:
        fresh = (
            Enrollment.objects.select_related("student__user", "batch__program")
            .filter(pk=enrollment.pk)
            .first()
        )
        if fresh is None:
            return False
        if fresh.payment_status != Enrollment.PaymentStatus.PENDING:
            return False
        return send_certification_payment_email(
            fresh,
            sending_method=EmailDeliveryLog.SendingMethod.AUTOMATIC,
            request=request,
        )
    except Exception:
        logger.exception(
            "Automatic certification payment email failed for enrollment %s",
            getattr(enrollment, "pk", None),
        )
        return False
