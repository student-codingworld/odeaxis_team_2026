"""Project content lifecycle, allocation and submission services (spec 11).

DRAFT -> UNDER_REVIEW -> APPROVED -> ACTIVE <-> INACTIVE,
with rejection back to DRAFT and archiving from approved/active/inactive.
Allocations randomly pick an eligible approved+active template for the
student's program, branch, qualification and the administrator-selected
difficulty. Submissions are versioned and validated against the template's
file rules.
"""
import random
from datetime import timedelta

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from audit.services import log_audit
from notifications.services import WorkflowEvent, emit_workflow_event

from .models import (
    OPEN_ALLOCATION_STATUSES,
    ContentStatus,
    ProjectAllocation,
    ProjectSubmission,
    ProjectTemplate,
)

# action -> (allowed source statuses, target status, audit action)
TRANSITIONS = {
    "submit": (
        {ContentStatus.DRAFT},
        ContentStatus.UNDER_REVIEW,
        "PROJECT_SUBMITTED",
    ),
    "approve": (
        {ContentStatus.UNDER_REVIEW},
        ContentStatus.APPROVED,
        "PROJECT_APPROVED",
    ),
    "reject": (
        {ContentStatus.UNDER_REVIEW},
        ContentStatus.DRAFT,
        "PROJECT_REJECTED",
    ),
    "activate": (
        {ContentStatus.APPROVED, ContentStatus.INACTIVE},
        ContentStatus.ACTIVE,
        "PROJECT_ACTIVATED",
    ),
    "deactivate": (
        {ContentStatus.ACTIVE},
        ContentStatus.INACTIVE,
        "PROJECT_DEACTIVATED",
    ),
    "archive": (
        {ContentStatus.APPROVED, ContentStatus.ACTIVE, ContentStatus.INACTIVE},
        ContentStatus.ARCHIVED,
        "PROJECT_ARCHIVED",
    ),
    "revert": (
        {ContentStatus.ARCHIVED},
        ContentStatus.DRAFT,
        "PROJECT_REVERTED",
    ),
}

PAST_TENSE = {
    "submit": "submitted",
    "approve": "approved",
    "reject": "rejected",
    "activate": "activated",
    "deactivate": "deactivated",
    "archive": "archived",
    "revert": "reverted",
}


@transaction.atomic
def transition_project(
    template: ProjectTemplate,
    action: str,
    *,
    actor=None,
    reason: str = "",
    request=None,
) -> ProjectTemplate:
    """Apply a lifecycle action to a project template. Raises ValueError on
    an invalid transition."""
    if action not in TRANSITIONS:
        raise ValueError(f"Unknown project content action '{action}'.")
    allowed_sources, target, audit_action = TRANSITIONS[action]
    old_status = template.content_status
    if template.content_status not in allowed_sources:
        raise ValueError(
            f"A {template.get_content_status_display().lower()} project "
            f"cannot be {PAST_TENSE[action]}."
        )
    template.content_status = target
    if action == "approve":
        template.approved_by = actor
        template.save(
            update_fields=["content_status", "approved_by", "updated_at"]
        )
    else:
        template.save(update_fields=["content_status", "updated_at"])
    log_audit(
        action=audit_action,
        request=request,
        user=actor,
        entity=template,
        description=(
            f"Project template '{template.project_code}' "
            f"{target.replace('_', ' ').lower()}."
            + (f" Reason: {reason}" if reason else "")
        ),
        old_value={"content_status": old_status},
        new_value={"content_status": target, "reason": reason},
    )
    return template


def submit_project(
    template, *, actor=None, reason: str = "", request=None
) -> ProjectTemplate:
    return transition_project(
        template, "submit", actor=actor, reason=reason, request=request
    )


def approve_project(
    template, *, actor=None, reason: str = "", request=None
) -> ProjectTemplate:
    return transition_project(
        template, "approve", actor=actor, reason=reason, request=request
    )


def reject_project(
    template, *, actor=None, reason: str = "", request=None
) -> ProjectTemplate:
    return transition_project(
        template, "reject", actor=actor, reason=reason, request=request
    )


def activate_project(
    template, *, actor=None, reason: str = "", request=None
) -> ProjectTemplate:
    return transition_project(
        template, "activate", actor=actor, reason=reason, request=request
    )


def deactivate_project(
    template, *, actor=None, reason: str = "", request=None
) -> ProjectTemplate:
    return transition_project(
        template, "deactivate", actor=actor, reason=reason, request=request
    )


def archive_project(
    template, *, actor=None, reason: str = "", request=None
) -> ProjectTemplate:
    return transition_project(
        template, "archive", actor=actor, reason=reason, request=request
    )


def revert_project(
    template, *, actor=None, reason: str = "", request=None
) -> ProjectTemplate:
    return transition_project(
        template, "revert", actor=actor, reason=reason, request=request
    )


@transaction.atomic
def create_project_template(
    *, actor=None, request=None, **fields
) -> ProjectTemplate:
    """Create a DRAFT project template with validation + audit."""
    if actor is not None and not fields.get("created_by"):
        fields["created_by"] = actor
    template = ProjectTemplate(content_status=ContentStatus.DRAFT, **fields)
    template.full_clean()
    template.save()
    log_audit(
        action="PROJECT_CREATED",
        request=request,
        user=actor,
        entity=template,
        description=(
            f"Project template '{template.project_code}' created as draft."
        ),
        new_value={
            "program": template.program.program_code,
            "branch": template.branch.code,
            "qualifications": template.applicable_qualifications,
            "difficulty": template.difficulty,
        },
    )
    return template


@transaction.atomic
def update_project_template(
    template: ProjectTemplate, *, actor=None, request=None, **fields
) -> ProjectTemplate:
    """Update a project template (content + qualification/difficulty rule)."""
    old_code = template.project_code
    for name, value in fields.items():
        setattr(template, name, value)
    template.full_clean()
    template.save()
    log_audit(
        action="PROJECT_UPDATED",
        request=request,
        user=actor,
        entity=template,
        description=f"Project template '{template.project_code}' updated.",
        old_value={"project_code": old_code},
        new_value={
            "project_code": template.project_code,
            "qualifications": template.applicable_qualifications,
            "difficulty": template.difficulty,
        },
    )
    return template


def project_eligible_for_qualification(template, qualification: str) -> bool:
    """True when the template's applicability covers a qualification code."""
    return qualification in (template.applicable_qualifications or [])


# --- Project allocation -------------------------------------------------------


def suggest_allocation_difficulty(student) -> str:
    """Mapped difficulty for the student's registered qualification."""
    from programs.qualifications import DEFAULT_DIFFICULTY_BY_QUALIFICATION

    return DEFAULT_DIFFICULTY_BY_QUALIFICATION.get(
        student.current_course_or_qualification, ""
    )


def eligible_project_pool(enrollment, difficulty: str):
    """Approved+active templates matching program, branch, qualification
    and difficulty (spec section 11)."""
    student = enrollment.student
    queryset = ProjectTemplate.objects.filter(
        content_status__in=(ContentStatus.APPROVED, ContentStatus.ACTIVE),
        program=enrollment.batch.program,
        difficulty=difficulty,
        applicable_qualifications__contains=[student.current_course_or_qualification],
    )
    if student.branch_id:
        queryset = queryset.filter(branch=student.branch)
    return queryset


@transaction.atomic
def allocate_project(
    enrollment,
    *,
    difficulty: str,
    allocated_by=None,
    start_date=None,
    due_date=None,
    special_instructions: str = "",
    request=None,
) -> ProjectAllocation:
    """Randomly allocate one eligible project to an enrollment.

    The administrator must choose a difficulty; the chosen template and
    difficulty are recorded on the allocation. Raises ValueError with an
    actionable message when nothing is eligible - no allocation is created.
    """
    from enrollments.models import Enrollment

    if enrollment.status != Enrollment.Status.ACTIVE:
        raise ValueError("Only active enrollments can receive a project.")
    cleaned = (difficulty or "").strip().upper()
    if cleaned not in dict(ProjectTemplate.Difficulty.choices):
        raise ValueError("Select a difficulty: Easy, Medium or Hard.")
    if enrollment.student.branch_id is None:
        raise ValueError(
            "The student has no branch on their profile - set it before "
            "allocating a project."
        )
    if ProjectAllocation.objects.filter(
        enrollment=enrollment, status__in=OPEN_ALLOCATION_STATUSES
    ).exists():
        raise ValueError(
            "This enrollment already has an open project allocation."
        )
    pool = list(eligible_project_pool(enrollment, cleaned))
    if not pool:
        raise ValueError(
            "No approved active project matches this student's program, "
            f"branch, qualification and {cleaned.lower()} difficulty. "
            "Approve or activate a matching template first."
        )
    template = random.choice(pool)
    start = start_date or timezone.now()
    end = due_date or start + timedelta(days=template.suggested_duration_days)
    if end < start:
        raise ValueError("The due date cannot be before the start date.")
    allocation = ProjectAllocation.objects.create(
        enrollment=enrollment,
        project_template=template,
        selected_difficulty=cleaned,
        allocated_by=allocated_by,
        start_date=start,
        due_date=end,
        special_instructions=(special_instructions or "").strip(),
    )
    enrollment.project_status = "IN_PROGRESS"
    enrollment.save(update_fields=["project_status", "updated_at"])
    log_audit(
        action="PROJECT_ALLOCATED",
        request=request,
        user=allocated_by,
        entity=allocation,
        description=(
            f"Project '{template.project_code}' allocated to "
            f"{enrollment.enrollment_number} "
            f"({cleaned.lower()}, due {end.date()})."
        ),
        new_value={
            "project_code": template.project_code,
            "selected_difficulty": cleaned,
            "due_date": end.isoformat(),
        },
    )
    student = enrollment.student
    emit_workflow_event(
        WorkflowEvent.PROJECT_ALLOCATED,
        recipient=student.user.email,
        subject="Your project has been allocated",
        message=(
            f"Hello {student.full_name},\n\n"
            f"Your project '{template.title}' ({template.project_code}) has "
            f"been allocated. Difficulty: {cleaned.lower()}. "
            f"Please submit your work by {end.strftime('%d %b %Y, %H:%M')}.\n\n"
            "Log in to view the full project brief and submission "
            "instructions.\n\n- CodeAxis"
        ),
        context={
            "student_name": student.full_name,
            "project_title": template.title,
            "project_code": template.project_code,
            "difficulty": cleaned.lower(),
            "due_date": end.strftime("%d %b %Y, %H:%M"),
        },
        notification_recipient=student.user,
        notification_link=reverse("projects:my_projects"),
        request=request,
    )
    return allocation


# --- Project submissions ------------------------------------------------------


def _validate_submission_file(allocation: ProjectAllocation, file) -> None:
    """Enforce the template's allowed extensions and maximum file size."""
    template = allocation.project_template
    allowed = [
        part.strip().lower().lstrip(".")
        for part in (template.allowed_file_types or "").split(",")
        if part.strip()
    ]
    name = getattr(file, "name", "") or ""
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if extension not in allowed:
        raise ValueError(
            f"File type '.{extension or 'unknown'}' is not allowed. "
            f"Accepted types: {', '.join(allowed)}."
        )
    size = getattr(file, "size", 0) or 0
    max_bytes = template.maximum_file_size * 1024 * 1024
    if size > max_bytes:
        raise ValueError(
            f"File is too large ({size // (1024 * 1024)} MB). "
            f"Maximum allowed is {template.maximum_file_size} MB."
        )


@transaction.atomic
def submit_project_submission(
    allocation: ProjectAllocation,
    *,
    submission_file,
    source_code_link: str = "",
    live_project_link: str = "",
    student_notes: str = "",
    request=None,
) -> ProjectSubmission:
    """Create the next submission version for an allocation.

    Every resubmission is preserved as a new version. Late submissions are
    detected against the allocation deadline and snapshotted.
    """
    if allocation.status not in (
        ProjectAllocation.Status.ASSIGNED,
        ProjectAllocation.Status.REVISION_REQUESTED,
    ):
        raise ValueError(
            "This project is not accepting submissions in its current "
            f"status ({allocation.get_status_display().lower()})."
        )
    _validate_submission_file(allocation, submission_file)
    version = allocation.submissions.count() + 1
    late = timezone.now() > allocation.due_date
    submission = ProjectSubmission.objects.create(
        allocation=allocation,
        submission_file=submission_file,
        source_code_link=(source_code_link or "").strip(),
        live_project_link=(live_project_link or "").strip(),
        student_notes=(student_notes or "").strip(),
        version_number=version,
        status=(
            ProjectSubmission.Status.RESUBMITTED
            if version > 1
            else ProjectSubmission.Status.SUBMITTED
        ),
        is_late=late,
    )
    allocation.status = ProjectAllocation.Status.SUBMITTED
    allocation.save(update_fields=["status", "updated_at"])
    log_audit(
        action="SUBMISSION_RECEIVED",
        request=request,
        user=allocation.enrollment.student.user,
        entity=submission,
        description=(
            f"Submission v{version} received for "
            f"{allocation.enrollment.enrollment_number}"
            + (" (late)." if late else ".")
        ),
        new_value={"version_number": version, "is_late": late},
    )
    student = allocation.enrollment.student
    is_resubmission = version > 1
    emit_workflow_event(
        WorkflowEvent.RESUBMISSION_RECEIVED
        if is_resubmission
        else WorkflowEvent.PROJECT_SUBMISSION_RECEIVED,
        recipient=student.user.email,
        subject=(
            "Project resubmission received"
            if is_resubmission
            else "Project submission received"
        ),
        message=(
            f"Hello {student.full_name},\n\n"
            f"We received your project submission (version {version}) for "
            f"'{allocation.project_template.title}'. It will be reviewed "
            "shortly.\n\n- CodeAxis"
        ),
        context={
            "student_name": student.full_name,
            "project_title": allocation.project_template.title,
            "project_code": allocation.project_template.project_code,
            "version": version,
            "is_late": str(late),
        },
        notification_recipient=student.user,
        notification_link=reverse("projects:my_projects"),
        request=request,
    )
    return submission


@transaction.atomic
def start_submission_review(
    submission: ProjectSubmission, *, actor=None, request=None
) -> ProjectSubmission:
    if submission.status not in (
        ProjectSubmission.Status.SUBMITTED,
        ProjectSubmission.Status.RESUBMITTED,
    ):
        raise ValueError(
            "Only submitted or resubmitted work can move to under review."
        )
    submission.status = ProjectSubmission.Status.UNDER_REVIEW
    submission.save(update_fields=["status", "updated_at"])
    allocation = submission.allocation
    allocation.status = ProjectAllocation.Status.UNDER_REVIEW
    allocation.save(update_fields=["status", "updated_at"])
    log_audit(
        action="SUBMISSION_UNDER_REVIEW",
        request=request,
        user=actor,
        entity=submission,
        description=(
            f"Submission v{submission.version_number} under review for "
            f"{allocation.enrollment.enrollment_number}."
        ),
    )
    return submission


@transaction.atomic
def approve_submission(
    submission: ProjectSubmission,
    *,
    actor=None,
    marks: int | None = None,
    feedback: str = "",
    request=None,
) -> ProjectSubmission:
    if submission.status not in (
        ProjectSubmission.Status.SUBMITTED,
        ProjectSubmission.Status.RESUBMITTED,
        ProjectSubmission.Status.UNDER_REVIEW,
    ):
        raise ValueError(
            "Only submitted or under-review work can be approved."
        )
    template = submission.allocation.project_template
    if marks is not None and marks > template.maximum_marks:
        raise ValueError(
            f"Marks cannot exceed the template maximum ({template.maximum_marks})."
        )
    submission.status = ProjectSubmission.Status.APPROVED
    submission.marks_awarded = marks
    submission.reviewer_feedback = (feedback or "").strip()
    submission.reviewed_by = actor
    submission.reviewed_at = timezone.now()
    submission.save(
        update_fields=[
            "status",
            "marks_awarded",
            "reviewer_feedback",
            "reviewed_by",
            "reviewed_at",
            "updated_at",
        ]
    )
    allocation = submission.allocation
    allocation.status = ProjectAllocation.Status.APPROVED
    allocation.save(update_fields=["status", "updated_at"])
    enrollment = allocation.enrollment
    enrollment.project_status = "APPROVED"
    enrollment.save(update_fields=["project_status", "updated_at"])
    log_audit(
        action="SUBMISSION_APPROVED",
        request=request,
        user=actor,
        entity=submission,
        description=(
            f"Submission v{submission.version_number} approved for "
            f"{enrollment.enrollment_number}"
            + (f" (marks: {marks})." if marks is not None else ".")
        ),
        new_value={"marks_awarded": marks},
    )
    student = enrollment.student
    emit_workflow_event(
        WorkflowEvent.PROJECT_APPROVED,
        recipient=student.user.email,
        subject="Project approved",
        message=(
            f"Hello {student.full_name},\n\n"
            f"Your project '{allocation.project_template.title}' has been "
            "approved"
            + (f" with {marks} marks." if marks is not None else ".")
            + ("\n\nFeedback: " + submission.reviewer_feedback if submission.reviewer_feedback else "")
            + "\n\n- CodeAxis"
        ),
        context={
            "student_name": student.full_name,
            "project_title": allocation.project_template.title,
            "marks": str(marks) if marks is not None else "",
            "feedback": submission.reviewer_feedback,
        },
        notification_recipient=student.user,
        notification_link=reverse("projects:my_projects"),
        request=request,
    )
    # Certification payment notification (payment-notification spec):
    # scheduled only after this transaction commits and fully isolated so
    # a notification problem never affects the approval. The service
    # re-checks eligibility server-side (the exam must already be passed)
    # and is idempotent, so exam + project triggers never duplicate.
    try:
        from payments.services import maybe_send_certification_payment_email

        transaction.on_commit(
            lambda: maybe_send_certification_payment_email(
                enrollment, request=request
            )
        )
    except Exception:
        import logging

        logging.getLogger(__name__).exception(
            "Could not schedule certification payment email for enrollment %s",
            enrollment.pk,
        )
    # Ambassador reward hook (idempotent, exception-isolated).
    try:
        from ambassadors.services import process_referral_rewards

        process_referral_rewards(enrollment, actor=actor, request=request)
    except Exception:
        import logging

        logging.getLogger(__name__).exception(
            "Ambassador reward hook failed after project approval for enrollment %s",
            enrollment.pk,
        )
    return submission


@transaction.atomic
def request_revision(
    submission: ProjectSubmission,
    *,
    actor=None,
    feedback: str,
    revision_deadline,
    request=None,
) -> ProjectSubmission:
    if submission.status not in (
        ProjectSubmission.Status.SUBMITTED,
        ProjectSubmission.Status.RESUBMITTED,
        ProjectSubmission.Status.UNDER_REVIEW,
    ):
        raise ValueError(
            "Only submitted or under-review work can request a revision."
        )
    feedback = (feedback or "").strip()
    if not feedback:
        raise ValueError("Revision feedback is required.")
    if revision_deadline is None or revision_deadline < timezone.now():
        raise ValueError("The revision deadline must be in the future.")
    submission.status = ProjectSubmission.Status.REVISION_REQUESTED
    submission.reviewer_feedback = feedback
    submission.revision_deadline = revision_deadline
    submission.reviewed_by = actor
    submission.reviewed_at = timezone.now()
    submission.save(
        update_fields=[
            "status",
            "reviewer_feedback",
            "revision_deadline",
            "reviewed_by",
            "reviewed_at",
            "updated_at",
        ]
    )
    allocation = submission.allocation
    allocation.status = ProjectAllocation.Status.REVISION_REQUESTED
    allocation.due_date = revision_deadline
    allocation.save(update_fields=["status", "due_date", "updated_at"])
    log_audit(
        action="SUBMISSION_REVISION_REQUESTED",
        request=request,
        user=actor,
        entity=submission,
        description=(
            f"Revision requested on v{submission.version_number} for "
            f"{allocation.enrollment.enrollment_number} "
            f"(deadline {revision_deadline.date()})."
        ),
    )
    student = allocation.enrollment.student
    emit_workflow_event(
        WorkflowEvent.REVISION_REQUESTED,
        recipient=student.user.email,
        subject="Revision requested on your project",
        message=(
            f"Hello {student.full_name},\n\n"
            f"Please revise your project "
            f"'{allocation.project_template.title}' and resubmit by "
            f"{revision_deadline.strftime('%d %b %Y, %H:%M')}.\n\n"
            f"Feedback: {feedback}\n\n- CodeAxis"
        ),
        context={
            "student_name": student.full_name,
            "project_title": allocation.project_template.title,
            "revision_deadline": revision_deadline.strftime("%d %b %Y, %H:%M"),
            "feedback": feedback,
        },
        notification_recipient=student.user,
        notification_link=reverse("projects:my_projects"),
        request=request,
    )
    emit_workflow_event(
        WorkflowEvent.PROJECT_DEADLINE_CHANGED,
        recipient=student.user.email,
        subject="Project deadline updated",
        message=(
            f"Hello {student.full_name},\n\n"
            f"The deadline for '{allocation.project_template.title}' has been "
            f"updated to {revision_deadline.strftime('%d %b %Y, %H:%M')}.\n\n"
            "- CodeAxis"
        ),
        context={
            "student_name": student.full_name,
            "project_title": allocation.project_template.title,
            "new_deadline": revision_deadline.strftime("%d %b %Y, %H:%M"),
        },
        notification_recipient=student.user,
        notification_link=reverse("projects:my_projects"),
        request=request,
    )
    return submission


@transaction.atomic
def reject_submission(
    submission: ProjectSubmission,
    *,
    actor=None,
    feedback: str,
    request=None,
) -> ProjectSubmission:
    if submission.status not in (
        ProjectSubmission.Status.SUBMITTED,
        ProjectSubmission.Status.RESUBMITTED,
        ProjectSubmission.Status.UNDER_REVIEW,
    ):
        raise ValueError(
            "Only submitted or under-review work can be rejected."
        )
    feedback = (feedback or "").strip()
    if not feedback:
        raise ValueError("Rejection feedback is required.")
    submission.status = ProjectSubmission.Status.REJECTED
    submission.reviewer_feedback = feedback
    submission.reviewed_by = actor
    submission.reviewed_at = timezone.now()
    submission.save(
        update_fields=[
            "status",
            "reviewer_feedback",
            "reviewed_by",
            "reviewed_at",
            "updated_at",
        ]
    )
    allocation = submission.allocation
    allocation.status = ProjectAllocation.Status.REJECTED
    allocation.save(update_fields=["status", "updated_at"])
    enrollment = allocation.enrollment
    enrollment.project_status = "REJECTED"
    enrollment.save(update_fields=["project_status", "updated_at"])
    log_audit(
        action="SUBMISSION_REJECTED",
        request=request,
        user=actor,
        entity=submission,
        description=(
            f"Submission v{submission.version_number} rejected for "
            f"{enrollment.enrollment_number}."
        ),
    )
    student = enrollment.student
    emit_workflow_event(
        WorkflowEvent.PROJECT_REJECTED,
        recipient=student.user.email,
        subject="Project submission rejected",
        message=(
            f"Hello {student.full_name},\n\n"
            f"Your project submission for "
            f"'{allocation.project_template.title}' was rejected.\n\n"
            f"Reason: {feedback}\n\n- CodeAxis"
        ),
        context={
            "student_name": student.full_name,
            "project_title": allocation.project_template.title,
            "reason": feedback,
        },
        notification_recipient=student.user,
        notification_link=reverse("projects:my_projects"),
        request=request,
    )
    return submission
