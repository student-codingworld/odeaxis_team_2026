from django.contrib import admin

from .models import (
    ProjectAllocation,
    ProjectCategory,
    ProjectSubmission,
    ProjectTemplate,
)


@admin.register(ProjectCategory)
class ProjectCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name",)


@admin.register(ProjectTemplate)
class ProjectTemplateAdmin(admin.ModelAdmin):
    list_display = (
        "project_code",
        "title",
        "program",
        "branch",
        "difficulty",
        "content_status",
    )
    list_filter = ("content_status", "difficulty", "program", "branch")
    search_fields = ("project_code", "title")
    readonly_fields = (
        "content_status",
        "created_by",
        "approved_by",
        "created_at",
        "updated_at",
    )


@admin.register(ProjectAllocation)
class ProjectAllocationAdmin(admin.ModelAdmin):
    list_display = (
        "enrollment",
        "project_template",
        "selected_difficulty",
        "status",
        "due_date",
    )
    list_filter = ("status", "selected_difficulty")
    search_fields = (
        "enrollment__enrollment_number",
        "enrollment__student__full_name",
        "project_template__project_code",
    )
    readonly_fields = ("allocation_date", "created_at", "updated_at")


@admin.register(ProjectSubmission)
class ProjectSubmissionAdmin(admin.ModelAdmin):
    list_display = (
        "allocation",
        "version_number",
        "status",
        "is_late",
        "marks_awarded",
        "submitted_at",
    )
    list_filter = ("status", "is_late")
    search_fields = ("allocation__enrollment__enrollment_number",)
    readonly_fields = ("version_number", "submitted_at", "created_at", "updated_at")
