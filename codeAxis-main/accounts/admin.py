"""Accounts admin - user management for super administrators."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = (
        "username",
        "email",
        "first_name",
        "last_name",
        "role",
        "account_status",
        "is_email_verified",
        "must_change_password",
        "is_active",
        "last_login",
    )
    list_filter = (
        "role",
        "account_status",
        "is_email_verified",
        "must_change_password",
        "is_active",
    )
    search_fields = ("username", "email", "first_name", "last_name")
    ordering = ("username",)
    fieldsets = DjangoUserAdmin.fieldsets + (
        (
            "CodeAxis",
            {
                "fields": (
                    "role",
                    "account_status",
                    "must_change_password",
                )
            },
        ),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        (
            "CodeAxis",
            {
                "fields": (
                    "email",
                    "first_name",
                    "last_name",
                    "role",
                    "account_status",
                )
            },
        ),
    )
