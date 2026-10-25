"""Campaigns admin."""
from django.contrib import admin

from .models import InternshipBatch, InternshipCampaign


@admin.register(InternshipCampaign)
class InternshipCampaignAdmin(admin.ModelAdmin):
    list_display = (
        "campaign_code",
        "name",
        "campaign_type",
        "status",
        "is_published",
        "registration_paused",
        "display_start",
        "display_end",
    )
    list_filter = ("campaign_type", "status", "is_published", "is_featured")
    search_fields = ("name", "campaign_code")
    readonly_fields = ("slug", "status", "created_by", "created_at", "updated_at")
    ordering = ("-display_start",)


@admin.register(InternshipBatch)
class InternshipBatchAdmin(admin.ModelAdmin):
    list_display = (
        "batch_code",
        "name",
        "campaign",
        "program",
        "start_date",
        "maximum_students",
        "status",
        "is_active",
    )
    list_filter = ("status", "is_active", "program")
    search_fields = ("name", "batch_code", "campaign__name")
    ordering = ("start_date",)
