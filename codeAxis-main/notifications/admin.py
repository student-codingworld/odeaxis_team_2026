from django.contrib import admin

from .models import EmailDeliveryLog, EmailTemplate, Notification


@admin.register(EmailTemplate)
class EmailTemplateAdmin(admin.ModelAdmin):
    list_display = ("event", "name", "subject", "is_active", "updated_at")
    list_filter = ("is_active", "event")
    search_fields = ("event", "name", "subject")
    readonly_fields = ("created_by", "created_at", "updated_at")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = (
        "event",
        "title",
        "target_display",
        "is_read",
        "created_at",
    )
    list_filter = ("is_read", "event", "recipient_role")
    search_fields = ("title", "message", "recipient__email", "recipient_role")
    readonly_fields = ("created_at",)


@admin.register(EmailDeliveryLog)
class EmailDeliveryLogAdmin(admin.ModelAdmin):
    list_display = (
        "event",
        "recipient",
        "status",
        "attempts",
        "sent_at",
        "created_at",
    )
    list_filter = ("status", "event")
    search_fields = ("recipient", "subject", "event", "last_error")
    readonly_fields = (
        "event",
        "recipient",
        "subject",
        "status",
        "attempts",
        "last_error",
        "attachment_names",
        "email_template",
        "notification",
        "sent_at",
        "created_at",
        "updated_at",
    )
