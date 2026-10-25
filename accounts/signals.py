"""Authentication signals -> audit trail.

Records successful logins, logouts and failed login attempts. The attempted
username is recorded; passwords are never stored.
"""
from django.contrib.auth import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from audit.models import AuditLog
from audit.services import log_audit


@receiver(user_logged_in, dispatch_uid="accounts_audit_login")
def audit_login(sender, request, user, **kwargs):
    log_audit(
        action="LOGIN",
        request=request,
        user=user,
        entity=user,
        description=f"User '{user.username}' logged in.",
    )


@receiver(user_logged_out, dispatch_uid="accounts_audit_logout")
def audit_logout(sender, request, user, **kwargs):
    if user is None:
        return
    log_audit(
        action="LOGOUT",
        request=request,
        user=user,
        entity=user,
        description=f"User '{user.username}' logged out.",
    )


@receiver(user_login_failed, dispatch_uid="accounts_audit_login_failed")
def audit_login_failed(sender, credentials, request=None, **kwargs):
    attempted_username = credentials.get("username", "")
    log_audit(
        action="LOGIN_FAILED",
        request=request,
        user=None,
        description=f"Failed login attempt for username '{attempted_username}'.",
        new_value={"attempted_username": attempted_username},
        result_status=AuditLog.ResultStatus.FAILURE,
    )
