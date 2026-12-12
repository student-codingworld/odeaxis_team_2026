"""Pricing admin."""
from django.contrib import admin

from .models import BatchPrice, InternshipOffer


@admin.register(BatchPrice)
class BatchPriceAdmin(admin.ModelAdmin):
    list_display = (
        "batch",
        "currency",
        "original_price",
        "base_price",
        "is_free",
        "is_active",
        "effective_until",
    )
    list_filter = ("currency", "is_free", "is_active")
    search_fields = ("batch__name", "batch__batch_code")
    readonly_fields = ("created_at", "updated_at")


@admin.register(InternshipOffer)
class InternshipOfferAdmin(admin.ModelAdmin):
    list_display = (
        "offer_code",
        "name",
        "offer_type",
        "discount_type",
        "discount_value",
        "is_active",
        "auto_apply",
        "start_datetime",
        "end_datetime",
        "usage_count",
    )
    list_filter = ("offer_type", "discount_type", "is_active", "auto_apply")
    search_fields = ("name", "offer_code")
    readonly_fields = ("usage_count", "created_by", "created_at", "updated_at")
