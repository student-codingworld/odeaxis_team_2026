"""Server-side authorization for Backup & Recovery Management.

The feature is exclusively available to the existing SUPER_ADMINISTRATOR
role. No new role or authority is introduced; these helpers simply wrap
``accounts.permissions`` so every view in this app enforces the same
server-side check (hiding navigation is never sufficient).
"""
from accounts.models import User
from accounts.permissions import (
    RoleRequiredMixin,
    role_required,
    super_administrator_required,
)

SUPER_ADMINISTRATOR_ONLY = (User.Role.SUPER_ADMINISTRATOR,)


class SuperAdminOnlyMixin(RoleRequiredMixin):
    """Restrict a class-based view to SUPER_ADMINISTRATOR."""

    allowed_roles = SUPER_ADMINISTRATOR_ONLY


# Re-exported for symmetric imports inside this app.
__all__ = [
    "SUPER_ADMINISTRATOR_ONLY",
    "SuperAdminOnlyMixin",
    "role_required",
    "super_administrator_required",
]
