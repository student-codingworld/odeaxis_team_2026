"""Question content lifecycle, CSV import, coverage helpers, examination
assignment and server-side grading (spec 12).

Correct answers are stored on ``QuestionOption.is_correct`` and are only
revealed on the graded result page - never during an attempt.
"""
import csv
import io
import random
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from audit.services import log_audit
from notifications.services import WorkflowEvent, emit_workflow_event
from programs.models import Branch, Program
from programs.qualifications import (
    DEFAULT_DIFFICULTY_BY_QUALIFICATION,
    Difficulty,
    Qualification,
    resolve_difficulty,
    validate_qualifications,
)
from projects.models import ContentStatus, ProjectTemplate

from .models import (
    AttemptQuestion,
    ExaminationAssignment,
    ExaminationTemplate,
    ExamAttempt,
    OPEN_ASSIGNMENT_STATUSES,
    QuestionBank,
    QuestionCategory,
    QuestionOption,
    StudentAnswer,
)

TRANSITIONS = {
    "submit": (
        {ContentStatus.DRAFT},
        ContentStatus.UNDER_REVIEW,
        "QUESTION_SUBMITTED",
    ),
    "approve": (
        {ContentStatus.UNDER_REVIEW},
        ContentStatus.APPROVED,
        "QUESTION_APPROVED",
    ),
    "reject": (
        {ContentStatus.UNDER_REVIEW},
        ContentStatus.DRAFT,
        "QUESTION_REJECTED",
    ),
    "activate": (
        {ContentStatus.APPROVED, ContentStatus.INACTIVE},
        ContentStatus.ACTIVE,
        "QUESTION_ACTIVATED",
    ),
    "deactivate": (
        {ContentStatus.ACTIVE},
        ContentStatus.INACTIVE,
        "QUESTION_DEACTIVATED",
    ),
    "archive": (
        {ContentStatus.APPROVED, ContentStatus.ACTIVE, ContentStatus.INACTIVE},
        ContentStatus.ARCHIVED,
        "QUESTION_ARCHIVED",
    ),
    "revert": (
        {ContentStatus.ARCHIVED},
        ContentStatus.DRAFT,
        "QUESTION_REVERTED",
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
def transition_question(
    question: QuestionBank,
    action: str,
    *,
    actor=None,
    reason: str = "",
    request=None,
) -> QuestionBank:
    if action not in TRANSITIONS:
        raise ValueError(f"Unknown question content action '{action}'.")
    allowed_sources, target, audit_action = TRANSITIONS[action]
    old_status = question.content_status
    if question.content_status not in allowed_sources:
        raise ValueError(
            f"A {question.get_content_status_display().lower()} question "
            f"cannot be {PAST_TENSE[action]}."
        )
    question.content_status = target
    if action == "approve":
        question.approved_by = actor
        question.save(update_fields=["content_status", "approved_by", "updated_at"])
    else:
        question.save(update_fields=["content_status", "updated_at"])
    log_audit(
        action=audit_action,
        request=request,
        user=actor,
        entity=question,
        description=(
            f"Question '{question.pk}' {target.replace('_', ' ').lower()}."
            + (f" Reason: {reason}" if reason else "")
        ),
        old_value={"content_status": old_status},
        new_value={"content_status": target, "reason": reason},
    )
    return question


def submit_question(
    question, *, actor=None, reason: str = "", request=None
) -> QuestionBank:
    return transition_question(
        question, "submit", actor=actor, reason=reason, request=request
    )


def approve_question(
    question, *, actor=None, reason: str = "", request=None
) -> QuestionBank:
    return transition_question(
        question, "approve", actor=actor, reason=reason, request=request
    )


def reject_question(
    question, *, actor=None, reason: str = "", request=None
) -> QuestionBank:
    return transition_question(
        question, "reject", actor=actor, reason=reason, request=request
    )


def activate_question(
    question, *, actor=None, reason: str = "", request=None
) -> QuestionBank:
    return transition_question(
        question, "activate", actor=actor, reason=reason, request=request
    )


def deactivate_question(
    question, *, actor=None, reason: str = "", request=None
) -> QuestionBank:
    return transition_question(
        question, "deactivate", actor=actor, reason=reason, request=request
    )


def archive_question(
    question, *, actor=None, reason: str = "", request=None
) -> QuestionBank:
    return transition_question(
        question, "archive", actor=actor, reason=reason, request=request
    )


def revert_question(
    question, *, actor=None, reason: str = "", request=None
) -> QuestionBank:
    return transition_question(
        question, "revert", actor=actor, reason=reason, request=request
    )


# --- CSV import ---------------------------------------------------------------

CSV_COLUMNS = [
    "program_code",
    "branch_code",
    "category",
    "question_text",
    "explanation",
    "difficulty",
    "marks",
    "negative_marks",
    "qualifications",
    "option1",
    "option2",
    "option3",
    "option4",
    "correct_option",
]

CORRECT_LETTERS = {"A": 0, "B": 1, "C": 2, "D": 3, "1": 0, "2": 1, "3": 2, "4": 3}


@dataclass
class ImportResult:
    created: int = 0
    errors: list = field(default_factory=list)


def _parse_qualifications(raw: str) -> list[str]:
    raw = (raw or "").strip().upper()
    if not raw:
        raise ValidationError("qualifications is required (or use ALL).")
    if raw == "ALL":
        return [code for code, _ in Qualification.CHOICES]
    parts = [part.strip().upper() for part in raw.replace(",", "|").split("|")]
    return validate_qualifications(parts)


def _parse_row(row: dict, line_no: int) -> dict:
    """Validate one CSV row; returns normalized values or raises ValueError."""
    prefix = f"Row {line_no}:"

    def fail(message):
        raise ValueError(f"{prefix} {message}")

    program_code = (row.get("program_code") or "").strip().upper()
    try:
        program = Program.objects.get(program_code__iexact=program_code)
    except Program.DoesNotExist:
        fail(f"Unknown program_code '{program_code}'.")
    branch_code = (row.get("branch_code") or "").strip().upper()
    try:
        branch = Branch.objects.get(code__iexact=branch_code)
    except Branch.DoesNotExist:
        fail(f"Unknown branch_code '{branch_code}'.")
    category_name = (row.get("category") or "").strip()
    try:
        category = QuestionCategory.objects.get(name__iexact=category_name)
    except QuestionCategory.DoesNotExist:
        fail(f"Unknown question category '{category_name}'.")

    question_text = (row.get("question_text") or "").strip()
    if not question_text:
        fail("question_text is required.")
    explanation = (row.get("explanation") or "").strip()

    try:
        qualifications = _parse_qualifications(row.get("qualifications", ""))
    except ValidationError as exc:
        fail("; ".join(exc.messages))
    difficulty = (row.get("difficulty") or "").strip().upper()
    try:
        difficulty = resolve_difficulty(qualifications, difficulty or None)
    except ValidationError as exc:
        fail("; ".join(exc.messages))

    marks_raw = (row.get("marks") or "").strip() or "1"
    try:
        marks = int(marks_raw)
    except ValueError:
        fail(f"marks must be a whole number (got '{marks_raw}').")
    if marks < 1:
        fail("marks must be at least 1.")
    negative_raw = (row.get("negative_marks") or "").strip() or "0"
    try:
        negative_marks = Decimal(negative_raw)
    except InvalidOperation:
        fail(f"negative_marks must be a number (got '{negative_raw}').")
    if negative_marks < 0:
        fail("negative_marks cannot be negative.")

    options = [
        (row.get(f"option{i}") or "").strip() for i in range(1, 5)
    ]
    filled = [text for text in options if text]
    if len(filled) < 2:
        fail("at least two non-empty options are required.")
    correct_raw = (row.get("correct_option") or "").strip().upper()
    if correct_raw not in CORRECT_LETTERS:
        fail("correct_option must be A, B, C or D (or 1-4).")
    correct_index = CORRECT_LETTERS[correct_raw]
    if correct_index >= len(options) or not options[correct_index]:
        fail(f"correct_option '{correct_raw}' points to an empty option.")

    return {
        "program": program,
        "branch": branch,
        "category": category,
        "question_text": question_text,
        "explanation": explanation,
        "difficulty": difficulty,
        "marks": marks,
        "negative_marks": negative_marks,
        "qualifications": qualifications,
        "options": [(text, index == correct_index) for index, text in enumerate(options) if text],
        "correct_letter": correct_raw,
    }


@transaction.atomic
def import_questions_from_csv(
    file_, *, actor=None, request=None
) -> ImportResult:
    """Validate every CSV row first, then import atomically.

    A single invalid row aborts the whole import (no partial data).
    """
    result = ImportResult()
    try:
        text = io.TextIOWrapper(file_, encoding="utf-8-sig")
        reader = csv.DictReader(text)
    except (UnicodeDecodeError, csv.Error) as exc:
        result.errors.append(f"File could not be read: {exc}")
        return result

    header = reader.fieldnames or []
    missing = [column for column in CSV_COLUMNS if column not in header]
    if missing:
        result.errors.append(
            "Missing required columns: " + ", ".join(missing) + "."
        )
        return result

    parsed_rows = []
    try:
        for offset, row in enumerate(reader, start=2):  # header is line 1
            if not any((value or "").strip() for value in row.values() if value):
                continue
            try:
                parsed_rows.append(_parse_row(row, offset))
            except ValueError as exc:
                result.errors.append(str(exc))
    except csv.Error as exc:
        result.errors.append(f"File could not be read: {exc}")
        return result

    if result.errors:
        return result

    for data in parsed_rows:
        question = QuestionBank.objects.create(
            program=data["program"],
            branch=data["branch"],
            category=data["category"],
            question_text=data["question_text"],
            explanation=data["explanation"],
            difficulty=data["difficulty"],
            marks=data["marks"],
            negative_marks=data["negative_marks"],
            applicable_qualifications=data["qualifications"],
            content_status=ContentStatus.DRAFT,
            created_by=actor,
        )
        for text_value, is_correct in data["options"]:
            QuestionOption.objects.create(
                question=question, option_text=text_value, is_correct=is_correct
            )
        result.created += 1

    log_audit(
        action="QUESTION_CSV_IMPORTED",
        request=request,
        user=actor,
        description=f"Imported {result.created} question(s) from CSV.",
        new_value={"created": result.created},
    )
    return result


# --- Coverage -----------------------------------------------------------------


def question_pool_filter() -> Q:
    """Approved + active questions are the assignable pool (Phase 8)."""
    return Q(content_status=ContentStatus.APPROVED) | Q(
        content_status=ContentStatus.ACTIVE
    )


def questions_for_qualification(qualification: str, queryset=None):
    """Questions whose applicability covers a qualification code."""
    queryset = queryset if queryset is not None else QuestionBank.objects.all()
    return queryset.filter(applicable_qualifications__contains=[qualification])


def eligible_question_counts_by_difficulty(program, branch, qualification: str):
    """Approved/active question counts per difficulty for one qualification."""
    pool = (
        QuestionBank.objects.filter(question_pool_filter(), program=program, branch=branch)
        .filter(applicable_qualifications__contains=[qualification])
    )
    counts = {}
    for difficulty, _label in Difficulty.CHOICES:
        counts[difficulty] = pool.filter(difficulty=difficulty).count()
    return counts


def content_coverage_rows():
    """Coverage matrix: program x branch x difficulty x qualification counts
    of approved/active questions plus active project templates."""
    rows = []
    programs = Program.objects.filter(is_active=True).select_related("branch")
    for program in programs:
        for difficulty, _label in Difficulty.CHOICES:
            row = {
                "program": program,
                "difficulty": difficulty,
                "question_total": 0,
                "project_total": 0,
            }
            for qualification, _qlabel in Qualification.CHOICES:
                pool = QuestionBank.objects.filter(
                    question_pool_filter(),
                    program=program,
                    branch=program.branch,
                    difficulty=difficulty,
                    applicable_qualifications__contains=[qualification],
                )
                row[f"questions_{qualification.lower()}"] = pool.count()
                row["question_total"] += row[f"questions_{qualification.lower()}"]
            row["project_total"] = (
                projects_for(program, program.branch, difficulty).count()
            )
            rows.append(row)
    return rows


def projects_for(program, branch, difficulty):
    return ProjectTemplate.objects.filter(
        Q(content_status=ContentStatus.APPROVED)
        | Q(content_status=ContentStatus.ACTIVE),
        program=program,
        branch=branch,
        difficulty=difficulty,
    )


def examination_template_count():
    return ExaminationTemplate.objects.filter(is_active=True).count()


# --- Examination assignment ---------------------------------------------------


def suggest_exam_difficulty(student) -> str:
    """Mapped difficulty for the student's registered qualification."""
    return DEFAULT_DIFFICULTY_BY_QUALIFICATION.get(
        student.current_course_or_qualification, ""
    )


def eligible_question_pool(enrollment, template, difficulty: str):
    """Approved+active questions matching program, branch, student
    qualification, the template's question category and difficulty."""
    student = enrollment.student
    return QuestionBank.objects.filter(
        question_pool_filter(),
        program=enrollment.batch.program,
        branch=student.branch,
        difficulty=difficulty,
        category=template.question_category,
        applicable_qualifications__contains=[student.current_course_or_qualification],
    )


def eligible_enrollments_for_assignment():
    """Active enrollments with an APPROVED project allocation and no open
    examination assignment (project approval gates the exam - spec flow)."""
    from enrollments.models import Enrollment
    from projects.models import ProjectAllocation

    return (
        Enrollment.objects.filter(
            status=Enrollment.Status.ACTIVE,
            project_allocations__status="APPROVED",
        )
        .exclude(
            examination_assignments__status__in=OPEN_ASSIGNMENT_STATUSES
        )
        .select_related("student__user", "student__branch", "batch__program")
        .distinct()
    )


@transaction.atomic
def create_examination_assignment(
    enrollment,
    template: ExaminationTemplate,
    *,
    difficulty: str,
    assigned_by=None,
    request=None,
) -> ExaminationAssignment:
    """Create an assignment with a fixed random 20-question snapshot.

    The administrator must choose a difficulty. If fewer than
    ``template.total_questions`` eligible questions exist, raises an
    actionable ValueError and creates nothing.
    """
    from enrollments.models import Enrollment
    from projects.models import ProjectAllocation

    if enrollment.status != Enrollment.Status.ACTIVE:
        raise ValueError("Only active enrollments can receive an exam.")
    if not ProjectAllocation.objects.filter(
        enrollment=enrollment, status=ProjectAllocation.Status.APPROVED
    ).exists():
        raise ValueError(
            "The student's project must be approved before an examination "
            "can be assigned."
        )
    if ExaminationAssignment.objects.filter(
        enrollment=enrollment, status__in=OPEN_ASSIGNMENT_STATUSES
    ).exists():
        raise ValueError(
            "This enrollment already has an open examination assignment."
        )
    if not template.is_active:
        raise ValueError("This examination template is not active.")
    if template.program_id != enrollment.batch.program_id:
        raise ValueError(
            "The template's program does not match the student's batch "
            "program."
        )
    if enrollment.student.branch_id is None:
        raise ValueError(
            "The student has no branch on their profile - set it before "
            "assigning an examination."
        )
    cleaned = (difficulty or "").strip().upper()
    if cleaned not in Difficulty.CODES:
        raise ValueError("Select a difficulty: Easy, Medium or Hard.")
    needed = template.total_questions
    pool = list(
        eligible_question_pool(enrollment, template, cleaned).order_by("?")[
            : needed * 3
        ]
    )
    if len(pool) < needed:
        raise ValueError(
            f"Only {len(pool)} eligible {cleaned.lower()} question(s) exist "
            f"for this program, branch, qualification and category - "
            f"{needed} are required. Add more approved active questions "
            "first."
        )
    selected = random.sample(pool, needed)
    assignment = ExaminationAssignment.objects.create(
        enrollment=enrollment,
        template=template,
        selected_difficulty=cleaned,
        question_snapshot=[question.pk for question in selected],
        assigned_by=assigned_by,
    )
    log_audit(
        action="EXAMINATION_ASSIGNED",
        request=request,
        user=assigned_by,
        entity=assignment,
        description=(
            f"Examination '{template.title}' assigned to "
            f"{enrollment.enrollment_number} "
            f"({cleaned.lower()}, {needed} questions)."
        ),
        new_value={
            "template": template.title,
            "selected_difficulty": cleaned,
            "question_count": needed,
        },
    )
    student = enrollment.student
    emit_workflow_event(
        WorkflowEvent.EXAMINATION_ASSIGNED,
        recipient=student.user.email,
        subject="Your examination has been assigned",
        message=(
            f"Hello {student.full_name},\n\n"
            f"Your examination '{template.title}' has been assigned "
            f"({needed} questions, {template.time_limit_minutes} minutes). "
            "Log in to start when you are ready.\n\n- CodeAxis"
        ),
        context={
            "student_name": student.full_name,
            "exam_title": template.title,
            "question_count": needed,
            "time_limit": template.time_limit_minutes,
        },
        notification_recipient=student.user,
        notification_link=reverse("examinations:my_exams"),
        request=request,
    )
    return assignment


# --- Attempts -----------------------------------------------------------------


def remaining_attempts(assignment: ExaminationAssignment) -> int:
    used = assignment.attempts.count()
    return max(0, assignment.template.maximum_attempts - used)


@transaction.atomic
def start_exam_attempt(
    assignment: ExaminationAssignment, *, actor=None, request=None
) -> ExamAttempt:
    """Start the next allowed attempt using the assignment's snapshot."""
    if assignment.status not in (
        ExaminationAssignment.Status.ASSIGNED,
        ExaminationAssignment.Status.IN_PROGRESS,
    ):
        raise ValueError(
            "This examination is not accepting attempts in its current "
            f"status ({assignment.get_status_display().lower()})."
        )
    if remaining_attempts(assignment) <= 0:
        raise ValueError(
            "No attempts remaining "
            f"(maximum {assignment.template.maximum_attempts})."
        )
    if assignment.status == ExaminationAssignment.Status.ASSIGNED:
        assignment.status = ExaminationAssignment.Status.IN_PROGRESS
        assignment.save(update_fields=["status", "updated_at"])
        enrollment = assignment.enrollment
        enrollment.examination_status = "IN_PROGRESS"
        enrollment.save(update_fields=["examination_status", "updated_at"])
    attempt_number = assignment.attempts.count() + 1
    now = timezone.now()
    attempt = ExamAttempt.objects.create(
        assignment=assignment,
        attempt_number=attempt_number,
        expires_at=now
        + timezone.timedelta(minutes=assignment.template.time_limit_minutes),
    )
    question_ids = list(assignment.question_snapshot or [])
    questions = {
        question.pk: question
        for question in QuestionBank.objects.filter(pk__in=question_ids)
    }
    ordered = [questions[pk] for pk in question_ids if pk in questions]
    if assignment.template.randomize_questions:
        random.shuffle(ordered)
    AttemptQuestion.objects.bulk_create(
        AttemptQuestion(
            attempt=attempt,
            question=question,
            question_order=index,
            marks=question.marks,
            negative_marks=question.negative_marks,
        )
        for index, question in enumerate(ordered)
    )
    log_audit(
        action="EXAM_ATTEMPT_STARTED",
        request=request,
        user=actor,
        entity=attempt,
        description=(
            f"Attempt {attempt_number} started for "
            f"{assignment.enrollment.enrollment_number}."
        ),
    )
    return attempt


@transaction.atomic
def save_answer(
    attempt: ExamAttempt, question_pk: int, option_pk: int
) -> StudentAnswer:
    """Record (or replace) the selected option for one question.

    Refuses answers once the timer has expired. Correctness is never
    touched here.
    """
    if attempt.status != ExamAttempt.Status.IN_PROGRESS:
        raise ValueError("This attempt is no longer accepting answers.")
    if timezone.now() > attempt.expires_at:
        raise ValueError("Time is up for this attempt.")
    try:
        attempt_question = attempt.attempt_questions.select_related(
            "question"
        ).get(question_id=question_pk)
    except AttemptQuestion.DoesNotExist:
        raise ValueError("That question is not part of this attempt.")
    try:
        option = QuestionOption.objects.get(pk=option_pk, question_id=question_pk)
    except QuestionOption.DoesNotExist:
        raise ValueError("Invalid option for that question.")
    answer, _created = StudentAnswer.objects.update_or_create(
        attempt=attempt,
        question_id=question_pk,
        defaults={"selected_option": option},
    )
    return answer


@transaction.atomic
def submit_attempt(
    attempt: ExamAttempt, *, actor=None, request=None
) -> ExamAttempt:
    """Grade the attempt server-side and close it.

    Correct answers award the question's marks; wrong answers deduct
    ``negative_marks``; unanswered questions score zero. The attempt is
    marked EXPIRED (still graded) when submitted after the deadline.
    """
    if attempt.status != ExamAttempt.Status.IN_PROGRESS:
        raise ValueError("This attempt has already been submitted.")
    now = timezone.now()
    expired = now > attempt.expires_at
    answers = {
        answer.question_id: answer
        for answer in attempt.answers.select_related(
            "selected_option", "question"
        )
    }
    total_marks = 0
    obtained = Decimal("0")
    for attempt_question in attempt.attempt_questions.select_related("question"):
        total_marks += attempt_question.marks
        answer = answers.get(attempt_question.question_id)
        if answer is None:
            continue
        if answer.selected_option.is_correct:
            obtained += Decimal(attempt_question.marks)
        else:
            obtained -= attempt_question.negative_marks
    if obtained < 0:
        obtained = Decimal("0")
    percentage = (
        (obtained / Decimal(total_marks) * 100) if total_marks else Decimal("0")
    )
    passing = (
        percentage >= Decimal(assignment_passing_percentage(attempt))
    )
    attempt.status = (
        ExamAttempt.Status.EXPIRED if expired else ExamAttempt.Status.GRADED
    )
    attempt.submitted_at = now
    attempt.total_marks = total_marks
    attempt.marks_obtained = obtained
    attempt.percentage = percentage.quantize(Decimal("0.01"))
    attempt.passed = passing
    attempt.save(
        update_fields=[
            "status",
            "submitted_at",
            "total_marks",
            "marks_obtained",
            "percentage",
            "passed",
            "updated_at",
        ]
    )
    assignment = attempt.assignment
    if remaining_attempts(assignment) <= 0 or passing:
        assignment.status = ExaminationAssignment.Status.COMPLETED
        assignment.save(update_fields=["status", "updated_at"])
        enrollment = assignment.enrollment
        enrollment.examination_status = "COMPLETED"
        enrollment.save(update_fields=["examination_status", "updated_at"])
    log_audit(
        action="EXAM_ATTEMPT_GRADED",
        request=request,
        user=actor,
        entity=attempt,
        description=(
            f"Attempt {attempt.attempt_number} graded for "
            f"{assignment.enrollment.enrollment_number}: "
            f"{attempt.marks_obtained}/{attempt.total_marks} "
            f"({attempt.percentage}%) "
            f"{'passed' if passing else 'not passed'}"
            + (" (expired)." if expired else ".")
        ),
        new_value={
            "marks_obtained": str(attempt.marks_obtained),
            "total_marks": attempt.total_marks,
            "percentage": str(attempt.percentage),
            "passed": passing,
            "expired": expired,
        },
    )
    student = assignment.enrollment.student
    emit_workflow_event(
        WorkflowEvent.EXAMINATION_RESULT,
        recipient=student.user.email,
        subject="Examination result",
        message=(
            f"Hello {student.full_name},\n\n"
            f"Your attempt {attempt.attempt_number} for "
            f"'{assignment.template.title}' has been graded: "
            f"{attempt.marks_obtained}/{attempt.total_marks} "
            f"({attempt.percentage}%). "
            f"Result: {'Passed' if passing else 'Not passed'}"
            + (" (time expired)." if expired else ".")
            + "\n\n- CodeAxis"
        ),
        context={
            "student_name": student.full_name,
            "exam_title": assignment.template.title,
            "attempt_number": attempt.attempt_number,
            "marks_obtained": str(attempt.marks_obtained),
            "total_marks": attempt.total_marks,
            "percentage": str(attempt.percentage),
            "result": "Passed" if passing else "Not passed",
        },
        notification_recipient=student.user,
        notification_link=reverse("examinations:my_exams"),
        request=request,
    )
    # Certification payment notification (payment-notification spec):
    # scheduled only after this transaction commits so a rolled-back grade
    # can never email a student, and fully isolated so a notification
    # problem never affects the saved quiz result. The service re-checks
    # certification eligibility server-side and is idempotent.
    if passing:
        try:
            from payments.services import maybe_send_certification_payment_email

            transaction.on_commit(
                lambda: maybe_send_certification_payment_email(
                    assignment.enrollment, request=request
                )
            )
        except Exception:
            import logging

            logging.getLogger(__name__).exception(
                "Could not schedule certification payment email for enrollment %s",
                assignment.enrollment_id,
            )
    # Ambassador reward hook: only meaningful when the exam was passed.
    if passing:
        try:
            from ambassadors.services import process_referral_rewards

            process_referral_rewards(assignment.enrollment, actor=actor, request=request)
        except Exception:
            import logging

            logging.getLogger(__name__).exception(
                "Ambassador reward hook failed after exam submission for enrollment %s",
                assignment.enrollment_id,
            )
    return attempt


def assignment_passing_percentage(attempt: ExamAttempt) -> int:
    return attempt.assignment.template.passing_percentage


def attempt_result_context(attempt: ExamAttempt):
    """Graded-result data: per-question correctness + explanation.

    Only call this after the attempt has been graded - the student must
    never see correct answers before submission.
    """
    if attempt.status not in (
        ExamAttempt.Status.GRADED,
        ExamAttempt.Status.EXPIRED,
    ):
        raise ValueError("Results are available only after grading.")
    answers = {
        answer.question_id: answer
        for answer in attempt.answers.select_related("selected_option")
    }
    rows = []
    for attempt_question in attempt.attempt_questions.select_related(
        "question", "question__category"
    ):
        question = attempt_question.question
        answer = answers.get(question.pk)
        selected = answer.selected_option if answer else None
        correct = next(
            (
                option
                for option in question.options.all()
                if option.is_correct
            ),
            None,
        )
        rows.append(
            {
                "question": question,
                "attempt_question": attempt_question,
                "selected_option": selected,
                "correct_option": correct,
                "is_correct": bool(
                    selected and selected.is_correct
                ),
                "options": list(question.options.all()),
            }
        )
    return rows
