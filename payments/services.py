"""Payment lifecycle services (spec section 13).

Rules enforced here:
- free enrollments never need a payment (NOT_REQUIRED, no record)
- the payment record snapshots the enrollment's price at creation time
- uploading a proof never auto-verifies payment
- verification is a manual administrator action
- duplicate transaction references are detected
- the enrollment's payment_status always mirrors the payment status
"""
import os
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from audit.services import log_audit
from enrollments.models import Enrollment
from notifications.services import WorkflowEvent, emit_workflow_event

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
