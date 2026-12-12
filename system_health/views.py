"""Super Administrator views for the System Health Center.

Every view enforces server-side authorization via
``super_administrator_required``; hidden navigation is never relied upon.
Dashboard pages only read stored snapshots/results - health checks run
exclusively through explicit POST actions or the ``run_health_checks``
management command, never during template rendering.
"""
from __future__ import annotations

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from accounts.permissions import super_administrator_required
from audit.services import log_audit

from .models import (
    DiagnosticExecution,
    HealthCheckConfiguration,
    HealthCheckResult,
    ScheduledJobExecution,
    SystemAlert,
    SystemHealthSnapshot,
)
from .services import reporting
from .services.constants import (
    DEFAULT_AUTO_REFRESH_SECONDS,
    SERVICE_ICONS,
    SERVICE_LABELS,
    SERVICE_NAMES,
    service_label,
)
from .services.diagnostics import (
    DIAGNOSTICS,
    DIAGNOSTIC_LABELS,
    DiagnosticError,
    run_diagnostic,
)
from .services.health_aggregator import health_counts, latest_results, run_all_checks, run_check


# --- shared helpers ---------------------------------------------------------


def _service_nav(active: str) -> list[dict]:
    pages = [
        ("overview", "Overview", "bi-heart-pulse", reverse("system_health:overview")),
        ("database", "Database", SERVICE_ICONS["database"], reverse("system_health:database")),
        ("email", "Email", SERVICE_ICONS["email"], reverse("system_health:email")),
        ("storage", "Storage", SERVICE_ICONS["storage"], reverse("system_health:storage")),
        ("backups", "Backups", SERVICE_ICONS["backups"], reverse("system_health:backups")),
        (
            "scheduled_jobs",
            "Scheduled jobs",
            SERVICE_ICONS["scheduled_jobs"],
            reverse("system_health:scheduled_jobs"),
        ),
        (
            "performance",
            "Performance",
            SERVICE_ICONS["performance"],
            reverse("system_health:performance"),
        ),
        (
            "background_tasks",
            "Background tasks",
            SERVICE_ICONS["background_tasks"],
            reverse("system_health:background_tasks"),
        ),
        ("security", "Security", SERVICE_ICONS["security"], reverse("system_health:security")),
        ("alerts", "Alerts", "bi-bell", reverse("system_health:alerts")),
        ("diagnostics", "Diagnostics", "bi-clipboard2-pulse", reverse("system_health:diagnostics")),
    ]
    return [
        {"key": key, "label": label, "icon": icon, "url": url, "active": key == active}
        for key, label, icon, url in pages
    ]


def _base_context(active: str) -> dict:
    latest = latest_results()
    return {
        "active_page": active,
        "service_nav": _service_nav(active),
        "latest_results": latest,
        "service_labels": SERVICE_LABELS,
        "service_icons": SERVICE_ICONS,
        "auto_refresh_seconds": DEFAULT_AUTO_REFRESH_SECONDS,
    }


# URL name used to open the detail page for each monitored service.
SERVICE_URL_NAMES = {
    "database": "database",
    "email": "email",
    "storage": "storage",
    "backups": "backups",
    "google_drive": "backups",
    "scheduled_jobs": "scheduled_jobs",
    "background_tasks": "background_tasks",
    "performance": "performance",
    "security": "security",
}

# Short card-level metric lines per service (first available wins).
_CARD_METRIC_KEYS = {
    "database": [
        ("response_time_ms", "Response: {v} ms"),
        ("active_connections", "Connections: {v}"),
        ("db_size_bytes", "DB size: {v}"),
    ],
    "email": [
        ("sent", "Delivered: {v}"),
        ("failed", "Failed: {v}"),
        ("recent_failed_24h", "Failed (24h): {v}"),
    ],
    "storage": [
        ("primary_used_pct", "Volume used: {v}%"),
    ],
    "backups": [
        ("last_completed_at", "Last backup: {v}"),
        ("recent_failures_24h", "Failures (24h): {v}"),
    ],
    "google_drive": [
        ("connected", "Connected: {v}"),
        ("account_email", "Account: {v}"),
    ],
    "scheduled_jobs": [
        ("scheduler", "Scheduler: {v}"),
    ],
    "background_tasks": [
        ("framework", "Queue framework: {v}"),
    ],
    "performance": [
        ("process_uptime_seconds", "Uptime: {v}s"),
        ("memory_available_pct", "Memory free: {v}%"),
    ],
    "security": [
        ("failed_logins", "Failed logins (24h): {v}"),
        ("open_critical_system_alerts", "Open critical alerts: {v}"),
    ],
}


def _humanize(value) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


def _bytes_human(value) -> str:
    try:
        size = float(value)
    except (TypeError, ValueError):
        return _humanize(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} TB"


def build_service_cards(latest: dict) -> list[dict]:
    cards = []
    for name in SERVICE_NAMES:
        result = latest.get(name)
        metrics = (result.metrics or {}) if result else {}
        status = result.status if result else "NOT_CHECKED"
        summary = []
        for key, template in _CARD_METRIC_KEYS.get(name, []):
            value = metrics.get(key)
            if value is None and key == "db_size_bytes":
                continue
            if key in ("db_size_bytes",) and value is not None:
                value = _bytes_human(value)
            if value is None:
                continue
            summary.append(template.format(v=_humanize(value)))
        cards.append(
            {
                "name": name,
                "label": SERVICE_LABELS[name],
                "icon": SERVICE_ICONS[name],
                "status": status,
                "message": (
                    result.message[:200] if result else "No check result stored yet."
                ),
                "checked_at": result.checked_at if result else None,
                "duration_ms": result.duration_ms if result else None,
                "summary": summary[:3],
                "url": reverse(f"system_health:{SERVICE_URL_NAMES[name]}"),
            }
        )
    return cards


def _status_badge_class(status: str) -> str:
    return {
        "HEALTHY": "text-bg-success",
        "WARNING": "text-bg-warning",
        "CRITICAL": "text-bg-danger",
        "UNAVAILABLE": "text-bg-danger",
        "UNKNOWN": "text-bg-secondary",
        "NOT_CONFIGURED": "text-bg-info",
        "NOT_CHECKED": "text-bg-secondary",
    }.get(status, "text-bg-secondary")


def _human_duration(seconds) -> str:
    try:
        seconds = int(seconds)
    except (TypeError, ValueError):
        return "Not available"
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, _ = divmod(rem, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def _when(value) -> str:
    if not value:
        return "Not available"
    try:
        from datetime import datetime

        parsed = datetime.fromisoformat(str(value))
        return timezone.localtime(parsed).strftime("%d %b %Y, %H:%M:%S")
    except (TypeError, ValueError):
        return str(value)


def metric_rows(service_name: str, metrics: dict | None) -> list[tuple[str, str]]:
    """Flatten stored metrics into (label, display value) rows for templates."""
    metrics = metrics or {}
    rows: list[tuple[str, str]] = []

    def add(label: str, key: str, formatter=None):
        value = metrics.get(key)
        if value is None:
            rows.append((label, "Not available"))
            return
        rows.append((label, formatter(value) if formatter else str(value)))

    if service_name == "database":
        add("Database name", "database_name")
        add("PostgreSQL version", "server_version")
        add("Database size", "db_size_bytes", _bytes_human)
        add("Active connections", "active_connections")
        add("Maximum connections", "max_connections")
        add("Connection utilisation", "connection_utilisation_pct",
            lambda v: f"{v}%")
        add("Response time", "response_time_ms", lambda v: f"{v} ms")
        add("Database uptime", "uptime_seconds", _human_duration)
        add("Long-running queries (>60s)", "long_running_queries")
        add("Sessions waiting on locks", "waiting_on_locks")
        add("Connection errors", "connection_errors")
    elif service_name == "email":
        add("Email backend", "backend")
        add("SMTP host", "host")
        add("SMTP port", "port")
        add("TLS enabled", "use_tls")
        add("Username configured", "username_configured")
        add("SMTP reachable", "smtp_reachable")
        add("Probe detail", "smtp_probe_detail")
        add("Total attempts", "total_attempts")
        add("Delivered", "sent")
        add("Failed", "failed")
        add("Pending", "pending")
        add("Failed in last 24h", "recent_failed_24h")
        add("Last successful email", "last_sent_at", _when)
        add("Last failed email", "last_failed_at", _when)
        add("Success rate", "success_pct",
            lambda v: f"{v}%" if v is not None else None)
    elif service_name == "storage":
        add("Application volume used", "primary_used_pct", lambda v: f"{v}%")
        thresholds = metrics.get("thresholds") or {}
        if thresholds:
            rows.append((
                "Thresholds",
                f"warning {thresholds.get('warning')}% / "
                f"critical {thresholds.get('critical')}% / "
                f"emergency {thresholds.get('emergency')}%",
            ))
        logical = metrics.get("logical") or {}
        if logical:
            rows.append((
                "Media files (logical)",
                f"{_bytes_human(logical.get('media_bytes'))} "
                f"in {logical.get('media_files') or '?'} files"
                + (" (cached)" if logical.get("cached") else ""),
            ))
            rows.append((
                "Backup storage (logical)",
                f"{_bytes_human(logical.get('backup_bytes'))} "
                f"in {logical.get('backup_files') or '?'} files",
            ))
    elif service_name == "backups":
        counts = metrics.get("counts") or {}
        rows.append((
            "Backup jobs",
            f"{counts.get('completed', 0)} completed / "
            f"{counts.get('failed', 0)} failed / "
            f"{counts.get('queued', 0)} queued / "
            f"{counts.get('running', 0)} running",
        ))
        add("Total stored bytes", "total_bytes", _bytes_human)
        add("Last successful backup", "last_completed_at", _when)
        add("Last backup ID", "last_completed_id")
        add("Failed in last 24h", "recent_failures_24h")
        add("Last failure", "last_failed_at", _when)
        add("Backup age", "backup_age_seconds",
            lambda v: _human_duration(v) if v is not None else None)
        transfers = metrics.get("transfers") or {}
        if transfers:
            rows.append((
                "Transfers",
                f"{transfers.get('verified', 0)} verified / "
                f"{transfers.get('pending', 0)} pending / "
                f"{transfers.get('failed', 0)} failed",
            ))
        add("Open backup alerts", "open_alerts")
        add("Critical backup alerts", "critical_alerts")
        add("Last verified", "last_verified_at", _when)
        retention = metrics.get("retention") or {}
        if retention:
            rows.append((
                "Retention policy",
                f"daily {retention.get('daily_retention_days')}d / "
                f"weekly {retention.get('weekly_retention_weeks')}w / "
                f"monthly {retention.get('monthly_retention_months')}m",
            ))
        if retention.get("last_run_at"):
            rows.append(("Retention last run", _when(retention.get("last_run_at"))))
    elif service_name == "google_drive":
        add("Environment configured", "env_configured")
        add("Destination registered", "destination_registered")
        add("Enabled", "enabled")
        add("Connected", "connected")
        add("Account", "account_email")
        add("Folder", "folder_name")
        add("Token expires", "token_expires_at", _when)
        add("Last error", "last_error")
        add("Last connection test", "last_test_at", _when)
        stats = metrics.get("stats") or {}
        if stats:
            rows.append((
                "Drive transfers",
                f"{stats.get('verified', 0)} verified / "
                f"{stats.get('pending', 0)} pending / "
                f"{stats.get('failed', 0)} failed",
            ))
    elif service_name == "performance":
        load = metrics.get("load_average") or {}
        if load:
            rows.append((
                "Load average",
                f"{load.get('load1')} / {load.get('load5')} / {load.get('load15')}",
            ))
        add("CPU count", "cpu_count")
        memory = metrics.get("memory") or {}
        if memory:
            rows.append((
                "System memory available",
                f"{_bytes_human((memory.get('memavailable_kb') or 0) * 1024)} "
                f"of {_bytes_human((memory.get('memtotal_kb') or 0) * 1024)}",
            ))
        if memory.get("process_rss_kb"):
            rows.append(("Process RSS", _bytes_human(memory["process_rss_kb"] * 1024)))
        add("Memory available", "memory_available_pct", lambda v: f"{v}%")
        add("Process uptime", "process_uptime_seconds", _human_duration)
        rows.append(("Request volume", "Not instrumented"))
        rows.append(("HTTP 4xx / 5xx", "Not instrumented"))
        rows.append(("Exception count", "Not instrumented"))
    elif service_name == "security":
        add("Failed logins (24h)", "failed_logins")
        add("Locked accounts (24h)", "locked_logins")
        add("Permission denials (24h)", "denied_requests")
        add("Failed actions (24h)", "failed_actions")
        add("Config changes (24h)", "config_changes")
        add("Open critical system alerts", "open_critical_system_alerts")
        add("Open critical backup alerts", "open_critical_backup_alerts")
    elif service_name == "background_tasks":
        add("Queue framework", "framework")
        if metrics.get("framework") is None:
            rows.append(("Queue backlog", "Not applicable"))
    elif service_name == "scheduled_jobs":
        counts = metrics.get("counts") or {}
        rows.append((
            "Observed jobs",
            f"{counts.get('success', 0)} success / {counts.get('running', 0)} running / "
            f"{counts.get('failed', 0)} failed / {counts.get('pending', 0)} pending / "
            f"{counts.get('missed', 0)} missed / {counts.get('unknown', 0)} unknown",
        ))
        add("Scheduler mechanism", "scheduler")
    else:
        for key, value in sorted(metrics.items()):
            if isinstance(value, (dict, list)):
                continue
            rows.append((key.replace("_", " ").title(), str(value)))
    return rows


def _history_page(request, service_name: str, per_page: int = 20):
    qs = HealthCheckResult.objects.filter(service_name=service_name).order_by("-checked_at")
    return Paginator(qs, per_page).get_page(request.GET.get("page"))


# --- pages ------------------------------------------------------------------


@super_administrator_required
@require_GET
def overview(request):
    snapshot = SystemHealthSnapshot.objects.first()
    counts = health_counts()
    latest = latest_results()

    recent_results = [
        {
            "checked_at": row.checked_at,
            "status": row.status,
            "label": SERVICE_LABELS.get(row.service_name, row.service_name),
            "message": row.message,
        }
        for row in HealthCheckResult.objects.exclude(
            status=HealthCheckResult.Status.HEALTHY
        ).order_by("-checked_at")[:12]
    ]

    open_alerts = SystemAlert.objects.filter(
        status__in=[
            SystemAlert.Status.DETECTED,
            SystemAlert.Status.ACTIVE,
            SystemAlert.Status.ACKNOWLEDGED,
        ]
    )
    recent_alerts = list(SystemAlert.objects.order_by("-last_detected_at")[:8])
    timeline = list(
        SystemHealthSnapshot.objects.order_by("-created_at").values(
            "overall_status", "created_at"
        )[:48]
    )
    timeline.reverse()

    context = _base_context("overview")
    context.update(
        {
            "snapshot": snapshot,
            "counts": counts,
            "open_alert_count": open_alerts.count(),
            "critical_open_count": open_alerts.filter(
                severity__in=[SystemAlert.Severity.CRITICAL, SystemAlert.Severity.EMERGENCY]
            ).count(),
            "recent_results": recent_results,
            "recent_alerts": recent_alerts,
            "timeline": timeline,
            "service_cards": build_service_cards(latest),
            "last_updated": (
                snapshot.created_at
                if snapshot
                else max((r.checked_at for r in latest.values()), default=None)
            ),
            "badge_class": _status_badge_class,
        }
    )
    return render(request, "system_health/overview.html", context)


def _detail_context(request, active: str, service_name: str, extra: dict | None = None) -> dict:
    latest = latest_results().get(service_name)
    context = _base_context(active)
    context.update(
        {
            "result": latest,
            "history_page": _history_page(request, service_name),
            "badge_class": _status_badge_class,
            "service_label": service_label(service_name),
            "metric_rows": metric_rows(service_name, (latest.metrics if latest else None)),
            "config": HealthCheckConfiguration.objects.filter(
                service_name=service_name
            ).first(),
        }
    )
    if extra:
        context.update(extra)
    return context


@super_administrator_required
@require_GET
def database_page(request):
    return render(
        request,
        "system_health/database.html",
        _detail_context(request, "database", "database"),
    )


@super_administrator_required
@require_GET
def email_page(request):
    return render(
        request,
        "system_health/email.html",
        _detail_context(request, "email", "email"),
    )


@super_administrator_required
@require_GET
def storage_page(request):
    return render(
        request,
        "system_health/storage.html",
        _detail_context(request, "storage", "storage"),
    )


@super_administrator_required
@require_GET
def backups_page(request):
    from backup_management.models import BackupRecord

    recent_backups = BackupRecord.objects.select_related("created_by")[:10]
    return render(
        request,
        "system_health/backups.html",
        _detail_context(
            request,
            "backups",
            "backups",
            {"recent_backups": recent_backups, "drive_result": latest_results().get("google_drive")},
        ),
    )


@super_administrator_required
@require_GET
def scheduled_jobs_page(request):
    jobs = []
    latest = latest_results().get("scheduled_jobs")
    if latest and isinstance(latest.metrics, dict):
        jobs = latest.metrics.get("jobs", [])
    history = Paginator(
        ScheduledJobExecution.objects.all(), 20
    ).get_page(request.GET.get("page"))
    return render(
        request,
        "system_health/scheduled_jobs.html",
        _detail_context(
            request, "scheduled_jobs", "scheduled_jobs",
            {"jobs": jobs, "history_page": history},
        ),
    )


@super_administrator_required
@require_GET
def performance_page(request):
    return render(
        request,
        "system_health/performance.html",
        _detail_context(request, "performance", "performance"),
    )


@super_administrator_required
@require_GET
def background_tasks_page(request):
    return render(
        request,
        "system_health/background_tasks.html",
        _detail_context(request, "background_tasks", "background_tasks"),
    )


@super_administrator_required
@require_GET
def security_page(request):
    from audit.models import AuditLog

    recent_events = AuditLog.objects.filter(
        result_status__in=[
            AuditLog.ResultStatus.FAILURE,
            AuditLog.ResultStatus.DENIED,
        ]
    ).order_by("-timestamp")[:25]
    return render(
        request,
        "system_health/security.html",
        _detail_context(
            request, "security", "security", {"recent_events": recent_events}
        ),
    )


@super_administrator_required
@require_GET
def alerts_page(request):
    status_filter = request.GET.get("status", "")
    severity_filter = request.GET.get("severity", "")
    qs = SystemAlert.objects.all()
    if status_filter in SystemAlert.Status.values:
        qs = qs.filter(status=status_filter)
    if severity_filter in SystemAlert.Severity.values:
        qs = qs.filter(severity=severity_filter)
    page = Paginator(qs, 25).get_page(request.GET.get("page"))

    context = _base_context("alerts")
    context.update(
        {
            "alerts_page": page,
            "status_filter": status_filter,
            "severity_filter": severity_filter,
            "status_choices": SystemAlert.Status.choices,
            "severity_choices": SystemAlert.Severity.choices,
            "open_count": SystemAlert.objects.filter(
                status__in=[
                    SystemAlert.Status.DETECTED,
                    SystemAlert.Status.ACTIVE,
                    SystemAlert.Status.ACKNOWLEDGED,
                ]
            ).count(),
            "badge_class": _status_badge_class,
        }
    )
    return render(request, "system_health/alerts.html", context)


def _render_diagnostics(request, executed=None):
    history = Paginator(
        DiagnosticExecution.objects.all(), 15
    ).get_page(request.GET.get("page"))
    context = _base_context("diagnostics")
    context.update(
        {
            "diagnostic_actions": [
                {"name": name, "label": DIAGNOSTIC_LABELS.get(name, name)}
                for name in DIAGNOSTICS
            ],
            "history_page": history,
            "executed": executed,
            "last_test_email": DiagnosticExecution.objects.filter(
                diagnostic_name="send_test_email"
            ).order_by("-started_at").first(),
        }
    )
    return render(request, "system_health/diagnostics.html", context)


@super_administrator_required
@require_GET
def diagnostics_page(request):
    return _render_diagnostics(request)


# --- actions ----------------------------------------------------------------


def _redirect_back(request, default: str = "system_health:overview"):
    target = request.POST.get("next") or request.GET.get("next") or ""
    if target.startswith("/system/health/") and not target.startswith("//"):
        return redirect(target)
    return redirect(default)


@super_administrator_required
@require_POST
def run_checks(request):
    """Run every enabled check now (manual refresh) and store a snapshot."""
    snapshot, ran = run_all_checks(force=True)
    if not ran:
        messages.info(
            request,
            "A health check run is already in progress; showing the last stored snapshot.",
        )
    elif snapshot is not None:
        messages.success(
            request,
            f"Health checks completed: {snapshot.overall_status.lower()} "
            f"({snapshot.healthy_services} healthy, "
            f"{snapshot.warning_services} warning, "
            f"{snapshot.critical_services + snapshot.unavailable_services} critical).",
        )
    else:
        messages.success(request, "Health checks completed.")
    log_audit(
        action="HEALTH_CHECKS_RUN",
        request=request,
        description="System health checks executed from the dashboard.",
        new_value={"overall": snapshot.overall_status if snapshot else None},
    )
    return _redirect_back(request)


@super_administrator_required
@require_POST
def run_single_check(request, service_name: str):
    if service_name not in SERVICE_NAMES:
        raise Http404("Unknown service")
    outcome = run_check(service_name, force=True)
    if outcome is None:
        raise Http404("Unknown service")
    level = messages.SUCCESS if outcome.status == "HEALTHY" else messages.WARNING
    messages.add_message(
        request, level, f"{service_label(service_name)}: {outcome.message}"
    )
    default_url = (
        "system_health:backups" if service_name == "google_drive" else f"system_health:{service_name}"
    )
    return _redirect_back(request, default=default_url)


@super_administrator_required
@require_POST
def acknowledge_alert(request, alert_id: int):
    from .services import alerting

    alert = get_object_or_404(SystemAlert, pk=alert_id)
    alerting.acknowledge(alert, user=request.user)
    log_audit(
        action="HEALTH_ALERT_ACKNOWLEDGED",
        request=request,
        entity=alert,
        description=f"System health alert acknowledged: {alert.title}",
    )
    messages.success(request, "Alert acknowledged.")
    return _redirect_back(request, default="system_health:alerts")


@super_administrator_required
@require_POST
def resolve_alert(request, alert_id: int):
    from .services import alerting

    alert = get_object_or_404(SystemAlert, pk=alert_id)
    details = (request.POST.get("resolution_details") or "").strip()
    alerting.resolve_manually(alert, user=request.user, details=details)
    log_audit(
        action="HEALTH_ALERT_RESOLVED",
        request=request,
        entity=alert,
        description=f"System health alert resolved: {alert.title}",
        new_value={"details": details[:300]},
    )
    messages.success(request, "Alert resolved.")
    return _redirect_back(request, default="system_health:alerts")


@super_administrator_required
@require_POST
def run_diagnostic_view(request, name: str):
    if name not in DIAGNOSTICS:
        raise Http404("Unknown diagnostic")
    try:
        execution = run_diagnostic(name, user=request.user, request=request)
    except DiagnosticError as exc:
        messages.error(request, str(exc))
        return redirect(reverse("system_health:diagnostics"))

    summary = execution.result_summary or {}
    detail = summary.get("detail") or summary.get("message") or summary.get("error") or ""
    if execution.status == DiagnosticExecution.Status.SUCCESS:
        messages.success(
            request, f"{DIAGNOSTIC_LABELS.get(name, name)}: {str(detail)[:400] or 'OK'}"
        )
    else:
        messages.error(
            request, f"{DIAGNOSTIC_LABELS.get(name, name)}: {str(detail)[:400] or 'Failed'}"
        )
    return _render_diagnostics(request, executed=execution)


@super_administrator_required
@require_GET
def export_csv(request):
    data = reporting.collect_report_data()
    csv_text = reporting.build_csv(data)

    from reports.models import ExportHistory

    export = ExportHistory.objects.create(
        user=request.user,
        report_key="system-health",
        report_title="System Health Report",
        format=ExportHistory.FORMAT_CSV,
        row_count=max(0, csv_text.count("\n") - 1),
        params={},
    )
    log_audit(
        action="HEALTH_REPORT_EXPORTED",
        request=request,
        entity=export,
        description="System health report exported as CSV.",
        new_value={"format": "CSV"},
    )
    response = HttpResponse(csv_text, content_type="text/csv")
    response["Content-Disposition"] = (
        f'attachment; filename="system-health-{timezone.localdate():%Y%m%d}.csv"'
    )
    return response


@super_administrator_required
@require_GET
def export_pdf(request):
    data = reporting.collect_report_data()
    pdf_bytes = reporting.build_pdf(data)
    log_audit(
        action="HEALTH_REPORT_EXPORTED",
        request=request,
        description="System health report exported as PDF.",
        new_value={"format": "PDF"},
    )
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = (
        f'attachment; filename="system-health-{timezone.localdate():%Y%m%d}.pdf"'
    )
    return response
