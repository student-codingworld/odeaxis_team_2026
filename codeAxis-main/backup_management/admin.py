"""Read-only Django admin for backup management records.

Secrets (device tokens, HMAC secrets, SSH keys, encryption keys) are never
displayed: sensitive fields are excluded from list and change forms.
"""
from django.contrib import admin

from .models import (
    BackupAlert,
    BackupDestination,
    BackupDeviceCredential,
    BackupRecord,
    BackupRestoreJob,
    BackupRetentionPolicy,
    BackupTransfer,
)


@admin.register(BackupRecord)
class BackupRecordAdmin(admin.ModelAdmin):
    list_display = (
        "backup_id", "backup_type", "content_kind",
        "creation_status", "final_size", "is_protected", "created_at",
    )
    list_filter = ("backup_type", "content_kind", "creation_status", "is_protected")
    search_fields = ("backup_id", "filename")
    readonly_fields = [f.name for f in BackupRecord._meta.fields]
    actions = None

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(BackupDestination)
class BackupDestinationAdmin(admin.ModelAdmin):
    list_display = (
        "name", "destination_type", "is_enabled",
        "connection_status", "last_heartbeat", "last_successful_transfer_at",
    )
    list_filter = ("destination_type", "is_enabled", "connection_status")
    search_fields = ("name", "device_identity")
    readonly_fields = (
        "registered_at", "last_sync_at", "last_successful_transfer_at",
        "last_connection_error", "last_heartbeat", "agent_version",
        "created_by", "updated_at",
    )

    def get_readonly_fields(self, request, obj=None):
        # config may contain hostnames but never secrets; token material
        # lives exclusively on BackupDeviceCredential, which is not
        # registered with the admin at all.
        return self.readonly_fields


@admin.register(BackupTransfer)
class BackupTransferAdmin(admin.ModelAdmin):
    list_display = (
        "backup", "destination", "status",
        "attempts", "verified_at", "updated_at",
    )
    list_filter = ("status", "destination")
    readonly_fields = [f.name for f in BackupTransfer._meta.fields]
    actions = None

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(BackupRetentionPolicy)
class BackupRetentionPolicyAdmin(admin.ModelAdmin):
    list_display = (
        "daily_retention_days", "weekly_retention_weeks",
        "monthly_retention_months", "is_enabled", "last_run_at",
    )
    readonly_fields = ("last_run_at", "updated_by", "updated_at")


@admin.register(BackupAlert)
class BackupAlertAdmin(admin.ModelAdmin):
    list_display = (
        "alert_type", "severity", "is_resolved",
        "created_at", "resolved_at",
    )
    list_filter = ("alert_type", "severity", "is_resolved")
    readonly_fields = (
        "alert_type", "severity", "message", "backup", "destination",
        "dedup_key", "created_at", "last_notified_at",
    )
    actions = None

    def has_add_permission(self, request):
        return False


@admin.register(BackupRestoreJob)
class BackupRestoreJobAdmin(admin.ModelAdmin):
    list_display = (
        "backup", "status", "target_mode",
        "initiated_by", "created_at", "completed_at",
    )
    list_filter = ("status", "target_mode")
    readonly_fields = [f.name for f in BackupRestoreJob._meta.fields]
    actions = None

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# NOTE: BackupDeviceCredential is intentionally NOT registered with the
# Django admin so token hashes, encrypted secrets and SSH public keys can
# never be viewed or edited through the admin interface.
