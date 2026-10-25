"""Role-based authorization helpers.

Server-side enforcement: never rely on hidden navigation alone.
"""
from django.contrib.auth.mixins import AccessMixin
from django.core.exceptions import PermissionDenied
from django.views.decorators.debug import sensitive_post_parameters


class RoleRequiredMixin(AccessMixin):
    """Restrict a class-based view to the listed roles.

    Anonymous users are redirected to login. Authenticated users without an
    allowed role receive a 403 (rendered by the custom 403 page).
    """

    allowed_roles: tuple[str, ...] = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if request.user.role not in self.allowed_roles:
            raise PermissionDenied("You do not have permission to view this page.")
        return super().dispatch(request, *args, **kwargs)


def role_required(*roles):
    """Decorator: allow only the listed roles (anonymous -> login redirect)."""

    def decorator(view_func):
        @sensitive_post_parameters()
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                from django.contrib.auth.views import redirect_to_login

                return redirect_to_login(request.get_full_path())
            if request.user.role not in roles:
                raise PermissionDenied("You do not have permission to view this page.")
            return view_func(request, *args, **kwargs)

        _wrapped.__name__ = getattr(view_func, "__name__", "wrapped_view")
        _wrapped.__doc__ = view_func.__doc__
        return _wrapped

    return decorator


def super_administrator_required(view_func):
    """Decorator: restrict to SUPER_ADMINISTRATOR only."""
    from accounts.models import User

    return role_required(User.Role.SUPER_ADMINISTRATOR)(view_func)
