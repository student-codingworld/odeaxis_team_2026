"""Student registration and workflow services."""
import logging

from django.db import transaction
from django.utils import timezone

from accounts.models import User
from accounts.services import set_account_status
from audit.services import log_audit
from notifications.services import (
    WorkflowEvent,
    emit_workflow_event,
)

from .models import StudentProfile

logger = logging.getLogger(__name__)


def generate_enrollment_number() -> str:
    """Generate a unique per-year enrollment number (e.g. CA-2026-00001)."""
    year = timezone.now().year
    prefix = f"CA-{year}-"
    last = (
        StudentProfile.objects.filter(enrollment_number__startswith=prefix)
        .order_by("-enrollment_number")
        .values_list("enrollment_number", flat=True)
        .first()
    )
    sequence = int(last.rsplit("-", 1)[-1]) + 1 if last else 1
    return f"{prefix}{sequence:05d}"


@transaction.atomic
def register_student(
    *,
    username: str,
    email: str,
    password: str,
    full_name: str,
    phone_number: str = "",
    current_course_or_qualification: str = "",
    other_course_name: str = "",
    college_name: str = "",
    college_address: str = "",
    academic_year: str = "",
    semester: str = "",
    branch=None,
    profile_photo=None,
    request=None,
):
    """Create a STUDENT user + PENDING profile. Returns (user, profile)."""
    if User.objects.filter(email__iexact=email).exists():
        raise ValueError("An account with this email already exists.")
    if User.objects.filter(username__iexact=username).exists():
        raise ValueError("This username is already taken.")

    user = User.objects.create_user(
        username=username,
        email=email,
        password=password,
        first_name=full_name.split(" ", 1)[0] if full_name else "",
        last_name=full_name.split(" ", 1)[1] if full_name and " " in full_name else "",
        role=User.Role.STUDENT,
    )
    profile = StudentProfile.objects.create(
        user=user,
        full_name=full_name,
        phone_number=phone_number,
        current_course_or_qualification=current_course_or_qualification,
        other_course_name=other_course_name,
        college_name=college_name,
        college_address=college_address,
        academic_year=academic_year,
        semester=semester,
        branch=branch,
        profile_photo=profile_photo,
        status=StudentProfile.Status.PENDING,
    )
    profile.full_clean()

    log_audit(
        action="STUDENT_REGISTERED",
        request=request,
        user=user,
        entity=profile,
        description=f"Student '{full_name}' registered and is pending activation.",
        new_value={
            "email": email,
            "qualification": current_course_or_qualification,
            "status": profile.status,
        },
    )
    emit_workflow_event(
        WorkflowEvent.REGISTRATION_RECEIVED,
        recipient=user.email,
        subject="Registration received",
        message=(
            f"Hello {full_name},\n\n"
            "We have received your CodeAxis registration. Your account is "
            "pending administrator activation. You will receive an email once "
            "it is reviewed.\n\n- The CodeAxis team"
        ),
        context={"student_name": full_name},
        notification_recipient=user,
        request=request,
    )
    return user, profile


@transaction.atomic
def activate_student(profile: StudentProfile, *, actor, request=None) -> StudentProfile:
    """Activate a PENDING/REJECTED/SUSPENDED profile and assign an
    enrollment number."""
    if profile.status == StudentProfile.Status.ACTIVE:
        raise ValueError("This profile is already active.")

    old_status = profile.status
    profile.status = StudentProfile.Status.ACTIVE
    profile.status_reason = ""
    profile.activated_by = actor
    profile.activated_at = timezone.now()
    if not profile.enrollment_number:
        profile.enrollment_number = generate_enrollment_number()
    profile.save()

    if profile.user.account_status != User.AccountStatus.ACTIVE:
        set_account_status(
            profile.user, User.AccountStatus.ACTIVE, actor=actor, request=request
        )

    log_audit(
        action="STUDENT_ACTIVATED",
        request=request,
        user=actor,
        entity=profile,
        description=(
            f"Student '{profile.full_name}' activated "
            f"(enrollment {profile.enrollment_number})."
        ),
        old_value={"status": old_status},
        new_value={"status": "ACTIVE"},
    )
    emit_workflow_event(
        WorkflowEvent.STUDENT_ACTIVATED,
        recipient=profile.user.email,
        subject="Registration approved",
        message=(
            f"Hello {profile.full_name},\n\n"
            "Your CodeAxis registration has been approved. Your enrollment "
            f"number is {profile.enrollment_number}. You can now enroll in "
            "open internship campaigns.\n\n- The CodeAxis team"
        ),
        context={
            "student_name": profile.full_name,
            "enrollment_number": profile.enrollment_number,
        },
        notification_recipient=profile.user,
        request=request,
    )
    return profile


@transaction.atomic
def reject_student(
    profile: StudentProfile, *, actor, reason: str = "", request=None
) -> StudentProfile:
    """Reject a registration; the user can no longer sign in."""
    old_status = profile.status
    profile.status = StudentProfile.Status.REJECT
    profile.status_reason = reason
    profile.save(update_fields=["status", "status_reason", "updated_at"])

    set_account_status(
        profile.user, User.AccountStatus.INACTIVE, actor=actor, request=request
    )

    log_audit(
        action="STUDENT_REJECTED",
        request=request,
        user=actor,
        entity=profile,
        description=f"Student '{profile.full_name}' registration rejected.",
        old_value={"status": old_status},
        new_value={"status": "REJECT", "reason": reason},
    )
    emit_workflow_event(
        WorkflowEvent.REGISTRATION_REJECTED,
        recipient=profile.user.email,
        subject="Registration rejected",
        message=(
            f"Hello {profile.full_name},\n\n"
            "Your CodeAxis registration was not approved"
            + (f" for the following reason: {reason}" if reason else "")
            + ". You may contact support for clarification.\n\n- The CodeAxis team"
        ),
        context={"student_name": profile.full_name, "reason": reason},
        notification_recipient=profile.user,
        request=request,
    )
    return profile


@transaction.atomic
def suspend_student(
    profile: StudentProfile, *, actor, reason: str = "", request=None
) -> StudentProfile:
    """Suspend an ACTIVE student; sessions are revoked."""
    profile.status = StudentProfile.Status.SUSPENDED
    profile.status_reason = reason
    profile.save(update_fields=["status", "status_reason", "updated_at"])

    set_account_status(
        profile.user, User.AccountStatus.SUSPENDED, actor=actor, request=request
    )

    log_audit(
        action="STUDENT_SUSPENDED",
        request=request,
        user=actor,
        entity=profile,
        description=f"Student '{profile.full_name}' suspended.",
        new_value={"status": "SUSPENDED", "reason": reason},
    )
    return profile


@transaction.atomic
def reinstate_student(
    profile: StudentProfile, *, actor, request=None
) -> StudentProfile:
    """Reinstate a SUSPENDED/REJECTED student to ACTIVE."""
    old_status = profile.status
    profile.status = StudentProfile.Status.ACTIVE
    profile.status_reason = ""
    if not profile.enrollment_number:
        profile.enrollment_number = generate_enrollment_number()
        profile.activated_at = profile.activated_at or timezone.now()
        profile.activated_by = actor
    profile.save()

    set_account_status(
        profile.user, User.AccountStatus.ACTIVE, actor=actor, request=request
    )

    log_audit(
        action="STUDENT_REINSTATED",
        request=request,
        user=actor,
        entity=profile,
        description=f"Student '{profile.full_name}' reinstated to active.",
        old_value={"status": old_status},
        new_value={"status": "ACTIVE"},
    )
    return profile
