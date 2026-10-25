"""Forced password change middleware.

Users flagged with ``must_change_password`` (temporary passwords issued by a
super administrator) are redirected to the change-password page until they
choose a real password. Logout is always allowed.
"""
from django.conf import settings
from django.shortcuts import redirect, resolve_url
from django.urls import reverse


class ForcePasswordChangeMiddleware:
    """Redirect authenticated users who must change their password."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if self._must_redirect(request):
            return redirect(reverse("accounts:change_password"))
        return self.get_response(request)

    def _must_redirect(self, request) -> bool:
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return False
        if not user.must_change_password:
            return False

        path = request.path_info
        exempt_paths = {
            reverse("accounts:change_password"),
            reverse("accounts:logout"),
        }
        if path in exempt_paths:
            return False
        # Allow the password reset flow and static/media assets.
        if path.startswith(resolve_url(settings.STATIC_URL)):
            return False
        if path.startswith(resolve_url(settings.MEDIA_URL)):
            return False
        if path.startswith("/accounts/password-reset"):
            return False
        return True
