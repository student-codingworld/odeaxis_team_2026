"""Students admin."""
from django.contrib import admin

from .models import StudentProfile


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = (
        "full_name",
        "user",
        "enrollment_number",
        "current_course_or_qualification",
        "status",
        "created_at",
    )
    list_filter = ("status", "current_course_or_qualification", "branch")
    search_fields = ("full_name", "user__username", "user__email", "enrollment_number")
    readonly_fields = ("enrollment_number", "activated_by", "activated_at", "created_at", "updated_at")
    ordering = ("-created_at",)
