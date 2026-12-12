"""Read-only analytics service for the Analytics & Live Dashboard.

Every helper aggregates existing rows with the ORM (``count``,
``aggregate``, ``values``/``annotate``). Nothing is inserted, updated or
deleted and no business workflow is triggered. Results are JSON-safe
(``Decimal`` values are converted to ``float``) for the dashboard's
lightweight refresh endpoint.

Scope rules for filters (mirrors the reporting portal convention where a
status filter narrows detail rows only, so breakdown cards keep their
meaning):

* ``date`` applies everywhere a timestamp exists.
* ``action`` / ``role`` apply to the audit section.
* ``result`` narrows audit detail charts and the total-events KPI, but
  never the result-split breakdown (the breakdown *is* the result
  dimension).
* ``category`` applies to the report/export section only.
* Snapshot KPIs (active accounts, pending payments) are current-state
  totals and ignore the date range.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Iterable

from django.db.models import Count, Q, Sum
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from certificates.models import Certificate
from enrollments.models import Enrollment
from examinations.models import ExamAttempt
from payments.models import Payment
from reports.models import ExportHistory
from reports.services import REPORTS

DEFAULT_RANGE_DAYS = 30
TIMELINE_FILL_LIMIT_DAYS = 366
TOP_N = 10

EXPORT_CATEGORY_AUDIT = "Audit log"
UNAVAILABLE = "Data unavailable"

AUDIT_RESULT_VALUES = frozenset(value for value, _ in AuditLog.ResultStatus.choices)

GRADABLE_ATTEMPT_STATUSES = (
    ExamAttempt.Status.SUBMITTED,
    ExamAttempt.Status.GRADED,
)

CHART_SECTIONS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "audit",
        "Audit analytics",
        (
            "audit_timeline",
            "audit_result_split",
            "audit_top_actions",
            "audit_top_users",
            "audit_operation_split",
            "audit_failures",
        ),
    ),
    (
        "auth",
        "Authentication analytics",
        (
            "auth_logins_timeline",
            "auth_logouts_timeline",
            "auth_outcomes",
            "auth_failures_timeline",
        ),
    ),
    (
        "reports",
        "Report analytics",
        (
            "reports_timeline",
            "export_categories",
            "report_status_distribution",
        ),
    ),
    (
        "business",
        "Business analytics",
        (
            "enrollments_timeline",
            "enrollment_statuses",
            "payments_timeline",
            "payment_statuses",
            "certificates_timeline",
            "certificate_statuses",
            "exam_attempts_timeline",
            "exam_pass_fail",
        ),
    ),
)


class FilterError(Exception):
    """Raised when analytics filter input cannot be reconciled."""


# --- Filter parsing ----------------------------------------------------------

def _parse_date(value) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def default_date_from(today: date | None = None) -> date:
    today = today or timezone.localdate()
    return today - timedelta(days=DEFAULT_RANGE_DAYS - 1)


def report_category_choices() -> list[str]:
    """Known export/report categories (registry categories + audit log)."""
    categories = {definition.category for definition in REPORTS.values()}
    categories.add(EXPORT_CATEGORY_AUDIT)
    return sorted(categories)


def _export_keys_for_category(category: str) -> list[str] | None:
    if not category:
        return None
    keys = [
        key for key, definition in REPORTS.items() if definition.category == category
    ]
    if category == EXPORT_CATEGORY_AUDIT:
        keys.append("audit-log")
    return keys


def parse_analytics_filters(params) -> dict:
    """Validate query parameters into a normalised analytics filter dict.

    Unparseable dates fall back to the default 30-day window (the
    reporting portal's lenient convention); an explicit inverted range
    raises :class:`FilterError` so the client can show a clear message.
    """
    today = timezone.localdate()
    date_from = _parse_date(params.get("date_from"))
    date_to = _parse_date(params.get("date_to"))
    date_from = date_from or default_date_from(today)
    date_to = date_to or today
    if date_from > date_to:
        raise FilterError("The from date must be on or before the to date.")

    action = str(params.get("action") or "").strip()[:100]
    role = str(params.get("role") or "").strip()[:50]

    result = str(params.get("result") or "").strip()
    if result and result not in AUDIT_RESULT_VALUES:
        result = ""

    category = str(params.get("category") or "").strip()
    if category and category not in set(report_category_choices()):
        category = ""

    return {
        "date_from": date_from,
        "date_to": date_to,
        "action": action,
        "role": role,
        "result": result,
        "category": category,
    }


def filters_as_params(filters: dict) -> dict:
    """Echo the applied filters as JSON-safe strings."""
    return {
        "date_from": filters["date_from"].isoformat(),
        "date_to": filters["date_to"].isoformat(),
        "action": filters["action"],
        "role": filters["role"],
        "result": filters["result"],
        "category": filters["category"],
    }


# --- Query helpers (all read-only) ------------------------------------------

def _in_range(qs, field_name: str, filters: dict):
    return qs.filter(
        **{
            f"{field_name}__date__gte": filters["date_from"],
            f"{field_name}__date__lte": filters["date_to"],
        }
    )


def _audit_qs(filters: dict, *, action=True, role=True, result=True):
    qs = _in_range(AuditLog.objects.all(), "timestamp", filters)
    if action and filters["action"]:
        qs = qs.filter(action=filters["action"])
    if role and filters["role"]:
        qs = qs.filter(user_role=filters["role"])
    if result and filters["result"]:
        qs = qs.filter(result_status=filters["result"])
    return qs


def _auth_qs(filters: dict, action_name: str):
    """Login/logout/failed rows: date + role only (self-filtered by action)."""
    qs = _in_range(AuditLog.objects.all(), "timestamp", filters)
    qs = qs.filter(action=action_name)
    if filters["role"]:
        qs = qs.filter(user_role=filters["role"])
    return qs


def _date_labels(date_from: date, date_to: date) -> list[date]:
    span = (date_to - date_from).days
    if span < 0 or span >= TIMELINE_FILL_LIMIT_DAYS:
        return []
    return [date_from + timedelta(days=i) for i in range(span + 1)]


def _filled_timeline(rows: Iterable[dict], day_key: str, filters: dict, value_key: str = "n"):
    """Turn ``values(day)`` rows into a continuous (labels, values, total)."""
    sorted_rows = sorted(
        (row for row in rows if row.get(day_key) is not None),
        key=lambda row: row[day_key],
    )
    by_day = {row[day_key]: row for row in sorted_rows}
    total = sum(row[value_key] or 0 for row in sorted_rows)
    labels_days = _date_labels(filters["date_from"], filters["date_to"])
    if labels_days:
        labels = [day.isoformat() for day in labels_days]
        values = [by_day[day][value_key] or 0 if day in by_day else 0 for day in labels_days]
        return labels, values, total
    labels = [row[day_key].isoformat() for row in sorted_rows]
    values = [row[value_key] or 0 for row in sorted_rows]
    return labels, values, total


def _chart(
    chart_id: str,
    title: str,
    kind: str,
    labels: list,
    values: list,
    *,
    x_label: str = "",
    y_label: str = "",
    note: str = "",
    available: bool = True,
) -> dict:
    empty = len(labels) == 0 or all(v in (0, 0.0, None) for v in values)
    if not available:
        empty = True
    return {
        "id": chart_id,
        "title": title,
        "kind": kind,
        "x_label": x_label,
        "y_label": y_label,
        "labels": labels,
        "series": [{"label": y_label or title, "data": values}],
        "empty": empty,
        "available": available,
        "note": note,
    }


def _unavailable_chart(chart_id: str, title: str, kind: str, note: str) -> dict:
    return _chart(
        chart_id,
        title,
        kind,
        [],
        [],
        note=note,
        available=False,
    )


def _status_counts(qs, field: str, choices) -> tuple[list[str], list[int]]:
    counts = {
        row[field]: row["n"]
        for row in qs.values(field).annotate(n=Count("id"))
    }
    labels = [label for _value, label in choices]
    values = [counts.get(value, 0) for value, _label in choices]
    return labels, values


def _crud_bucket(action: str) -> str:
    """Derive a Create/Update/Delete/Auth/Other bucket from an action name.

    Presentation-only grouping of real action strings; actions that do not
    match the documented suffixes fall into "Other".
    """
    name = (action or "").upper()
    if name.startswith("LOGIN") or name == "LOGOUT" or "PASSWORD" in name:
        return "Authentication"
    if name.endswith(("CREATED", "REGISTERED", "ISSUED", "GENERATED")):
        return "Create"
    if name.endswith(("UPDATED", "CHANGED", "REVISED")):
        return "Update"
    if name.endswith(("DELETED", "REMOVED")):
        return "Delete"
    return "Other"


# --- KPI cards ---------------------------------------------------------------

def _kpi(key: str, label: str, value, hint: str, available: bool = True) -> dict:
    if not available or value is None:
        return {
            "key": key,
            "label": label,
            "value": None,
            "display": UNAVAILABLE,
            "hint": hint,
            "available": False,
        }
    if isinstance(value, float):
        display = f"{value:,.2f}".rstrip("0").rstrip(".")
    else:
        display = f"{int(value):,}"
    return {
        "key": key,
        "label": label,
        "value": value,
        "display": display,
        "hint": hint,
        "available": True,
    }


def _build_kpis(filters: dict) -> list[dict]:
    audit_all = _audit_qs(filters)
    audit_scoped = _audit_qs(filters, result=False)

    registered = _in_range(User.objects.all(), "date_joined", filters).count()
    signed_in = (
        _auth_qs(filters, "LOGIN").exclude(user=None).values("user").distinct().count()
    )
    active_accounts = User.objects.filter(
        account_status=User.AccountStatus.ACTIVE
    ).count()

    export_keys = _export_keys_for_category(filters["category"])
    exports = _in_range(ExportHistory.objects.all(), "generated_at", filters)
    if export_keys is not None:
        exports = exports.filter(report_key__in=export_keys)

    reports_qs = _in_range(
        AuditLog.objects.filter(action="REPORT_GENERATED"), "timestamp", filters
    )
    if export_keys is not None:
        reports_qs = reports_qs.filter(new_value__report__in=export_keys)

    pending_payments = Payment.objects.filter(
        status__in=(Payment.Status.SUBMITTED, Payment.Status.UNDER_REVIEW)
    ).count()

    return [
        _kpi(
            "audit_events",
            "Audit events",
            audit_all.count(),
            "Selected period",
        ),
        _kpi(
            "registered_users",
            "Registered users",
            registered,
            "Joined in selected period",
        ),
        _kpi(
            "active_accounts",
            "Active accounts",
            active_accounts,
            "Current account status",
        ),
        _kpi(
            "signed_in_users",
            "Users signed in",
            signed_in,
            "Distinct users with a login in period",
        ),
        _kpi(
            "reports_generated",
            "Reports generated",
            reports_qs.count(),
            "Report views in selected period",
        ),
        _kpi(
            "csv_exports",
            "CSV exports",
            exports.count(),
            "Export history in selected period",
        ),
        _kpi(
            "successful_activities",
            "Successful activities",
            audit_scoped.filter(result_status=AuditLog.ResultStatus.SUCCESS).count(),
            "SUCCESS rows in period",
        ),
        _kpi(
            "failed_activities",
            "Failed activities",
            audit_scoped.filter(result_status=AuditLog.ResultStatus.FAILURE).count(),
            "FAILURE rows in period",
        ),
        _kpi(
            "denied_activities",
            "Denied activities",
            audit_scoped.filter(result_status=AuditLog.ResultStatus.DENIED).count(),
            "DENIED rows in period",
        ),
        _kpi(
            "payments_pending",
            "Payments pending review",
            pending_payments,
            "Current queue (submitted or under review)",
        ),
    ]


# --- Charts ------------------------------------------------------------------

def _audit_charts(filters: dict) -> dict:
    charts: dict[str, dict] = {}

    rows = (
        _audit_qs(filters)
        .values("timestamp__date")
        .annotate(n=Count("id"))
        .order_by("timestamp__date")
    )
    labels, values, total = _filled_timeline(rows, "timestamp__date", filters)
    charts["audit_timeline"] = _chart(
        "audit_timeline",
        "Audit activity over time",
        "line",
        labels,
        values,
        x_label="Date",
        y_label="Events",
    )

    split_qs = _audit_qs(filters, result=False)
    split_labels, split_values = _status_counts(
        split_qs, "result_status", AuditLog.ResultStatus.choices
    )
    charts["audit_result_split"] = _chart(
        "audit_result_split",
        "Activity by result",
        "doughnut",
        split_labels,
        split_values,
        y_label="Events",
    )

    top_actions = list(
        _audit_qs(filters)
        .values("action")
        .annotate(n=Count("id"))
        .order_by("-n", "action")[:TOP_N]
    )
    charts["audit_top_actions"] = _chart(
        "audit_top_actions",
        "Top actions",
        "bar",
        [row["action"] for row in top_actions],
        [row["n"] for row in top_actions],
        x_label="Action",
        y_label="Events",
    )

    top_users = list(
        _audit_qs(filters)
        .values("user__username")
        .annotate(n=Count("id"))
        .order_by("-n")[:TOP_N]
    )
    charts["audit_top_users"] = _chart(
        "audit_top_users",
        "User activity distribution",
        "bar",
        [row["user__username"] or "system" for row in top_users],
        [row["n"] for row in top_users],
        x_label="User",
        y_label="Events",
    )

    bucket_order = ["Create", "Update", "Delete", "Authentication", "Other"]
    bucket_counts = {bucket: 0 for bucket in bucket_order}
    for row in _audit_qs(filters, result=False).values("action").annotate(n=Count("id")):
        bucket_counts[_crud_bucket(row["action"])] += row["n"]
    charts["audit_operation_split"] = _chart(
        "audit_operation_split",
        "Create, update & delete operations",
        "bar",
        bucket_order,
        [bucket_counts[bucket] for bucket in bucket_order],
        x_label="Operation type (derived from action names)",
        y_label="Events",
    )

    failure_rows = list(
        _audit_qs(filters, result=False)
        .filter(result_status__in=(
            AuditLog.ResultStatus.FAILURE,
            AuditLog.ResultStatus.DENIED,
        ))
        .values("action")
        .annotate(n=Count("id"))
        .order_by("-n", "action")[:TOP_N]
    )
    charts["audit_failures"] = _chart(
        "audit_failures",
        "Failed & denied activities",
        "bar",
        [row["action"] for row in failure_rows],
        [row["n"] for row in failure_rows],
        x_label="Action",
        y_label="Events",
    )

    if total == 0 and not any(values):
        charts["audit_timeline"]["empty"] = True
    return charts


def _auth_charts(filters: dict) -> dict:
    charts: dict[str, dict] = {}

    login_rows = (
        _auth_qs(filters, "LOGIN")
        .values("timestamp__date")
        .annotate(n=Count("id"))
        .order_by("timestamp__date")
    )
    labels, values, _total = _filled_timeline(login_rows, "timestamp__date", filters)
    charts["auth_logins_timeline"] = _chart(
        "auth_logins_timeline",
        "Login activity over time",
        "line",
        labels,
        values,
        x_label="Date",
        y_label="Logins",
    )

    logout_rows = (
        _auth_qs(filters, "LOGOUT")
        .values("timestamp__date")
        .annotate(n=Count("id"))
        .order_by("timestamp__date")
    )
    labels, values, _total = _filled_timeline(logout_rows, "timestamp__date", filters)
    charts["auth_logouts_timeline"] = _chart(
        "auth_logouts_timeline",
        "Logout activity over time",
        "line",
        labels,
        values,
        x_label="Date",
        y_label="Logouts",
    )

    login_count = _auth_qs(filters, "LOGIN").count()
    failed_count = _auth_qs(filters, "LOGIN_FAILED").count()
    charts["auth_outcomes"] = _chart(
        "auth_outcomes",
        "Successful vs failed logins",
        "doughnut",
        ["Successful logins", "Failed logins"],
        [login_count, failed_count],
        y_label="Attempts",
    )

    failed_rows = (
        _auth_qs(filters, "LOGIN_FAILED")
        .values("timestamp__date")
        .annotate(n=Count("id"))
        .order_by("timestamp__date")
    )
    labels, values, _total = _filled_timeline(failed_rows, "timestamp__date", filters)
    charts["auth_failures_timeline"] = _chart(
        "auth_failures_timeline",
        "Failed login attempts over time",
        "line",
        labels,
        values,
        x_label="Date",
        y_label="Failed attempts",
    )
    return charts


def _report_charts(filters: dict) -> dict:
    charts: dict[str, dict] = {}

    reports_qs = _in_range(
        AuditLog.objects.filter(action="REPORT_GENERATED"), "timestamp", filters
    )
    export_keys = _export_keys_for_category(filters["category"])
    if export_keys is not None:
        reports_qs = reports_qs.filter(new_value__report__in=export_keys)
    rows = (
        reports_qs.values("timestamp__date")
        .annotate(n=Count("id"))
        .order_by("timestamp__date")
    )
    labels, values, _total = _filled_timeline(rows, "timestamp__date", filters)
    charts["reports_timeline"] = _chart(
        "reports_timeline",
        "Reports generated over time",
        "line",
        labels,
        values,
        x_label="Date",
        y_label="Reports generated",
    )

    exports = _in_range(ExportHistory.objects.all(), "generated_at", filters)
    if export_keys is not None:
        exports = exports.filter(report_key__in=export_keys)
    key_counts = {
        row["report_key"]: row["n"]
        for row in exports.values("report_key").annotate(n=Count("id"))
    }
    category_totals: dict[str, int] = {}
    for key, count in key_counts.items():
        if key == "audit-log":
            category = EXPORT_CATEGORY_AUDIT
        else:
            definition = REPORTS.get(key)
            category = definition.category if definition else "Other"
        category_totals[category] = category_totals.get(category, 0) + count
    ordered = sorted(category_totals.items(), key=lambda item: (-item[1], item[0]))
    charts["export_categories"] = _chart(
        "export_categories",
        "CSV exports by report category",
        "doughnut",
        [name for name, _count in ordered],
        [count for _name, count in ordered],
        y_label="Exports",
    )

    charts["report_status_distribution"] = _unavailable_chart(
        "report_status_distribution",
        "Report generation status distribution",
        "doughnut",
        "Report generation success/failure status is not tracked by the "
        "existing reporting model, so this metric is unavailable.",
    )
    return charts


def _business_charts(filters: dict) -> dict:
    charts: dict[str, dict] = {}

    enrollment_qs = _in_range(Enrollment.objects.all(), "enrollment_date", filters)
    rows = (
        enrollment_qs.values("enrollment_date__date")
        .annotate(n=Count("id"))
        .order_by("enrollment_date__date")
    )
    labels, values, _total = _filled_timeline(
        rows, "enrollment_date__date", filters
    )
    charts["enrollments_timeline"] = _chart(
        "enrollments_timeline",
        "Enrollments over time",
        "line",
        labels,
        values,
        x_label="Date",
        y_label="Enrollments",
    )
    status_labels, status_values = _status_counts(
        enrollment_qs, "status", Enrollment.Status.choices
    )
    charts["enrollment_statuses"] = _chart(
        "enrollment_statuses",
        "Enrollment status distribution",
        "doughnut",
        status_labels,
        status_values,
        y_label="Enrollments",
    )

    verified = _in_range(
        Payment.objects.filter(status=Payment.Status.VERIFIED), "verified_at", filters
    )
    revenue_rows = list(
        verified.values("verified_at__date")
        .annotate(revenue=Sum("amount_paid"), n=Count("id"))
        .order_by("verified_at__date")
    )
    payment_count = sum(row["n"] for row in revenue_rows)
    labels_days = _date_labels(filters["date_from"], filters["date_to"])
    if labels_days and payment_count:
        by_day = {row["verified_at__date"]: row for row in revenue_rows}
        labels = [day.isoformat() for day in labels_days]
        values = [
            float(by_day[day]["revenue"] or 0) if day in by_day else 0.0
            for day in labels_days
        ]
    else:
        labels = [row["verified_at__date"].isoformat() for row in revenue_rows]
        values = [float(row["revenue"] or 0) for row in revenue_rows]
    charts["payments_timeline"] = _chart(
        "payments_timeline",
        "Verified revenue over time",
        "line",
        labels,
        values,
        x_label="Date",
        y_label="Revenue (verified payments)",
    )
    if payment_count == 0:
        charts["payments_timeline"]["empty"] = True

    payment_qs = _in_range(Payment.objects.all(), "created_at", filters)
    status_labels, status_values = _status_counts(
        payment_qs, "status", Payment.Status.choices
    )
    charts["payment_statuses"] = _chart(
        "payment_statuses",
        "Payment status distribution",
        "doughnut",
        status_labels,
        status_values,
        y_label="Payments",
    )

    certificate_qs = _in_range(Certificate.objects.all(), "issued_at", filters)
    rows = (
        certificate_qs.values("issued_at__date")
        .annotate(n=Count("id"))
        .order_by("issued_at__date")
    )
    labels, values, _total = _filled_timeline(rows, "issued_at__date", filters)
    charts["certificates_timeline"] = _chart(
        "certificates_timeline",
        "Certificates issued over time",
        "line",
        labels,
        values,
        x_label="Date",
        y_label="Certificates",
    )
    status_labels, status_values = _status_counts(
        certificate_qs, "status", Certificate.Status.choices
    )
    charts["certificate_statuses"] = _chart(
        "certificate_statuses",
        "Certificate status distribution",
        "doughnut",
        status_labels,
        status_values,
        y_label="Certificates",
    )

    attempt_qs = _in_range(ExamAttempt.objects.all(), "started_at", filters)
    rows = (
        attempt_qs.values("started_at__date")
        .annotate(n=Count("id"))
        .order_by("started_at__date")
    )
    labels, values, _total = _filled_timeline(rows, "started_at__date", filters)
    charts["exam_attempts_timeline"] = _chart(
        "exam_attempts_timeline",
        "Examination attempts over time",
        "line",
        labels,
        values,
        x_label="Date",
        y_label="Attempts",
    )

    graded = attempt_qs.filter(status__in=GRADABLE_ATTEMPT_STATUSES)
    passed = graded.filter(passed=True).count()
    failed = graded.filter(passed=False).count()
    charts["exam_pass_fail"] = _chart(
        "exam_pass_fail",
        "Graded attempts: passed vs failed",
        "bar",
        ["Passed", "Failed"],
        [passed, failed],
        x_label="Result",
        y_label="Attempts",
    )
    return charts


# --- Payload -----------------------------------------------------------------

def build_analytics_payload(filters: dict) -> dict:
    """Assemble the full read-only dashboard payload for one request."""
    charts: dict[str, dict] = {}
    charts.update(_audit_charts(filters))
    charts.update(_auth_charts(filters))
    charts.update(_report_charts(filters))
    charts.update(_business_charts(filters))

    sections = [
        {"id": section_id, "title": title, "charts": list(chart_ids)}
        for section_id, title, chart_ids in CHART_SECTIONS
    ]

    return {
        "generated_at": timezone.localtime(timezone.now()).strftime(
            "%d %b %Y, %H:%M:%S"
        ),
        "filters": filters_as_params(filters),
        "kpis": _build_kpis(filters),
        "sections": sections,
        "charts": charts,
        "refresh_seconds": 30,
    }
