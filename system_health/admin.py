"""Django admin registrations for the System Health Center.

Only configuration and operational records are exposed; no credential
material exists on these models.
"""
from django.contrib import admin

from .models import (
    DiagnosticExecution,
    HealthCheckConfiguration,
    HealthCheckResult,
    ScheduledJobExecution,
    SystemAlert,
    SystemHealthSnapshot,
)


@admin.register(HealthCheckConfiguration)
class HealthCheckConfigurationAdmin(admin.ModelAdmin):
    list_display = (
        "service_name",
        "enabled",
        "check_interval",
        "notification_enabled",
        "updated_at",
    )
    list_editable = ("enabled", "check_interval", "notification_enabled")
    search_fields = ("service_name",)


@admin.register(SystemAlert)
class SystemAlertAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "service_name",
        "severity",
        "status",
        "occurrence_count",
        "first_detected_at",
        "last_detected_at",
    )
    list_filter = ("severity", "status", "service_name")
    search_fields = ("title", "fingerprint", "description")
    readonly_fields = (
        "fingerprint",
        "service_name",
        "title",
        "description",
        "severity",
        "status",
        "occurrence_count",
        "first_detected_at",
        "last_detected_at",
        "acknowledged_by",
        "acknowledged_at",
        "resolved_at",
        "resolution_details",
        "last_notified_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False


@admin.register(HealthCheckResult)
class HealthCheckResultAdmin(admin.ModelAdmin):
    list_display = ("service_name", "status", "checked_at", "duration_ms")
    list_filter = ("service_name", "status")
    ordering = ("-checked_at",)

    def has_add_permission(self, request):
        return False


@admin.register(SystemHealthSnapshot)
class SystemHealthSnapshotAdmin(admin.ModelAdmin):
    list_display = (
        "overall_status",
        "healthy_services",
        "warning_services",
        "critical_services",
        "created_at",
    )
    ordering = ("-created_at",)

    def has_add_permission(self, request):
        return False


@admin.register(ScheduledJobExecution)
class ScheduledJobExecutionAdmin(admin.ModelAdmin):
    list_display = ("job_name", "execution_status", "execution_reference", "observed_at")
    list_filter = ("job_name", "execution_status")
    ordering = ("-observed_at",)

    def has_add_permission(self, request):
        return False


@admin.register(DiagnosticExecution)
class DiagnosticExecutionAdmin(admin.ModelAdmin):
    list_display = ("diagnostic_name", "status", "initiated_by", "started_at")
    list_filter = ("diagnostic_name", "status")
    ordering = ("-started_at",)

    def has_add_permission(self, request):
        return False
