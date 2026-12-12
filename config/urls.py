"""Root URL configuration for CodeAxis."""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("", include("students.urls")),
    path("", include("programs.urls")),
    path("", include("campaigns.urls")),
    path("", include("pricing.urls")),
    path("", include("enrollments.urls")),
    path("", include("projects.urls")),
    path("", include("examinations.urls")),
    path("", include("payments.urls")),
    path("", include("certificates.urls")),
    path("", include("notifications.urls")),
    path("reports/", include("reports.urls")),
    path("audit/", include("audit.urls")),
    path("", include("ambassadors.urls")),
    path("", include("core.urls")),
    path("ai-tools/", include("ai_tools.urls")),
    path("", include("team_announcements.urls")),
    path("system/backups/", include("backup_management.urls")),
    path("system/health/", include("system_health.urls")),
]
