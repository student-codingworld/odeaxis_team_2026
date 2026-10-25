"""Admin registrations for reporting portal models (read-only history)."""
from django.contrib import admin

from reports.models import ExportHistory, SavedFilter


@admin.register(SavedFilter)
class SavedFilterAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "report_key", "created_at")
    list_filter = ("report_key",)
    search_fields = ("name", "user__username", "report_key")
    readonly_fields = ("created_at", "updated_at")


@admin.register(ExportHistory)
class ExportHistoryAdmin(admin.ModelAdmin):
    list_display = (
        "report_title",
        "user",
        "format",
        "row_count",
        "generated_at",
    )
    list_filter = ("report_key", "format")
    search_fields = ("report_title", "user__username", "report_key")
    readonly_fields = (
        "user",
        "report_key",
        "report_title",
        "format",
        "row_count",
        "params",
        "generated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
