"""Audit log admin - strictly read-only."""
from django.contrib import admin

from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = (
        "timestamp",
        "action",
        "user",
        "user_role",
        "entity_type",
        "entity_id",
        "result_status",
        "ip_address",
    )
    list_filter = ("action", "result_status", "user_role", "entity_type")
    search_fields = ("description", "entity_id", "user__username", "user__email")
    date_hierarchy = "timestamp"
    ordering = ("-timestamp",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
