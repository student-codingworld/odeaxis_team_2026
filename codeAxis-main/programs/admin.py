"""Programs admin."""
from django.contrib import admin

from .models import Branch, Program


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "is_active", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("code", "name")


@admin.register(Program)
class ProgramAdmin(admin.ModelAdmin):
    list_display = (
        "program_code",
        "name",
        "branch",
        "difficulty",
        "duration_weeks",
        "is_featured",
        "is_active",
    )
    list_filter = ("is_active", "is_featured", "difficulty", "branch")
    search_fields = ("name", "program_code", "slug")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("created_at", "updated_at")
