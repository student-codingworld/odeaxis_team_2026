from django.contrib import admin

from accounts.models import User

from .models import AnnouncementRecipient, TeamAnnouncement


def _is_super_administrator(request):
    return (
        request.user.is_authenticated
        and getattr(request.user, "role", None)
        == User.Role.SUPER_ADMINISTRATOR
    )


@admin.register(TeamAnnouncement)
class TeamAnnouncementAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "occasion",
        "display_style",
        "targeting_mode",
        "status",
        "start_at",
        "expires_at",
        "priority",
        "updated_at",
    )
    list_filter = ("status", "display_style", "targeting_mode", "occasion")
    search_fields = ("title", "message", "occasion", "internal_notes")
    readonly_fields = tuple(
        field.name for field in TeamAnnouncement._meta.concrete_fields
    ) + ("target_users",)
    filter_horizontal = ("target_users",)
    date_hierarchy = "start_at"

    def has_module_permission(self, request):
        return _is_super_administrator(request)

    def has_view_permission(self, request, obj=None):
        return _is_super_administrator(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AnnouncementRecipient)
class AnnouncementRecipientAdmin(admin.ModelAdmin):
    list_display = (
        "announcement",
        "user",
        "dismissed_at",
        "first_seen_at",
        "created_at",
    )
    list_filter = ("dismissed_at",)
    search_fields = ("announcement__title", "user__username", "user__email")
    readonly_fields = tuple(
        field.name for field in AnnouncementRecipient._meta.concrete_fields
    )

    def has_module_permission(self, request):
        return _is_super_administrator(request)

    def has_view_permission(self, request, obj=None):
        return _is_super_administrator(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
