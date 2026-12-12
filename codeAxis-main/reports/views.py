"""Read-only reporting portal views (super administrator + reporting role)."""
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from accounts.models import User
from accounts.permissions import role_required
from audit.services import log_audit
from campaigns.models import InternshipBatch, InternshipCampaign
from programs.models import Program
from reports.models import ExportHistory, SavedFilter
from reports.services import (
    FILTER_LABELS,
    clean_saved_params,
    filters_to_params,
    generate_csv,
    get_report,
    parse_filters,
    report_categories,
)

REPORT_ROLES = (User.Role.SUPER_ADMINISTRATOR, User.Role.REPORTING_AUDIT_VIEWER)


def _resolve(key: str):
    definition = get_report(key)
    if definition is None:
        raise Http404("Unknown report.")
    return definition


def _filter_options(definition) -> dict:
    """Queryset choices for the supported filter dropdowns."""
    options = {"filter_labels": {}}
    supports = definition.supports
    for name in ("date_from", "date_to"):
        if "date" in supports:
            options["filter_labels"][name] = FILTER_LABELS[name]
    for name in ("program", "campaign", "batch", "status"):
        if name in supports:
            options["filter_labels"][name] = FILTER_LABELS[name]
    if "program" in supports:
        options["program_choices"] = Program.objects.order_by("name")
    if "campaign" in supports:
        options["campaign_choices"] = InternshipCampaign.objects.order_by("name")
    if "batch" in supports:
        options["batch_choices"] = InternshipBatch.objects.select_related(
            "campaign"
        ).order_by("name")
    return options


def _report_context(request, definition, source: str) -> dict:
    filters = parse_filters(request.GET, definition)
    rows = definition.builder(filters)
    summary = definition.summary_fn(filters)
    log_audit(
        action="REPORT_GENERATED",
        request=request,
        description=(
            f"Report '{definition.title}' generated via {source} "
            f"({len(rows)} rows)"
        ),
        new_value={"report": definition.key, "rows": len(rows), "source": source},
    )
    context = {
        "definition": definition,
        "headers": definition.headers,
        "rows": rows,
        "row_count": len(rows),
        "summary": summary,
        "filters": filters,
        "report_generated_at": timezone.localtime(timezone.now()).strftime(
            "%d %b %Y, %H:%M"
        ),
        "saved_filters": SavedFilter.objects.filter(
            user=request.user, report_key=definition.key
        ),
    }
    context.update(_filter_options(definition))
    return context


@role_required(*REPORT_ROLES)
@require_GET
def report_menu(request):
    q = request.GET.get("q", "").strip()
    categories = report_categories()
    if q:
        needle = q.lower()
        categories = [
            (
                category,
                [
                    report
                    for report in reports
                    if needle in report.title.lower()
                    or needle in report.description.lower()
                    or needle in category.lower()
                ],
            )
            for category, reports in categories
        ]
        categories = [(c, rs) for c, rs in categories if rs]
    context = {
        "categories": categories,
        "q": q,
        "saved_filter_count": SavedFilter.objects.filter(user=request.user).count(),
        "export_count": ExportHistory.objects.filter(user=request.user).count(),
    }
    return render(request, "reports/menu.html", context)


@role_required(*REPORT_ROLES)
@require_GET
def report_detail(request, key: str):
    definition = _resolve(key)
    context = _report_context(request, definition, source="detail")
    return render(request, "reports/report_detail.html", context)


@role_required(*REPORT_ROLES)
@require_GET
def report_print(request, key: str):
    definition = _resolve(key)
    context = _report_context(request, definition, source="print")
    return render(request, "reports/report_print.html", context)


@role_required(*REPORT_ROLES)
@require_GET
def report_export(request, key: str):
    definition = _resolve(key)
    filters = parse_filters(request.GET, definition)
    rows = definition.builder(filters)
    csv_text = generate_csv(definition.headers, rows)
    export = ExportHistory.objects.create(
        user=request.user,
        report_key=definition.key,
        report_title=definition.title,
        format=ExportHistory.FORMAT_CSV,
        row_count=len(rows),
        params=filters_to_params(filters),
    )
    log_audit(
        action="REPORT_EXPORTED",
        request=request,
        entity=export,
        description=f"Report '{definition.title}' exported as CSV ({len(rows)} rows)",
        new_value={"report": definition.key, "rows": len(rows)},
    )
    response = HttpResponse(csv_text, content_type="text/csv")
    filename = f"{definition.key}-{timezone.localdate():%Y%m%d}.csv"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@role_required(*REPORT_ROLES)
@require_POST
def save_filter(request, key: str):
    definition = _resolve(key)
    name = (request.POST.get("name") or "").strip()[:100]
    if not name:
        messages.error(request, "Give the filter set a name.")
        return redirect("reports:report_detail", key=key)
    params = clean_saved_params(request.POST.get("params", ""))
    SavedFilter.objects.update_or_create(
        user=request.user,
        report_key=definition.key,
        name=name,
        defaults={"report_title": definition.title, "params": params},
    )
    messages.success(request, f"Saved filter '{name}'.")
    return redirect("reports:saved_filters")


@role_required(*REPORT_ROLES)
@require_GET
def saved_filters(request):
    items = SavedFilter.objects.filter(user=request.user)
    context = {
        "items": items,
        "categories": report_categories(),
    }
    return render(request, "reports/saved_filters.html", context)


@role_required(*REPORT_ROLES)
@require_POST
def delete_saved_filter(request, pk: int):
    item = get_object_or_404(SavedFilter, pk=pk, user=request.user)
    item.delete()
    messages.success(request, "Saved filter deleted.")
    return redirect("reports:saved_filters")


@role_required(*REPORT_ROLES)
@require_GET
def export_history(request):
    qs = ExportHistory.objects.all()
    if request.user.role != User.Role.SUPER_ADMINISTRATOR:
        qs = qs.filter(user=request.user)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    context = {"page_obj": page, "items": page.object_list}
    return render(request, "reports/export_history.html", context)
