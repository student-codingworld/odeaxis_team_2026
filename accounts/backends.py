"""Custom authentication backend enforcing account status."""
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth import get_user_model

User = get_user_model()


class AccountStatusBackend(ModelBackend):
    """Only users with account_status == ACTIVE may authenticate.

    Applies to both initial authentication and session-based user loading,
    so suspended/locked/inactive accounts lose access immediately.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user is not None and (
            user.account_status != User.AccountStatus.ACTIVE
            or not user.is_email_verified
        ):
            return None
        return user

    def get_user(self, user_id):
        user = super().get_user(user_id)
        if user is not None and (
            user.account_status != User.AccountStatus.ACTIVE
            or not user.is_email_verified
        ):
            return None
        return user
