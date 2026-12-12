"""Analytics & Live Dashboard views (super administrator + reporting role).

Read-only against business data: the JSON endpoint only aggregates, and
the CSV explorer writes nothing outside the requester's own session.
"""
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from accounts.models import User
from accounts.permissions import role_required
from audit.models import AuditLog
from audit.services import log_audit
from reports import analytics, analytics_csv
from reports.analytics_csv import CsvExplorationError

ANALYTICS_ROLES = (User.Role.SUPER_ADMINISTRATOR, User.Role.REPORTING_AUDIT_VIEWER)


def _error(message: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"ok": False, "error": message}, status=status)


def _action_choices() -> list[str]:
    return sorted(
        AuditLog.objects.values_list("action", flat=True).distinct()
    )


def _role_choices() -> list[tuple[str, str]]:
    known = dict(User.Role.choices)
    values = sorted(
        role
        for role in AuditLog.objects.values_list("user_role", flat=True).distinct()
        if role
    )
    return [(value, known.get(value, value)) for value in values]


@role_required(*ANALYTICS_ROLES)
@require_GET
def analytics_page(request):
    """Dashboard shell; live data arrives through the JSON refresh endpoint."""
    log_audit(
        action="ANALYTICS_VIEWED",
        request=request,
        description="Analytics & Live Dashboard opened.",
        new_value={"path": request.path},
    )
    today = timezone.localdate()
    default_from = analytics.default_date_from(today)
    raw = request.GET
    context = {
        "raw_date_from": str(raw.get("date_from") or default_from.isoformat()),
        "raw_date_to": str(raw.get("date_to") or today.isoformat()),
        "raw_action": str(raw.get("action") or ""),
        "raw_role": str(raw.get("role") or ""),
        "raw_result": str(raw.get("result") or ""),
        "raw_category": str(raw.get("category") or ""),
        "default_date_from": default_from.isoformat(),
        "default_date_to": today.isoformat(),
        "action_choices": _action_choices(),
        "role_choices": _role_choices(),
        "result_choices": AuditLog.ResultStatus.choices,
        "category_choices": analytics.report_category_choices(),
    }
    return render(request, "reports/analytics_dashboard.html", context)


@role_required(*ANALYTICS_ROLES)
@require_GET
def analytics_data(request):
    """Lightweight JSON payload for the initial load and 30 s refresh."""
    try:
        filters = analytics.parse_analytics_filters(request.GET)
    except analytics.FilterError as exc:
        return _error(str(exc))
    payload = analytics.build_analytics_payload(filters)
    payload["ok"] = True
    return JsonResponse(payload)


@role_required(*ANALYTICS_ROLES)
@require_GET
def analytics_csv_state(request):
    """Current session dataset (metadata + capped preview) or loaded=False."""
    state = analytics_csv.dataset_state(analytics_csv.get_dataset(request))
    state["ok"] = True
    return JsonResponse(state)


@role_required(*ANALYTICS_ROLES)
@require_POST
def analytics_csv_upload(request):
    """Validate, parse and keep an uploaded CSV in this session only."""
    uploaded = request.FILES.get("file")
    if uploaded is None:
        return _error("Choose a CSV file to upload.")
    try:
        dataset = analytics_csv.parse_uploaded_csv(uploaded)
    except CsvExplorationError as exc:
        return _error(str(exc))
    analytics_csv.store_dataset(request, dataset)
    state = analytics_csv.dataset_state(dataset)
    state["ok"] = True
    return JsonResponse(state)


@role_required(*ANALYTICS_ROLES)
@require_POST
def analytics_csv_chart(request):
    """Aggregate the session dataset into one chart payload."""
    try:
        result = analytics_csv.build_csv_chart(
            analytics_csv.get_dataset(request), request.POST
        )
    except CsvExplorationError as exc:
        return _error(str(exc))
    return JsonResponse(result)


@role_required(*ANALYTICS_ROLES)
@require_POST
def analytics_csv_clear(request):
    """Drop this session's uploaded dataset."""
    analytics_csv.clear_dataset(request)
    return JsonResponse({"ok": True, "loaded": False})
