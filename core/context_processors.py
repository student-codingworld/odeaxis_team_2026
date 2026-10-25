"""Shared template context processors."""
from django.utils import timezone


def now_processor(request):
    """Provide the current timezone-aware time as ``now`` for deadline
    comparisons in templates."""
    return {"now": timezone.now()}


def app_shell(request):
    """Authenticated pages get the responsive dashboard shell.

    Provides the sidebar navigation groups, automatic breadcrumbs, the
    role label and the personal dashboard URL. Anonymous requests and
    bare template renders (error pages) receive nothing.
    """
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}

    from accounts.services import role_dashboard_url, sidebar_groups

    from .navigation import auto_breadcrumbs

    return {
        "show_app_shell": True,
        "sidebar_groups": sidebar_groups(user),
        "breadcrumbs": auto_breadcrumbs(request),
        "dashboard_url": role_dashboard_url(user.role),
    }
