from django.contrib import admin

from .models import SavedRoadmap


@admin.register(SavedRoadmap)
class SavedRoadmapAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "role_label",
        "level",
        "total_weeks",
        "created_at",
    )
    list_filter = ("role_key", "level")
    search_fields = ("user__username", "role_label")
    readonly_fields = ("created_at", "updated_at")
