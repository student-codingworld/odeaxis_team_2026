from django.contrib import admin

from .models import Enrollment, InternshipApplication


@admin.register(InternshipApplication)
class InternshipApplicationAdmin(admin.ModelAdmin):
    list_display = (
        "application_number",
        "student",
        "batch",
        "status",
        "application_date",
        "reviewed_by",
    )
    list_filter = ("status", "batch__campaign")
    search_fields = (
        "application_number",
        "student__full_name",
        "student__user__username",
        "student__user__email",
    )
    readonly_fields = ("application_number", "application_date", "created_at", "updated_at")
    autocomplete_fields = ("student", "batch")


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = (
        "enrollment_number",
        "student",
        "batch",
        "status",
        "payment_status",
        "final_price_snapshot",
        "enrollment_date",
    )
    list_filter = ("status", "payment_status", "batch__campaign")
    search_fields = (
        "enrollment_number",
        "student__full_name",
        "student__user__username",
        "student__user__email",
    )
    readonly_fields = (
        "enrollment_number",
        "enrollment_date",
        "original_price_snapshot",
        "offer_name_snapshot",
        "discount_snapshot",
        "final_price_snapshot",
        "currency_snapshot",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("student", "batch")
