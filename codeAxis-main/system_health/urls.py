"""System Health Center URLs (super administrator only)."""
from django.urls import path

from . import views

app_name = "system_health"

urlpatterns = [
    path("", views.overview, name="overview"),
    path("database/", views.database_page, name="database"),
    path("email/", views.email_page, name="email"),
    path("storage/", views.storage_page, name="storage"),
    path("backups/", views.backups_page, name="backups"),
    path("scheduled-jobs/", views.scheduled_jobs_page, name="scheduled_jobs"),
    path("performance/", views.performance_page, name="performance"),
    path("background-tasks/", views.background_tasks_page, name="background_tasks"),
    path("security/", views.security_page, name="security"),
    path("alerts/", views.alerts_page, name="alerts"),
    path("diagnostics/", views.diagnostics_page, name="diagnostics"),
    # Actions
    path("run-checks/", views.run_checks, name="run_checks"),
    path(
        "run-check/<str:service_name>/",
        views.run_single_check,
        name="run_single_check",
    ),
    path(
        "alerts/<int:alert_id>/acknowledge/",
        views.acknowledge_alert,
        name="acknowledge_alert",
    ),
    path(
        "alerts/<int:alert_id>/resolve/",
        views.resolve_alert,
        name="resolve_alert",
    ),
    path(
        "diagnostics/run/<str:name>/",
        views.run_diagnostic_view,
        name="run_diagnostic",
    ),
    path("export/csv/", views.export_csv, name="export_csv"),
    path("export/pdf/", views.export_pdf, name="export_pdf"),
]
