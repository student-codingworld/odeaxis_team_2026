"""Read-only audit log viewer (super administrator + reporting role)."""
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.db.models import Q
from django.views.decorators.http import require_GET

from accounts.models import User
from accounts.permissions import role_required
from audit.models import AuditLog
from audit.services import log_audit
from reports.models import ExportHistory
from reports.services import generate_csv

AUDIT_ROLES = (User.Role.SUPER_ADMINISTRATOR, User.Role.REPORTING_AUDIT_VIEWER)

EXPORT_HEADERS = (
    "Timestamp",
    "User",
    "Role",
    "Action",
    "Entity type",
    "Entity ID",
    "Result",
    "IP address",
    "Description",
)


def _parse_iso_date(value):
    if not value:
        return None
    try:
        from datetime import date

        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _filtered_logs(request) -> tuple:
    """Apply the shared list/export filters; returns (queryset, clean params)."""
    qs = AuditLog.objects.select_related("user")
    params: dict[str, str] = {}

    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(
            Q(user__username__icontains=q)
            | Q(action__icontains=q)
            | Q(entity_type__icontains=q)
            | Q(description__icontains=q)
        )
        params["q"] = q

    for key, lookup in (("action", "action"), ("role", "user_role"),
                        ("entity", "entity_type"), ("result", "result_status")):
        value = request.GET.get(key, "").strip()
        if value:
            qs = qs.filter(**{lookup: value})
            params[key] = value

    date_from = _parse_iso_date(request.GET.get("date_from"))
    if date_from:
        qs = qs.filter(timestamp__date__gte=date_from)
        params["date_from"] = date_from.isoformat()
    date_to = _parse_iso_date(request.GET.get("date_to"))
    if date_to:
        qs = qs.filter(timestamp__date__lte=date_to)
        params["date_to"] = date_to.isoformat()

    return qs, params


def _filter_choices() -> dict:
    return {
        "actions": sorted(
            AuditLog.objects.values_list("action", flat=True).distinct()
        ),
        "roles": sorted(
            role
            for role in AuditLog.objects.values_list("user_role", flat=True).distinct()
            if role
        ),
        "entities": sorted(
            entity
            for entity in AuditLog.objects.values_list(
                "entity_type", flat=True
            ).distinct()
            if entity
        ),
        "results": AuditLog.ResultStatus.choices,
    }


@role_required(*AUDIT_ROLES)
@require_GET
def log_list(request):
    qs, _params = _filtered_logs(request)
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    context = {
        "page_obj": page,
        "items": page.object_list,
        "querystring": query.urlencode(),
        "raw": request.GET,
        **_filter_choices(),
    }
    return render(request, "audit/log_list.html", context)


@role_required(*AUDIT_ROLES)
@require_GET
def log_detail(request, pk: int):
    entry = get_object_or_404(AuditLog.objects.select_related("user"), pk=pk)
    return render(request, "audit/log_detail.html", {"entry": entry})


@role_required(*AUDIT_ROLES)
@require_GET
def log_export(request):
    qs, params = _filtered_logs(request)
    rows = [
        [
            timezone.localtime(entry.timestamp).strftime("%d %b %Y, %H:%M:%S"),
            entry.user.username if entry.user else "system",
            entry.user_role or "—",
            entry.action,
            entry.entity_type or "—",
            entry.entity_id or "—",
            entry.get_result_status_display(),
            entry.ip_address or "—",
            entry.description,
        ]
        for entry in qs
    ]
    csv_text = generate_csv(EXPORT_HEADERS, rows)
    export = ExportHistory.objects.create(
        user=request.user,
        report_key="audit-log",
        report_title="Audit log",
        format=ExportHistory.FORMAT_CSV,
        row_count=len(rows),
        params=params,
    )
    log_audit(
        action="REPORT_EXPORTED",
        request=request,
        entity=export,
        description=f"Audit log exported as CSV ({len(rows)} rows)",
        new_value={"report": "audit-log", "rows": len(rows)},
    )
    response = HttpResponse(csv_text, content_type="text/csv")
    filename = f"audit-log-{timezone.localdate():%Y%m%d}.csv"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
