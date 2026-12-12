from django.contrib import admin

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "enrollment",
        "final_amount",
        "amount_paid",
        "currency",
        "status",
        "transaction_id",
        "submitted_at",
        "verified_at",
    )
    list_filter = ("status", "payment_method", "currency")
    search_fields = (
        "enrollment__enrollment_number",
        "enrollment__student__full_name",
        "enrollment__student__user__username",
        "transaction_id",
        "payment_reference",
    )
    readonly_fields = (
        "original_amount",
        "discount_amount",
        "final_amount",
        "submitted_at",
        "verified_by",
        "verified_at",
        "created_at",
        "updated_at",
    )
    raw_id_fields = ("enrollment", "verified_by")
