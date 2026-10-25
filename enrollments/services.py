"""Application lifecycle and enrollment confirmation services (spec 10).

Flow: submit -> (under review) -> approved (enrollment confirmed with price
snapshots) / rejected / waitlisted / withdrawn. Capacity is enforced at
submission (auto-waitlist) and again at approval.
"""
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from audit.services import log_audit
from campaigns.services import batch_enrollment_eligibility
from notifications.services import WorkflowEvent, emit_workflow_event
from pricing.services import PriceNotConfigured, calculate_price
from students.models import StudentProfile

from .models import (
    OPEN_APPLICATION_STATUSES,
    Enrollment,
    InternshipApplication,
)

OPEN_APPLICATION_SET = set(OPEN_APPLICATION_STATUSES)

# Statuses a student may withdraw themselves from (approval is terminal).
WITHDRAWABLE_STATUSES = {
    InternshipApplication.Status.SUBMITTED,
    InternshipApplication.Status.UNDER_REVIEW,
    InternshipApplication.Status.WAITLISTED,
}


def next_application_number() -> str:
    """Unique per-year application number (e.g. APP-2026-00001)."""
    year = timezone.now().year
    prefix = f"APP-{year}-"
    last = (
        InternshipApplication.objects.filter(
            application_number__startswith=prefix
        )
        .order_by("-application_number")
        .values_list("application_number", flat=True)
        .first()
    )
    sequence = int(last.rsplit("-", 1)[-1]) + 1 if last else 1
    return f"{prefix}{sequence:05d}"


def next_enrollment_number() -> str:
    """Unique per-year enrollment number (e.g. ENR-2026-00001)."""
    year = timezone.now().year
    prefix = f"ENR-{year}-"
    last = (
        Enrollment.objects.filter(enrollment_number__startswith=prefix)
        .order_by("-enrollment_number")
        .values_list("enrollment_number", flat=True)
        .first()
    )
    sequence = int(last.rsplit("-", 1)[-1]) + 1 if last else 1
    return f"{prefix}{sequence:05d}"


def _existing_open_application(student, batch) -> InternshipApplication | None:
    return (
        InternshipApplication.objects.filter(
            student=student, batch=batch, status__in=OPEN_APPLICATION_STATUSES
        )
        .order_by("-created_at")
        .first()
    )


def _existing_enrollment(student, batch) -> Enrollment | None:
    from .models import SEAT_HOLDING_STATUSES

    return (
        Enrollment.objects.filter(
            student=student, batch=batch, status__in=SEAT_HOLDING_STATUSES
        )
        .order_by("-created_at")
        .first()
    )


@transaction.atomic
def submit_application(
    *,
    student: StudentProfile,
    batch,
    statement: str,
    supporting_document=None,
    request=None,
) -> InternshipApplication:
    """Create a SUBMITTED application (or WAITLISTED when the batch is
    full but accepts a waitlist). Raises ValueError when blocked."""
    if student.status != StudentProfile.Status.ACTIVE:
        raise ValueError(
            "Only activated students can apply. Your profile is "
            f"{student.get_status_display().lower()}."
        )
    if _existing_enrollment(student, batch):
        raise ValueError("You are already enrolled in this batch.")
    if _existing_open_application(student, batch):
        raise ValueError("You already have an open application for this batch.")

    eligibility = batch_enrollment_eligibility(batch)
    if not eligibility.allowed:
        if eligibility.waitlist_available:
            status = InternshipApplication.Status.WAITLISTED
        else:
            raise ValueError(eligibility.reason)
    else:
        status = InternshipApplication.Status.SUBMITTED

    application = InternshipApplication.objects.create(
        student=student,
        batch=batch,
        application_number=next_application_number(),
        statement=statement.strip(),
        supporting_document=supporting_document,
        status=status,
    )

    log_audit(
        action="APPLICATION_SUBMITTED",
        request=request,
        user=student.user,
        entity=application,
        description=(
            f"Application {application.application_number} submitted for "
            f"batch '{batch.name}'"
            + (" (waitlisted: batch full)." if status == "WAITLISTED" else ".")
        ),
        new_value={"status": status, "batch": batch.batch_code},
    )
    return application


def withdraw_application(
    application: InternshipApplication, *, actor=None, request=None
) -> InternshipApplication:
    """Student withdraws their own open application."""
    if application.status not in WITHDRAWABLE_STATUSES:
        raise ValueError(
            f"A {application.get_status_display().lower()} application cannot "
            "be withdrawn."
        )
    application.status = InternshipApplication.Status.WITHDRAWN
    application.save(update_fields=["status", "updated_at"])
    log_audit(
        action="APPLICATION_WITHDRAWN",
        request=request,
        user=actor,
        entity=application,
        description=f"Application {application.application_number} withdrawn.",
        old_value={"status": "OPEN"},
        new_value={"status": "WITHDRAWN"},
    )
    return application


def start_review(
    application: InternshipApplication, *, actor=None, request=None
) -> InternshipApplication:
    if application.status not in (
        InternshipApplication.Status.SUBMITTED,
        InternshipApplication.Status.WAITLISTED,
    ):
        raise ValueError(
            f"An application that is {application.get_status_display().lower()} "
            "cannot move to under review."
        )
    application.status = InternshipApplication.Status.UNDER_REVIEW
    application.reviewed_by = actor
    application.save(update_fields=["status", "reviewed_by", "updated_at"])
    log_audit(
        action="APPLICATION_UNDER_REVIEW",
        request=request,
        user=actor,
        entity=application,
        description=f"Application {application.application_number} under review.",
        old_value={"status": "OPEN_OR_WAITLISTED"},
        new_value={"status": "UNDER_REVIEW"},
    )
    return application


@transaction.atomic
def approve_application(
    application: InternshipApplication, *, actor=None, request=None
) -> Enrollment:
    """Approve an application and confirm the enrollment with price
    snapshots. Capacity is re-checked (but not the registration window:
    reviewing may happen after it closes)."""
    if application.status not in (
        InternshipApplication.Status.SUBMITTED,
        InternshipApplication.Status.UNDER_REVIEW,
        InternshipApplication.Status.WAITLISTED,
    ):
        raise ValueError(
            f"A {application.get_status_display().lower()} application cannot "
            "be approved."
        )

    student = application.student
    batch = application.batch

    if _existing_enrollment(student, batch):
        raise ValueError("The student is already enrolled in this batch.")

    eligibility = batch_enrollment_eligibility(batch, enforce_registration_window=False)
    if not eligibility.allowed:
        raise ValueError(f"Cannot confirm enrollment: {eligibility.reason}")

    try:
        quote = calculate_price(batch, student=student)
    except PriceNotConfigured as exc:
        raise ValueError(str(exc)) from exc

    enrollment = Enrollment.objects.create(
        student=student,
        batch=batch,
        application=application,
        enrollment_number=next_enrollment_number(),
        original_price_snapshot=quote.original_price,
        offer_name_snapshot=quote.offer_name,
        discount_snapshot=quote.discount_amount,
        final_price_snapshot=quote.final_price,
        currency_snapshot=quote.currency,
        offer=quote.offer,
        payment_status=(
            Enrollment.PaymentStatus.NOT_REQUIRED
            if quote.is_free
            else Enrollment.PaymentStatus.PENDING
        ),
    )

    if quote.offer is not None:
        quote.offer.usage_count += 1
        quote.offer.save(update_fields=["usage_count", "updated_at"])

    application.status = InternshipApplication.Status.APPROVED
    application.reviewed_by = actor
    application.reviewed_at = timezone.now()
    application.save(
        update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"]
    )

    log_audit(
        action="APPLICATION_APPROVED",
        request=request,
        user=actor,
        entity=application,
        description=(
            f"Application {application.application_number} approved; "
            f"enrollment {enrollment.enrollment_number} confirmed."
        ),
        old_value={"status": "OPEN_OR_WAITLISTED"},
        new_value={
            "status": "APPROVED",
            "enrollment_number": enrollment.enrollment_number,
        },
    )
    log_audit(
        action="ENROLLMENT_CREATED",
        request=request,
        user=actor,
        entity=enrollment,
        description=(
            f"Enrollment {enrollment.enrollment_number} confirmed for "
            f"'{student.full_name}' in batch '{batch.name}' "
            f"(final {enrollment.final_price_snapshot} "
            f"{enrollment.currency_snapshot})."
        ),
        new_value={
            "final_price_snapshot": str(enrollment.final_price_snapshot),
            "offer": enrollment.offer_name_snapshot,
            "payment_status": enrollment.payment_status,
        },
    )
    emit_workflow_event(
        WorkflowEvent.ENROLLMENT_CONFIRMED,
        recipient=student.user.email,
        subject="Enrollment confirmed",
        message=(
            f"Hello {student.full_name},\n\n"
            f"Your enrollment for batch '{batch.name}' is confirmed. "
            f"Enrollment number: {enrollment.enrollment_number}.\n"
            f"Amount due: {enrollment.final_price_snapshot} "
            f"{enrollment.currency_snapshot}"
            + (
                f" (offer applied: {enrollment.offer_name_snapshot})."
                if enrollment.offer_name_snapshot
                else "."
            )
            + "\n\n- The CodeAxis team"
        ),
        context={
            "student_name": student.full_name,
            "batch_name": batch.name,
            "enrollment_number": enrollment.enrollment_number,
            "final_price": str(enrollment.final_price_snapshot),
            "currency": enrollment.currency_snapshot,
            "offer_name": enrollment.offer_name_snapshot or "",
        },
        notification_recipient=student.user,
        notification_link=reverse("enrollments:my_enrollments"),
        request=request,
    )
    return enrollment


def reject_application(
    application: InternshipApplication,
    *,
    actor=None,
    reason: str = "",
    request=None,
) -> InternshipApplication:
    if application.status not in (
        InternshipApplication.Status.SUBMITTED,
        InternshipApplication.Status.UNDER_REVIEW,
        InternshipApplication.Status.WAITLISTED,
    ):
        raise ValueError(
            f"A {application.get_status_display().lower()} application cannot "
            "be rejected."
        )
    application.status = InternshipApplication.Status.REJECTED
    application.reviewed_by = actor
    application.reviewed_at = timezone.now()
    application.review_notes = reason
    application.save(
        update_fields=[
            "status",
            "reviewed_by",
            "reviewed_at",
            "review_notes",
            "updated_at",
        ]
    )
    log_audit(
        action="APPLICATION_REJECTED",
        request=request,
        user=actor,
        entity=application,
        description=f"Application {application.application_number} rejected.",
        old_value={"status": "OPEN_OR_WAITLISTED"},
        new_value={"status": "REJECTED", "reason": reason},
    )
    return application


def waitlist_application(
    application: InternshipApplication,
    *,
    actor=None,
    reason: str = "",
    request=None,
) -> InternshipApplication:
    if application.status not in (
        InternshipApplication.Status.SUBMITTED,
        InternshipApplication.Status.UNDER_REVIEW,
    ):
        raise ValueError(
            f"A {application.get_status_display().lower()} application cannot "
            "be waitlisted."
        )
    application.status = InternshipApplication.Status.WAITLISTED
    application.reviewed_by = actor
    application.review_notes = reason
    application.save(
        update_fields=["status", "reviewed_by", "review_notes", "updated_at"]
    )
    log_audit(
        action="APPLICATION_WAITLISTED",
        request=request,
        user=actor,
        entity=application,
        description=f"Application {application.application_number} waitlisted.",
        old_value={"status": "OPEN"},
        new_value={"status": "WAITLISTED", "reason": reason},
    )
    return application
