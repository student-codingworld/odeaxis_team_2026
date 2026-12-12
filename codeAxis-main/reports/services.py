"""Reusable reporting services: filter parsing, report registry, CSV exports.

Reports are declared as ``ReportDefinition`` records so portal views stay
thin: a view resolves the definition, parses the query string, calls the
builder/summary callables and renders or exports the result.

Summary cards are computed from the date and scope filters; a ``status``
filter narrows the detail table only, so status breakdown cards keep their
meaning while a single status is selected.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Callable

from django.db.models import Count, Q, Sum
from django.utils import timezone

from campaigns.models import InternshipBatch, InternshipCampaign
from campaigns.services import enrolled_count, remaining_capacity
from certificates.models import Certificate
from certificates.services import eligible_enrollments_queryset
from enrollments.models import SEAT_HOLDING_STATUSES, Enrollment
from examinations.models import ExamAttempt, ExaminationAssignment, QuestionBank
from examinations.services import content_coverage_rows, question_pool_filter
from notifications.models import EmailDeliveryLog
from payments.models import Payment
from pricing.models import InternshipOffer
from programs.models import Program
from projects.models import ContentStatus, ProjectAllocation, ProjectTemplate
from students.models import StudentProfile

# Raw query-string keys accepted in saved filters and export history.
SAVED_FILTER_KEYS = ("date_from", "date_to", "program", "campaign", "batch", "status")

FILTER_LABELS = {
    "date_from": "From date",
    "date_to": "To date",
    "program": "Program",
    "campaign": "Campaign",
    "batch": "Batch",
    "status": "Status",
}

ACTIVE_INACTIVE = (("ACTIVE", "Active"), ("INACTIVE", "Inactive"))

# --- CSV generation (spreadsheet formula-injection safe) ---------------------

_UNSAFE_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_PLAIN_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def csv_safe_cell(value: Any) -> Any:
    """Neutralise spreadsheet formula injection for one CSV cell.

    Strings starting with ``=``, ``+``, ``-``, ``@``, tab or CR get a leading
    apostrophe so Excel/Sheets treat them as text. Plain numbers (``-500``)
    stay untouched so revenue columns remain numeric.
    """
    if isinstance(value, str) and value[:1] in _UNSAFE_PREFIXES:
        if not _PLAIN_NUMBER.fullmatch(value):
            return "'" + value
    return value


def generate_csv(headers: tuple[str, ...] | list[str], rows: list[list]) -> str:
    """Render a report as CSV text with formula-injection protection."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(list(headers))
    for row in rows:
        writer.writerow([csv_safe_cell(cell) for cell in row])
    return buffer.getvalue()


# --- Filter parsing ----------------------------------------------------------

def _parse_date(value) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _parse_int(value) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_filters(params, definition: "ReportDefinition") -> dict:
    """Validate raw query parameters against a report's supported filters.

    Invalid entries (bad dates, unknown ids, unknown statuses) are ignored so
    a hand-edited URL can never break a report.
    """
    filters: dict[str, Any] = {
        "date_from": None,
        "date_to": None,
        "program": None,
        "campaign": None,
        "batch": None,
        "status": None,
    }
    supports = definition.supports
    if "date" in supports:
        filters["date_from"] = _parse_date(params.get("date_from"))
        filters["date_to"] = _parse_date(params.get("date_to"))
    if "program" in supports:
        filters["program"] = _parse_int(params.get("program"))
    if "campaign" in supports:
        filters["campaign"] = _parse_int(params.get("campaign"))
    if "batch" in supports:
        filters["batch"] = _parse_int(params.get("batch"))
    if "status" in supports:
        raw = str(params.get("status") or "")
        allowed = {value for value, _ in definition.status_choices}
        if raw in allowed:
            filters["status"] = raw
    return filters


def filters_to_params(filters: dict) -> dict:
    """JSON-safe filter representation for storage (exports, saved filters)."""
    params: dict[str, str] = {}
    for key in ("date_from", "date_to"):
        value = filters.get(key)
        if value:
            params[key] = value.isoformat()
    for key in ("program", "campaign", "batch"):
        if filters.get(key) is not None:
            params[key] = str(filters[key])
    if filters.get("status"):
        params["status"] = filters["status"]
    return params


def clean_saved_params(raw: str) -> dict:
    """Extract the known filter keys from a raw query string."""
    from urllib.parse import parse_qsl

    params = {}
    for key, value in parse_qsl(raw or ""):
        if key in SAVED_FILTER_KEYS and value:
            params[key] = value
    return params


def _apply_date(qs, field_name: str, filters: dict):
    if filters.get("date_from"):
        qs = qs.filter(**{f"{field_name}__date__gte": filters["date_from"]})
    if filters.get("date_to"):
        qs = qs.filter(**{f"{field_name}__date__lte": filters["date_to"]})
    return qs


def _apply_scope(qs, filters: dict, prefix: str = ""):
    """Apply program/campaign/batch filters along a relational prefix.

    The batch filter resolves through ``prefix + pk`` because ``pk`` works
    for every queryset in the portal (enrollments, payments, batches...).
    """
    if filters.get("program") is not None:
        qs = qs.filter(**{f"{prefix}program_id": filters["program"]})
    if filters.get("campaign") is not None:
        qs = qs.filter(**{f"{prefix}campaign_id": filters["campaign"]})
    if filters.get("batch") is not None:
        qs = qs.filter(**{f"{prefix}pk": filters["batch"]})
    return qs


def _dt(value) -> str:
    if value is None:
        return "—"
    return timezone.localtime(value).strftime("%d %b %Y, %H:%M")


def _day(value) -> str:
    if value is None:
        return "—"
    if hasattr(value, "hour"):
        return timezone.localtime(value).strftime("%d %b %Y")
    return value.strftime("%d %b %Y")


def _status_counts(qs, choices) -> list[tuple[str, int]]:
    counts = {
        row["status"]: row["n"]
        for row in qs.values("status").annotate(n=Count("id"))
    }
    return [(label, counts.get(value, 0)) for value, label in choices]


def _yes_no(flag: bool) -> str:
    return "Yes" if flag else "No"


# --- Report definition -------------------------------------------------------

@dataclass(frozen=True)
class ReportDefinition:
    key: str
    title: str
    category: str
    description: str
    headers: tuple[str, ...]
    supports: frozenset[str]
    status_choices: tuple[tuple[str, str], ...]
    builder: Callable[[dict], list[list]]
    summary_fn: Callable[[dict], list[tuple[str, Any]]]


REPORTS: dict[str, ReportDefinition] = {}


def _register(
    key: str,
    title: str,
    category: str,
    description: str,
    headers: tuple[str, ...],
    supports: tuple[str, ...],
    status_choices: tuple[tuple[str, str], ...],
    builder: Callable[[dict], list[list]],
    summary_fn: Callable[[dict], list[tuple[str, Any]]],
) -> None:
    REPORTS[key] = ReportDefinition(
        key=key,
        title=title,
        category=category,
        description=description,
        headers=headers,
        supports=frozenset(supports),
        status_choices=status_choices,
        builder=builder,
        summary_fn=summary_fn,
    )


def get_report(key: str) -> ReportDefinition | None:
    return REPORTS.get(key)


def report_categories() -> list[tuple[str, list[ReportDefinition]]]:
    grouped: dict[str, list[ReportDefinition]] = {}
    for definition in REPORTS.values():
        grouped.setdefault(definition.category, []).append(definition)
    return list(grouped.items())


# --- Category: students & registrations --------------------------------------

CAT_REGISTRATIONS = "Students & registrations"
CAT_PROGRAMS = "Programs, campaigns & offers"
CAT_ENROLLMENTS = "Enrollments"
CAT_PROJECTS = "Projects"
CAT_EXAMINATIONS = "Examinations"
CAT_FINANCE = "Finance"
CAT_CERTIFICATES = "Certificates"
CAT_EMAIL = "Email"


def _registration_rows(filters: dict) -> list[list]:
    qs = StudentProfile.objects.select_related("branch", "user")
    qs = _apply_date(qs, "created_at", filters)
    if filters.get("status"):
        qs = qs.filter(status=filters["status"])
    return [
        [
            profile.full_name,
            profile.enrollment_number or "—",
            profile.user.username,
            profile.get_status_display(),
            profile.branch.name if profile.branch else "Unassigned",
            profile.display_course,
            _dt(profile.created_at),
        ]
        for profile in qs
    ]


def _registration_summary(filters: dict) -> list[tuple[str, Any]]:
    base = _apply_date(StudentProfile.objects.all(), "created_at", filters)
    summary: list[tuple[str, Any]] = [("Total registrations", base.count())]
    summary += _status_counts(base, StudentProfile.Status.choices)
    return summary


def _registrations_by_branch_rows(filters: dict) -> list[list]:
    qs = StudentProfile.objects.select_related("branch")
    qs = _apply_date(qs, "created_at", filters)
    groups: dict[str, dict[str, int]] = {}
    for profile in qs.iterator():
        key = profile.branch.name if profile.branch else "Unassigned"
        bucket = groups.setdefault(
            key, {"total": 0, "pending": 0, "active": 0, "suspended": 0, "rejected": 0}
        )
        bucket["total"] += 1
        if profile.status in bucket:
            bucket[profile.status] += 1
        elif profile.status == StudentProfile.Status.REJECT:
            bucket["rejected"] += 1
    return [
        [name, bucket["total"], bucket["active"], bucket["pending"],
         bucket["suspended"], bucket["rejected"]]
        for name, bucket in sorted(groups.items())
    ]


def _registrations_by_branch_summary(filters: dict) -> list[tuple[str, Any]]:
    base = _apply_date(StudentProfile.objects.all(), "created_at", filters)
    unassigned = base.filter(branch__isnull=True).count()
    total = base.count()
    groups = set(base.values_list("branch_id", flat=True))
    return [
        ("Total registrations", total),
        ("Branch groups", len([g for g in groups if g is not None]) + (1 if unassigned else 0)),
        ("Unassigned branch", unassigned),
    ]


def _registrations_by_date_rows(filters: dict) -> list[list]:
    qs = _apply_date(StudentProfile.objects.all(), "created_at", filters)
    rows = qs.values("created_at__date").annotate(n=Count("id")).order_by(
        "created_at__date"
    )
    return [[_day(row["created_at__date"]), row["n"]] for row in rows]


def _registrations_by_date_summary(filters: dict) -> list[tuple[str, Any]]:
    qs = _apply_date(StudentProfile.objects.all(), "created_at", filters)
    total = qs.count()
    days = qs.values("created_at__date").distinct().count()
    return [
        ("Total registrations", total),
        ("Days covered", days),
        ("Average per day", round(total / days, 1) if days else 0),
    ]


# --- Category: programs, campaigns & offers ----------------------------------

def _programs_rows(filters: dict) -> list[list]:
    qs = Program.objects.select_related("branch")
    if filters.get("program") is not None:
        qs = qs.filter(pk=filters["program"])
    if filters.get("status") == "ACTIVE":
        qs = qs.filter(is_active=True)
    elif filters.get("status") == "INACTIVE":
        qs = qs.filter(is_active=False)
    rows = []
    for program in qs:
        batches = InternshipBatch.objects.filter(program=program).count()
        seats = Enrollment.objects.filter(
            batch__program=program, status__in=SEAT_HOLDING_STATUSES
        ).count()
        rows.append(
            [
                program.program_code,
                program.name,
                program.branch.name if program.branch else "—",
                program.get_difficulty_display(),
                _yes_no(program.is_active),
                batches,
                seats,
            ]
        )
    return rows


def _programs_summary(filters: dict) -> list[tuple[str, Any]]:
    qs = Program.objects.all()
    if filters.get("program") is not None:
        qs = qs.filter(pk=filters["program"])
    if filters.get("status") == "ACTIVE":
        qs = qs.filter(is_active=True)
    elif filters.get("status") == "INACTIVE":
        qs = qs.filter(is_active=False)
    program_ids = list(qs.values_list("pk", flat=True))
    batches = InternshipBatch.objects.filter(program_id__in=program_ids)
    seats = Enrollment.objects.filter(
        batch__program_id__in=program_ids, status__in=SEAT_HOLDING_STATUSES
    )
    return [
        ("Total programs", qs.count()),
        ("Active programs", qs.filter(is_active=True).count()),
        ("Batches", batches.count()),
        ("Seat-holding enrollments", seats.count()),
    ]


def _campaign_enrollment_rows(filters: dict) -> list[list]:
    qs = InternshipBatch.objects.select_related("campaign", "program")
    qs = _apply_scope(qs, filters)
    rows = []
    for batch in qs:
        occupied = enrolled_count(batch)
        rows.append(
            [
                batch.campaign.name,
                batch.name,
                batch.program.name,
                batch.get_status_display(),
                batch.maximum_students,
                occupied,
                remaining_capacity(batch),
                _day(batch.start_date),
            ]
        )
    return rows


def _campaign_enrollment_summary(filters: dict) -> list[tuple[str, Any]]:
    qs = _apply_scope(InternshipBatch.objects.all(), filters)
    batches = list(qs.select_related("campaign", "program"))
    capacity = sum(batch.maximum_students for batch in batches)
    occupied = sum(enrolled_count(batch) for batch in batches)
    available = sum(remaining_capacity(batch) for batch in batches)
    return [
        ("Batches", len(batches)),
        ("Total capacity", capacity),
        ("Enrolled seats", occupied),
        ("Available seats", available),
    ]


def _offer_scope(offer: InternshipOffer) -> str:
    if offer.batch_id:
        return f"Batch: {offer.batch.name}"
    if offer.campaign_id:
        return f"Campaign: {offer.campaign.name}"
    return "All batches"


def _offer_rows(filters: dict) -> list[list]:
    qs = InternshipOffer.objects.select_related("campaign", "batch")
    qs = _apply_scope(qs, filters)
    qs = _apply_date(qs, "created_at", filters)
    if filters.get("status") == "ACTIVE":
        qs = qs.filter(is_active=True)
    elif filters.get("status") == "INACTIVE":
        qs = qs.filter(is_active=False)
    rows = []
    for offer in qs:
        rows.append(
            [
                offer.name,
                offer.offer_code,
                offer.get_offer_type_display(),
                f"{offer.get_discount_type_display()} {offer.discount_value}",
                _offer_scope(offer),
                offer.usage_count,
                offer.total_usage_limit if offer.total_usage_limit else "Unlimited",
                _yes_no(offer.is_active),
                offer.enrollments.count(),
            ]
        )
    return rows


def _offer_summary(filters: dict) -> list[tuple[str, Any]]:
    qs = _apply_scope(InternshipOffer.objects.all(), filters)
    qs = _apply_date(qs, "created_at", filters)
    if filters.get("status") == "ACTIVE":
        qs = qs.filter(is_active=True)
    elif filters.get("status") == "INACTIVE":
        qs = qs.filter(is_active=False)
    return [
        ("Total offers", qs.count()),
        ("Active offers", qs.filter(is_active=True).count()),
        ("Total redemptions", sum(o.usage_count for o in qs)),
        ("Offers without limit", qs.filter(total_usage_limit__isnull=True).count()),
    ]


# --- Category: enrollments ---------------------------------------------------

def _enrollment_rows(filters: dict) -> list[list]:
    qs = Enrollment.objects.select_related(
        "student", "batch__program", "batch__campaign"
    )
    qs = _apply_date(qs, "enrollment_date", filters)
    qs = _apply_scope(qs, filters, prefix="batch__")
    if filters.get("status"):
        qs = qs.filter(status=filters["status"])
    return [
        [
            enrollment.enrollment_number,
            enrollment.student.full_name,
            enrollment.batch.program.name,
            enrollment.batch.campaign.name,
            enrollment.batch.name,
            enrollment.get_status_display(),
            enrollment.get_payment_status_display(),
            _dt(enrollment.enrollment_date),
            enrollment.original_price_snapshot,
            enrollment.discount_snapshot,
            enrollment.final_price_snapshot,
        ]
        for enrollment in qs
    ]


def _enrollment_summary(filters: dict) -> list[tuple[str, Any]]:
    base = _apply_date(Enrollment.objects.all(), "enrollment_date", filters)
    base = _apply_scope(base, filters, prefix="batch__")
    summary: list[tuple[str, Any]] = [("Total enrollments", base.count())]
    summary += _status_counts(base, Enrollment.Status.choices)
    total_value = base.aggregate(total=Sum("final_price_snapshot"))["total"]
    summary.append(("Final price total", total_value or Decimal("0")))
    return summary


# --- Category: projects ------------------------------------------------------

def _project_template_rows(filters: dict) -> list[list]:
    qs = Program.objects.select_related("branch")
    if filters.get("program") is not None:
        qs = qs.filter(pk=filters["program"])
    rows = []
    for program in qs:
        templates = ProjectTemplate.objects.filter(program=program)
        total = templates.count()
        approved = templates.filter(
            content_status__in=(ContentStatus.APPROVED, ContentStatus.ACTIVE)
        ).count()
        drafts = templates.filter(content_status=ContentStatus.DRAFT).count()
        review = templates.filter(content_status=ContentStatus.UNDER_REVIEW).count()
        rows.append(
            [
                program.program_code,
                program.name,
                total,
                approved,
                drafts,
                review,
                total - approved - drafts - review,
            ]
        )
    return rows


def _project_template_summary(filters: dict) -> list[tuple[str, Any]]:
    programs = Program.objects.all()
    if filters.get("program") is not None:
        programs = programs.filter(pk=filters["program"])
    templates = ProjectTemplate.objects.filter(program__in=programs)
    approved = templates.filter(
        content_status__in=(ContentStatus.APPROVED, ContentStatus.ACTIVE)
    ).count()
    drafts = templates.filter(content_status=ContentStatus.DRAFT).count()
    covered = templates.values("program_id").distinct().count()
    return [
        ("Total templates", templates.count()),
        ("Approved or active", approved),
        ("Drafts", drafts),
        ("Programs covered", covered),
    ]


def _project_delivery_rows(filters: dict) -> list[list]:
    qs = ProjectAllocation.objects.select_related(
        "enrollment__student", "enrollment__batch__program", "project_template"
    )
    qs = _apply_date(qs, "allocation_date", filters)
    qs = _apply_scope(qs, filters, prefix="enrollment__batch__")
    if filters.get("status"):
        qs = qs.filter(status=filters["status"])
    qs = qs.annotate(
        submission_count=Count("submissions"),
        late_count=Count("submissions", filter=Q(submissions__is_late=True)),
    )
    return [
        [
            allocation.enrollment.student.full_name,
            allocation.enrollment.enrollment_number,
            allocation.project_template.title,
            allocation.get_status_display(),
            _dt(allocation.allocation_date),
            _dt(allocation.due_date),
            allocation.submission_count,
            allocation.late_count,
        ]
        for allocation in qs
    ]


def _project_delivery_summary(filters: dict) -> list[tuple[str, Any]]:
    base = _apply_date(ProjectAllocation.objects.all(), "allocation_date", filters)
    base = _apply_scope(base, filters, prefix="enrollment__batch__")
    late_count = base.filter(submissions__is_late=True).distinct().count()
    return [
        ("Allocations", base.count()),
        (
            "Pending submissions",
            base.filter(
                status__in=(
                    ProjectAllocation.Status.SUBMITTED,
                    ProjectAllocation.Status.UNDER_REVIEW,
                )
            ).count(),
        ),
        ("Revision requests", base.filter(status=ProjectAllocation.Status.REVISION_REQUESTED).count()),
        ("Approvals", base.filter(status=ProjectAllocation.Status.APPROVED).count()),
        ("Rejections", base.filter(status=ProjectAllocation.Status.REJECTED).count()),
        ("Late submissions", late_count),
    ]


# --- Category: examinations --------------------------------------------------

def _examination_rows(filters: dict) -> list[list]:
    qs = ExaminationAssignment.objects.select_related(
        "enrollment__student", "enrollment__batch__program", "template"
    )
    qs = _apply_date(qs, "assigned_at", filters)
    qs = _apply_scope(qs, filters, prefix="enrollment__batch__")
    if filters.get("status"):
        qs = qs.filter(status=filters["status"])
    qs = qs.annotate(
        attempt_count=Count("attempts"),
        passed_count=Count("attempts", filter=Q(attempts__passed=True)),
    )
    rows = []
    for assignment in qs:
        if assignment.passed_count:
            result = "Passed"
        elif assignment.attempt_count:
            result = "Not passed"
        else:
            result = "No attempt"
        rows.append(
            [
                assignment.enrollment.student.full_name,
                assignment.enrollment.enrollment_number,
                assignment.template.title,
                _dt(assignment.assigned_at),
                assignment.get_status_display(),
                assignment.attempt_count,
                result,
            ]
        )
    return rows


def _examination_summary(filters: dict) -> list[tuple[str, Any]]:
    base = _apply_date(ExaminationAssignment.objects.all(), "assigned_at", filters)
    base = _apply_scope(base, filters, prefix="enrollment__batch__")
    if filters.get("status"):
        base = base.filter(status=filters["status"])
    attempts = ExamAttempt.objects.filter(assignment__in=base)
    graded = attempts.filter(status__in=(ExamAttempt.Status.SUBMITTED, ExamAttempt.Status.GRADED))
    passed = graded.filter(passed=True).count()
    failed = graded.filter(passed=False).count()
    settled = passed + failed
    pass_rate = round(passed / settled * 100, 1) if settled else 0
    average = graded.aggregate(avg=Sum("percentage"))["avg"]
    average = round(float(average) / settled, 1) if settled and average else 0
    return [
        ("Assignments", base.count()),
        ("Attempts", attempts.count()),
        ("Passed", passed),
        ("Failed", failed),
        ("Pass rate", f"{pass_rate}%"),
        ("Average score", f"{average}%"),
        ("Approved questions", QuestionBank.objects.filter(question_pool_filter()).count()),
    ]


def _question_coverage_rows(filters: dict) -> list[list]:
    difficulty_labels = dict(Program.Difficulty.choices)
    rows = []
    for row in content_coverage_rows():
        if (
            filters.get("program") is not None
            and row["program"].pk != filters["program"]
        ):
            continue
        rows.append(
            [
                row["program"].name,
                difficulty_labels.get(row["difficulty"], row["difficulty"]),
                row.get("questions_diploma", 0),
                row.get("questions_bca", 0),
                row.get("questions_btech", 0),
                row.get("questions_other", 0),
                row["question_total"],
                row["project_total"],
            ]
        )
    return rows


def _question_coverage_summary(filters: dict) -> list[tuple[str, Any]]:
    rows = _question_coverage_rows(filters)
    return [
        ("Questions in pool", QuestionBank.objects.filter(question_pool_filter()).count()),
        ("Coverage rows", len(rows)),
        ("Active project templates", sum(row[7] for row in rows)),
    ]


# --- Category: finance -------------------------------------------------------

def _verified_payments(filters: dict):
    qs = Payment.objects.filter(status=Payment.Status.VERIFIED).select_related(
        "enrollment__student", "enrollment__batch__program", "enrollment__batch__campaign"
    )
    qs = _apply_date(qs, "verified_at", filters)
    qs = _apply_scope(qs, filters, prefix="enrollment__batch__")
    return qs


def _revenue_rows(filters: dict) -> list[list]:
    return [
        [
            payment.enrollment.enrollment_number,
            payment.enrollment.student.full_name,
            payment.enrollment.batch.program.name,
            payment.enrollment.batch.campaign.name,
            payment.enrollment.batch.name,
            payment.get_payment_method_display(),
            payment.amount_paid,
            _dt(payment.verified_at),
        ]
        for payment in _verified_payments(filters)
    ]


def _revenue_summary(filters: dict) -> list[tuple[str, Any]]:
    qs = _verified_payments(filters)
    total = qs.aggregate(total=Sum("amount_paid"))["total"] or Decimal("0")
    count = qs.count()
    average = round(total / count, 2) if count else Decimal("0")
    return [
        ("Verified revenue", total),
        ("Verified payments", count),
        ("Average payment", average),
    ]


def _revenue_group_rows(filters: dict, field_name: str) -> list[list]:
    qs = _verified_payments(filters)
    values = qs.values(field_name).annotate(
        payments=Count("id"), revenue=Sum("amount_paid")
    ).order_by("-revenue")
    rows = []
    for row in values:
        label = row[field_name] or "Unassigned"
        rows.append([label, row["payments"], row["revenue"] or Decimal("0")])
    return rows


def _revenue_by_program_rows(filters: dict) -> list[list]:
    return _revenue_group_rows(filters, "enrollment__batch__program__name")


def _revenue_by_campaign_rows(filters: dict) -> list[list]:
    return _revenue_group_rows(filters, "enrollment__batch__campaign__name")


def _revenue_by_batch_rows(filters: dict) -> list[list]:
    qs = _verified_payments(filters)
    values = (
        qs.values("enrollment__batch__batch_code", "enrollment__batch__name")
        .annotate(payments=Count("id"), revenue=Sum("amount_paid"))
        .order_by("-revenue")
    )
    return [
        [
            f"{row['enrollment__batch__batch_code']} — {row['enrollment__batch__name']}",
            row["payments"],
            row["revenue"] or Decimal("0"),
        ]
        for row in values
    ]


def _revenue_group_summary(filters: dict, field_name: str) -> list[tuple[str, Any]]:
    qs = _verified_payments(filters)
    total = qs.aggregate(total=Sum("amount_paid"))["total"] or Decimal("0")
    count = qs.count()
    groups = qs.values(field_name).distinct().count()
    return [
        ("Verified revenue", total),
        ("Verified payments", count),
        ("Groups", groups),
    ]


def _revenue_by_program_summary(filters: dict) -> list[tuple[str, Any]]:
    return _revenue_group_summary(filters, "enrollment__batch__program__name")


def _revenue_by_campaign_summary(filters: dict) -> list[tuple[str, Any]]:
    return _revenue_group_summary(filters, "enrollment__batch__campaign__name")


def _revenue_by_batch_summary(filters: dict) -> list[tuple[str, Any]]:
    return _revenue_group_summary(filters, "enrollment__batch__batch_code")


def _payment_rows(filters: dict) -> list[list]:
    qs = Payment.objects.select_related(
        "enrollment__student", "enrollment__batch__program", "enrollment__batch__campaign"
    )
    qs = _apply_date(qs, "created_at", filters)
    qs = _apply_scope(qs, filters, prefix="enrollment__batch__")
    if filters.get("status"):
        qs = qs.filter(status=filters["status"])
    return [
        [
            payment.enrollment.enrollment_number,
            payment.enrollment.student.full_name,
            payment.enrollment.batch.program.name,
            payment.get_payment_method_display(),
            payment.final_amount,
            payment.amount_paid,
            payment.get_status_display(),
            _dt(payment.submitted_at),
            _dt(payment.verified_at),
        ]
        for payment in qs
    ]


def _payment_summary(filters: dict) -> list[tuple[str, Any]]:
    base = _apply_date(Payment.objects.all(), "created_at", filters)
    base = _apply_scope(base, filters, prefix="enrollment__batch__")
    collected = base.filter(status=Payment.Status.VERIFIED).aggregate(
        total=Sum("amount_paid")
    )["total"]
    summary: list[tuple[str, Any]] = [("Total payments", base.count())]
    for value, label in Payment.Status.choices:
        if value in (
            Payment.Status.PENDING,
            Payment.Status.SUBMITTED,
            Payment.Status.UNDER_REVIEW,
            Payment.Status.REJECTED,
            Payment.Status.VERIFIED,
        ):
            summary.append((label, base.filter(status=value).count()))
    summary.append(("Collected amount", collected or Decimal("0")))
    return summary


def _payment_method_rows(filters: dict) -> list[list]:
    qs = _apply_date(Payment.objects.all(), "created_at", filters)
    qs = _apply_scope(qs, filters, prefix="enrollment__batch__")
    if filters.get("status"):
        qs = qs.filter(status=filters["status"])
    labels = dict(Payment.Method.choices)
    rows = []
    for row in qs.values("payment_method").annotate(
        payments=Count("id"),
        verified=Count("id", filter=Q(status=Payment.Status.VERIFIED)),
        collected=Sum("amount_paid", filter=Q(status=Payment.Status.VERIFIED)),
    ).order_by("payment_method"):
        rows.append(
            [
                labels.get(row["payment_method"], row["payment_method"]),
                row["payments"],
                row["verified"],
                row["collected"] or Decimal("0"),
            ]
        )
    return rows


def _payment_method_summary(filters: dict) -> list[tuple[str, Any]]:
    qs = _apply_date(Payment.objects.all(), "created_at", filters)
    qs = _apply_scope(qs, filters, prefix="enrollment__batch__")
    collected = qs.filter(status=Payment.Status.VERIFIED).aggregate(
        total=Sum("amount_paid")
    )["total"]
    return [
        ("Payment methods", qs.values("payment_method").distinct().count()),
        ("Total payments", qs.count()),
        ("Collected amount", collected or Decimal("0")),
    ]


def _discount_rows(filters: dict) -> list[list]:
    qs = InternshipOffer.objects.select_related("campaign", "batch")
    qs = _apply_scope(qs, filters)
    qs = _apply_date(qs, "created_at", filters)
    if filters.get("status") == "ACTIVE":
        qs = qs.filter(is_active=True)
    elif filters.get("status") == "INACTIVE":
        qs = qs.filter(is_active=False)
    rows = []
    for offer in qs:
        applied = offer.enrollments.all()
        granted = applied.aggregate(total=Sum("discount_snapshot"))["total"]
        rows.append(
            [
                offer.name,
                offer.offer_code,
                offer.get_offer_type_display(),
                f"{offer.get_discount_type_display()} {offer.discount_value}",
                _offer_scope(offer),
                offer.usage_count,
                applied.count(),
                granted or Decimal("0"),
            ]
        )
    return rows


def _discount_summary(filters: dict) -> list[tuple[str, Any]]:
    offers = _apply_scope(InternshipOffer.objects.all(), filters)
    offers = _apply_date(offers, "created_at", filters)
    if filters.get("status") == "ACTIVE":
        offers = offers.filter(is_active=True)
    elif filters.get("status") == "INACTIVE":
        offers = offers.filter(is_active=False)
    enrollments = _apply_scope(Enrollment.objects.all(), filters, prefix="batch__")
    discounted = enrollments.filter(discount_snapshot__gt=0)
    granted = discounted.aggregate(total=Sum("discount_snapshot"))["total"]
    return [
        ("Total offers", offers.count()),
        ("Active offers", offers.filter(is_active=True).count()),
        ("Enrollments with discount", discounted.count()),
        ("Total discount granted", granted or Decimal("0")),
    ]


# --- Category: certificates --------------------------------------------------

def _certificate_rows(filters: dict) -> list[list]:
    qs = Certificate.objects.select_related(
        "enrollment__student", "enrollment__batch__program", "enrollment__batch__campaign"
    )
    qs = _apply_date(qs, "issued_at", filters)
    qs = _apply_scope(qs, filters, prefix="enrollment__batch__")
    if filters.get("status"):
        qs = qs.filter(status=filters["status"])
    return [
        [
            certificate.certificate_number,
            certificate.student_name_snapshot,
            certificate.program_name_snapshot,
            certificate.campaign_name_snapshot,
            certificate.batch_name_snapshot,
            certificate.get_status_display(),
            _day(certificate.issue_date),
            certificate.score_snapshot,
        ]
        for certificate in qs
    ]


def _certificate_summary(filters: dict) -> list[tuple[str, Any]]:
    base = _apply_date(Certificate.objects.all(), "issued_at", filters)
    base = _apply_scope(base, filters, prefix="enrollment__batch__")
    summary: list[tuple[str, Any]] = [("Issued certificates", base.count())]
    summary += _status_counts(base, Certificate.Status.choices)
    eligible = _apply_scope(eligible_enrollments_queryset(), filters, prefix="batch__")
    summary.append(("Eligible but not issued", eligible.count()))
    return summary


# --- Category: email ---------------------------------------------------------

def _email_rows(filters: dict) -> list[list]:
    qs = EmailDeliveryLog.objects.all()
    qs = _apply_date(qs, "created_at", filters)
    if filters.get("status"):
        qs = qs.filter(status=filters["status"])
    return [
        [
            log.event,
            log.recipient,
            log.subject,
            log.get_status_display(),
            log.attempts,
            _dt(log.sent_at),
            _dt(log.created_at),
        ]
        for log in qs
    ]


def _email_summary(filters: dict) -> list[tuple[str, Any]]:
    base = _apply_date(EmailDeliveryLog.objects.all(), "created_at", filters)
    summary: list[tuple[str, Any]] = [("Total emails", base.count())]
    summary += _status_counts(base, EmailDeliveryLog.Status.choices)
    return summary


# --- Registration ------------------------------------------------------------

_register(
    key="student-registrations",
    title="Student registrations",
    category=CAT_REGISTRATIONS,
    description="Every registered student with status, branch and qualification.",
    headers=(
        "Student", "Enrollment no", "Username", "Status", "Branch",
        "Qualification", "Registered on",
    ),
    supports=("date", "status"),
    status_choices=tuple(StudentProfile.Status.choices),
    builder=_registration_rows,
    summary_fn=_registration_summary,
)

_register(
    key="registrations-by-branch",
    title="Registrations by branch",
    category=CAT_REGISTRATIONS,
    description="Registration counts grouped by academic branch.",
    headers=("Branch", "Total", "Active", "Pending", "Suspended", "Rejected"),
    supports=("date",),
    status_choices=(),
    builder=_registrations_by_branch_rows,
    summary_fn=_registrations_by_branch_summary,
)

_register(
    key="registrations-by-date",
    title="Registrations by date",
    category=CAT_REGISTRATIONS,
    description="Daily registration volume over the selected period.",
    headers=("Date", "Registrations"),
    supports=("date",),
    status_choices=(),
    builder=_registrations_by_date_rows,
    summary_fn=_registrations_by_date_summary,
)

_register(
    key="programs",
    title="Programs",
    category=CAT_PROGRAMS,
    description="Programs with batches and seat-holding enrollment counts.",
    headers=(
        "Code", "Program", "Branch", "Difficulty", "Active", "Batches",
        "Enrolled seats",
    ),
    supports=("program", "status"),
    status_choices=ACTIVE_INACTIVE,
    builder=_programs_rows,
    summary_fn=_programs_summary,
)

_register(
    key="campaign-enrollment",
    title="Campaign & batch enrollment",
    category=CAT_PROGRAMS,
    description="Enrollment per batch with occupied and available seats.",
    headers=(
        "Campaign", "Batch", "Program", "Status", "Capacity", "Enrolled",
        "Available seats", "Starts",
    ),
    supports=("program", "campaign", "batch", "status"),
    status_choices=tuple(InternshipBatch.Status.choices),
    builder=_campaign_enrollment_rows,
    summary_fn=_campaign_enrollment_summary,
)

_register(
    key="offer-usage",
    title="Offer usage",
    category=CAT_PROGRAMS,
    description="Offers with redemption counts and usage limits.",
    headers=(
        "Offer", "Code", "Type", "Discount", "Scope", "Usage", "Limit",
        "Active", "Enrollments",
    ),
    supports=("campaign", "batch", "status", "date"),
    status_choices=ACTIVE_INACTIVE,
    builder=_offer_rows,
    summary_fn=_offer_summary,
)

_register(
    key="enrollments",
    title="Enrollments",
    category=CAT_ENROLLMENTS,
    description="Enrollments with pricing snapshots and payment status.",
    headers=(
        "Enrollment no", "Student", "Program", "Campaign", "Batch", "Status",
        "Payment status", "Enrolled on", "Original price", "Discount",
        "Final price",
    ),
    supports=("date", "program", "campaign", "batch", "status"),
    status_choices=tuple(Enrollment.Status.choices),
    builder=_enrollment_rows,
    summary_fn=_enrollment_summary,
)

_register(
    key="project-templates",
    title="Project templates by program",
    category=CAT_PROJECTS,
    description="Template counts per program grouped by content status.",
    headers=(
        "Code", "Program", "Templates", "Approved or active", "Drafts",
        "Under review", "Other",
    ),
    supports=("program",),
    status_choices=(),
    builder=_project_template_rows,
    summary_fn=_project_template_summary,
)

_register(
    key="project-delivery",
    title="Project delivery",
    category=CAT_PROJECTS,
    description="Allocations with submissions, revisions and late work.",
    headers=(
        "Student", "Enrollment no", "Project", "Status", "Allocated on",
        "Due date", "Submissions", "Late submissions",
    ),
    supports=("date", "program", "campaign", "batch", "status"),
    status_choices=tuple(ProjectAllocation.Status.choices),
    builder=_project_delivery_rows,
    summary_fn=_project_delivery_summary,
)

_register(
    key="examinations",
    title="Examinations",
    category=CAT_EXAMINATIONS,
    description="Assignments with attempts, pass rate and average score.",
    headers=(
        "Student", "Enrollment no", "Template", "Assigned on", "Status",
        "Attempts", "Result",
    ),
    supports=("date", "program", "campaign", "batch", "status"),
    status_choices=tuple(ExaminationAssignment.Status.choices),
    builder=_examination_rows,
    summary_fn=_examination_summary,
)

_register(
    key="question-coverage",
    title="Question coverage",
    category=CAT_EXAMINATIONS,
    description="Approved question pool per program and difficulty.",
    headers=(
        "Program", "Difficulty", "Diploma", "BCA", "B.Tech", "Other",
        "Total questions", "Active projects",
    ),
    supports=("program",),
    status_choices=(),
    builder=_question_coverage_rows,
    summary_fn=_question_coverage_summary,
)

_register(
    key="revenue",
    title="Verified revenue",
    category=CAT_FINANCE,
    description="Realised revenue: verified payments only.",
    headers=(
        "Enrollment no", "Student", "Program", "Campaign", "Batch", "Method",
        "Amount paid", "Verified on",
    ),
    supports=("date", "program", "campaign", "batch"),
    status_choices=(),
    builder=_revenue_rows,
    summary_fn=_revenue_summary,
)

_register(
    key="revenue-by-program",
    title="Revenue by program",
    category=CAT_FINANCE,
    description="Verified revenue grouped by program.",
    headers=("Program", "Verified payments", "Revenue"),
    supports=("date", "program"),
    status_choices=(),
    builder=_revenue_by_program_rows,
    summary_fn=_revenue_by_program_summary,
)

_register(
    key="revenue-by-campaign",
    title="Revenue by campaign",
    category=CAT_FINANCE,
    description="Verified revenue grouped by campaign.",
    headers=("Campaign", "Verified payments", "Revenue"),
    supports=("date", "program", "campaign"),
    status_choices=(),
    builder=_revenue_by_campaign_rows,
    summary_fn=_revenue_by_campaign_summary,
)

_register(
    key="revenue-by-batch",
    title="Revenue by batch",
    category=CAT_FINANCE,
    description="Verified revenue grouped by batch.",
    headers=("Batch", "Verified payments", "Revenue"),
    supports=("date", "program", "campaign", "batch"),
    status_choices=(),
    builder=_revenue_by_batch_rows,
    summary_fn=_revenue_by_batch_summary,
)

_register(
    key="payments",
    title="Payments",
    category=CAT_FINANCE,
    description="All payments with status, method and amounts. No proofs.",
    headers=(
        "Enrollment no", "Student", "Program", "Method", "Final amount",
        "Amount paid", "Status", "Submitted on", "Verified on",
    ),
    supports=("date", "program", "campaign", "batch", "status"),
    status_choices=tuple(Payment.Status.choices),
    builder=_payment_rows,
    summary_fn=_payment_summary,
)

_register(
    key="payment-methods",
    title="Payment methods",
    category=CAT_FINANCE,
    description="Payment volume and collections grouped by method.",
    headers=("Method", "Payments", "Verified", "Collected"),
    supports=("date", "program", "campaign", "batch", "status"),
    status_choices=tuple(Payment.Status.choices),
    builder=_payment_method_rows,
    summary_fn=_payment_method_summary,
)

_register(
    key="discounts",
    title="Discounts",
    category=CAT_FINANCE,
    description="Offers with granted discounts across enrollments.",
    headers=(
        "Offer", "Code", "Type", "Discount", "Scope", "Redemptions",
        "Enrollments", "Discount granted",
    ),
    supports=("campaign", "batch", "status", "date"),
    status_choices=ACTIVE_INACTIVE,
    builder=_discount_rows,
    summary_fn=_discount_summary,
)

_register(
    key="certificates",
    title="Certificates",
    category=CAT_CERTIFICATES,
    description="Issued certificates plus eligible-but-not-issued enrollments.",
    headers=(
        "Certificate no", "Student", "Program", "Campaign", "Batch", "Status",
        "Issued on", "Score",
    ),
    supports=("date", "program", "campaign", "batch", "status"),
    status_choices=tuple(Certificate.Status.choices),
    builder=_certificate_rows,
    summary_fn=_certificate_summary,
)

_register(
    key="email-deliveries",
    title="Email deliveries",
    category=CAT_EMAIL,
    description="Workflow email delivery log with retry status.",
    headers=(
        "Event", "Recipient", "Subject", "Status", "Attempts", "Sent at",
        "Created at",
    ),
    supports=("date", "status"),
    status_choices=tuple(EmailDeliveryLog.Status.choices),
    builder=_email_rows,
    summary_fn=_email_summary,
)
