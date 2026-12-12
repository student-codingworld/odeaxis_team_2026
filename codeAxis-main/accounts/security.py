"""Brute-force login protection (Phase 14 hardening).

Rules, all configurable through settings/env vars:

- a username locks after ``LOGIN_MAX_ATTEMPTS`` failures inside the
  ``LOGIN_LOCKOUT_WINDOW_MINUTES`` window;
- an IP locks after ``LOGIN_MAX_IP_ATTEMPTS`` failures inside the same
  window (protects against password spraying across usernames);
- a successful login clears that username's failure rows.

Passwords are never stored or logged. Windows are computed with
timezone-aware datetimes so behaviour matches ``USE_TZ`` deployments.
"""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import LoginAttempt

LOCKOUT_MESSAGE = (
    "Too many failed sign-in attempts. Please wait a few minutes and try again."
)


def client_ip(request):
    """Best-effort client IP from REMOTE_ADDR (proxy setup documented)."""
    addr = (request.META.get("REMOTE_ADDR") or "").strip()
    return addr or None


def lockout_window() -> timedelta:
    return timedelta(minutes=getattr(settings, "LOGIN_LOCKOUT_WINDOW_MINUTES", 15))


def is_locked_out(username, ip_address) -> bool:
    """True when the username or the IP has too many recent failures."""
    cutoff = timezone.now() - lockout_window()
    if username:
        failures = LoginAttempt.objects.filter(
            username=username, successful=False, created_at__gte=cutoff
        ).count()
        if failures >= getattr(settings, "LOGIN_MAX_ATTEMPTS", 5):
            return True
    if ip_address:
        ip_failures = LoginAttempt.objects.filter(
            ip_address=ip_address, successful=False, created_at__gte=cutoff
        ).count()
        if ip_failures >= getattr(settings, "LOGIN_MAX_IP_ATTEMPTS", 20):
            return True
    return False


def record_attempt(username, ip_address, *, successful) -> LoginAttempt:
    """Persist one attempt and prune rows outside the lockout window."""
    LoginAttempt.objects.filter(
        created_at__lt=timezone.now() - lockout_window()
    ).delete()
    return LoginAttempt.objects.create(
        username=(username or "")[:150],
        ip_address=ip_address,
        successful=successful,
    )


def clear_failures(username):
    """Successful login wipes the username's failure history."""
    if username:
        LoginAttempt.objects.filter(username=username, successful=False).delete()
