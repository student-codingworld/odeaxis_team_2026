"""Shared helpers for System Health Center tests."""
from __future__ import annotations

from accounts.models import User

PASSWORD = "S3cure!TestPassw0rd"


def make_user(username: str, role: str, **kwargs) -> User:
    return User.objects.create_user(
        username=username,
        email=kwargs.pop("email", f"{username}@example.com"),
        password=kwargs.pop("password", PASSWORD),
        role=role,
        **kwargs,
    )


def make_super_admin(username: str = "shadmin") -> User:
    return make_user(username, User.Role.SUPER_ADMINISTRATOR)


# All page URLs in the System Health Center (namespace system_health).
PAGE_URLS = [
    "system_health:overview",
    "system_health:database",
    "system_health:email",
    "system_health:storage",
    "system_health:backups",
    "system_health:scheduled_jobs",
    "system_health:performance",
    "system_health:background_tasks",
    "system_health:security",
    "system_health:alerts",
    "system_health:diagnostics",
]

# State-changing endpoints (all POST).
POST_URLS = [
    "system_health:run_checks",
    "system_health:acknowledge_alert",
    "system_health:resolve_alert",
    "system_health:export_csv",  # GET-protected too, exercised separately
]

EXPORT_URLS = [
    "system_health:export_csv",
    "system_health:export_pdf",
]
