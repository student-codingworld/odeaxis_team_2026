"""Reusable account services (Phase 2).

All password material is generated at runtime - nothing is hard-coded.
Temporary passwords are returned to the caller once and never stored in
plain text.
"""
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.sessions.models import Session
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from audit.services import log_audit
from notifications.services import WorkflowEvent, emit_workflow_event

from .models import TeamEmailOTP

User = get_user_model()

TEMPORARY_PASSWORD_PREFIX = "Cz!"
TEAM_EMAIL_OTP_EXPIRY_MINUTES = 10
TEAM_EMAIL_OTP_RESEND_COOLDOWN_SECONDS = 60
TEAM_EMAIL_OTP_MAX_ATTEMPTS = 5


def generate_temporary_password() -> str:
    """Generate a strong one-time password for account provisioning."""
    return TEMPORARY_PASSWORD_PREFIX + secrets.token_urlsafe(14)


def issue_team_email_otp(user, *, request=None, force=False) -> bool:
    """Email a short-lived code without persisting its plaintext value."""
    if user.role == User.Role.STUDENT or user.is_email_verified:
        return False

    now = timezone.now()
    latest_code = TeamEmailOTP.objects.filter(user=user).first()
    if (
        latest_code
        and not force
        and latest_code.created_at
        > now - timedelta(seconds=TEAM_EMAIL_OTP_RESEND_COOLDOWN_SECONDS)
    ):
        return False

    TeamEmailOTP.objects.filter(user=user, used_at__isnull=True).update(used_at=now)
    code = f"{secrets.randbelow(1_000_000):06d}"
    TeamEmailOTP.objects.create(
        user=user,
        code_hash=make_password(code),
        expires_at=now + timedelta(minutes=TEAM_EMAIL_OTP_EXPIRY_MINUTES),
    )
    path = reverse("accounts:verify_team_email")
    verification_url = (
        request.build_absolute_uri(path)
        if request
        else f"{settings.SITE_BASE_URL.rstrip('/')}{path}"
    )
    return emit_workflow_event(
        WorkflowEvent.TEAM_ACCOUNT_OTP,
        recipient=user.email,
        subject="Verify your CodeAxis team account",
        message=(
            f"Hello {user.get_full_name() or user.username},\n\n"
            f"Your CodeAxis email verification code is: {code}\n"
            f"It expires in {TEAM_EMAIL_OTP_EXPIRY_MINUTES} minutes and can "
            f"only be used once. Enter it at {verification_url}.\n\n"
            "If you did not expect this message, contact your CodeAxis "
            "administrator."
        ),
        context={
            "username": user.username,
            "role": user.get_role_display(),
            "otp": code,
            "expires_minutes": TEAM_EMAIL_OTP_EXPIRY_MINUTES,
            "verification_url": verification_url,
        },
        request=request,
    )


@transaction.atomic
def verify_team_email_otp(email: str, code: str) -> bool:
    """Verify and consume the latest unexpired code for an active team user."""
    user = (
        User.objects.select_for_update()
        .filter(email__iexact=email, is_email_verified=False)
        .exclude(role=User.Role.STUDENT)
        .first()
    )
    if user is None:
        return False

    otp = (
        TeamEmailOTP.objects.select_for_update()
        .filter(user=user, used_at__isnull=True)
        .first()
    )
    now = timezone.now()
    if (
        otp is None
        or otp.expires_at <= now
        or otp.attempts >= TEAM_EMAIL_OTP_MAX_ATTEMPTS
        or user.account_status != User.AccountStatus.ACTIVE
    ):
        return False

    otp.attempts += 1
    valid = check_password(code, otp.code_hash)
    if valid:
        otp.used_at = now
        user.is_email_verified = True
        user.save(update_fields=["is_email_verified"])
    elif otp.attempts >= TEAM_EMAIL_OTP_MAX_ATTEMPTS:
        otp.used_at = now
    otp.save(update_fields=["attempts", "used_at"])
    return valid


def role_dashboard_url(role: str) -> str:
    """Return the dashboard URL for a role."""
    from django.urls import reverse

    mapping = {
        User.Role.SUPER_ADMINISTRATOR: "accounts:super_admin_dashboard",
        User.Role.ADMINISTRATOR: "accounts:admin_dashboard",
        User.Role.INTERNSHIP_OFFER_MANAGER: "accounts:internship_manager_dashboard",
        User.Role.ACADEMIC_CONTENT_MANAGER: "accounts:content_manager_dashboard",
        User.Role.REPORTING_AUDIT_VIEWER: "accounts:reports_dashboard",
        User.Role.STUDENT: "accounts:student_dashboard",
        User.Role.AMBASSADOR: "ambassadors:dashboard",
        User.Role.AMBASSADOR_MANAGER: "ambassadors:manager_dashboard",
    }
    return reverse(mapping.get(role, "core:home"))


def sidebar_groups(user) -> list:
    """Role-specific sidebar navigation as ``[(group, [(label, url, icon)])]``.

    The same structure powers the dashboard quick links, so labels and
    destinations stay consistent everywhere in the portal.
    """
    from django.urls import reverse

    from campaigns.views import CAMPAIGN_MANAGERS
    from programs.views import PROGRAM_MANAGERS
    from projects.views import CONTENT_MANAGERS

    role = user.role
    groups = [
        (
            "Overview",
            [("Dashboard", role_dashboard_url(role), "bi-speedometer2")],
        )
    ]

    if role in (User.Role.SUPER_ADMINISTRATOR, User.Role.ADMINISTRATOR):
        people = [
            ("Student registrations", reverse("students:admin_list"), "bi-people"),
        ]
        if role == User.Role.SUPER_ADMINISTRATOR:
            people.append(("Team accounts", reverse("accounts:team_list"), "bi-person-badge"))
        groups.append(("People", people))

    if role == User.Role.SUPER_ADMINISTRATOR:
        groups.append(
            (
                "Support",
                [
                    (
                        "Query Management",
                        reverse("core:query_management"),
                        "bi-chat-left-text",
                    ),
                    (
                        "Team greetings & announcements",
                        reverse("team_announcements:list"),
                        "bi-megaphone",
                    ),
                ],
            )
        )
        groups.append(
            (
                "System infrastructure",
                [
                    (
                        "Backup & Recovery",
                        reverse("backup_management:dashboard"),
                        "bi-database-down",
                    ),
                    (
                        "System Health Center",
                        reverse("system_health:overview"),
                        "bi-heart-pulse",
                    ),
                ],
            )
        )

    if role in PROGRAM_MANAGERS:
        groups.append(
            (
                "Catalogue",
                [
                    ("Manage programs", reverse("programs:program_list"), "bi-book"),
                    ("Branches", reverse("programs:branch_list"), "bi-diagram-3"),
                ],
            )
        )

    if role in CAMPAIGN_MANAGERS:
        groups.append(
            (
                "Campaigns & pricing",
                [
                    ("Manage campaigns", reverse("campaigns:manager_list"), "bi-megaphone"),
                    ("Offers", reverse("pricing:offer_list"), "bi-tags"),
                ],
            )
        )

    if role in CONTENT_MANAGERS:
        groups.append(
            (
                "Content",
                [
                    ("Manage projects", reverse("projects:list"), "bi-folder-kanban"),
                    ("Question bank", reverse("examinations:list"), "bi-patch-question"),
                    ("Examination templates", reverse("examinations:template_list"), "bi-clipboard-check"),
                    ("Content coverage", reverse("examinations:coverage"), "bi-rulers"),
                    ("Certificate templates", reverse("certificates:template_list"), "bi-award"),
                ],
            )
        )

    if role in (User.Role.SUPER_ADMINISTRATOR, User.Role.ADMINISTRATOR):
        operations = [
            ("Applications", reverse("enrollments:admin_list"), "bi-clipboard-plus"),
            ("Project allocations", reverse("projects:allocation_list"), "bi-kanban"),
            ("Exam assignments", reverse("examinations:assignment_list"), "bi-journal-text"),
            ("Payments", reverse("payments:payment_list"), "bi-credit-card"),
            ("Certificates", reverse("certificates:certificate_list"), "bi-patch-check"),
            ("Email deliveries", reverse("notifications:delivery_list"), "bi-envelope"),
        ]
        if role == User.Role.SUPER_ADMINISTRATOR:
            operations.append(
                (
                    "Certification payment notifications",
                    reverse("notifications:certification_payment_list"),
                    "bi-cash-coin",
                )
            )
        groups.append(("Operations", operations))

    if role in (User.Role.SUPER_ADMINISTRATOR, User.Role.REPORTING_AUDIT_VIEWER):
        groups.append(
            (
                "Reports & audit",
                [
                    ("Report portal", reverse("reports:menu"), "bi-bar-chart"),
                    ("Saved filters", reverse("reports:saved_filters"), "bi-bookmark"),
                    ("Export history", reverse("reports:export_history"), "bi-download"),
                    ("Audit log", reverse("audit:log_list"), "bi-shield-check"),
                    (
                        "Analytics & Live Dashboard",
                        reverse("reports:analytics"),
                        "bi-graph-up",
                    ),
                ],
            )
        )

    if role == User.Role.STUDENT:
        groups.append(
            (
                "Learning",
                [
                    ("My applications", reverse("enrollments:my_applications"), "bi-clipboard-plus"),
                    ("My enrollments", reverse("enrollments:my_enrollments"), "bi-journal-check"),
                    ("My project", reverse("projects:my_projects"), "bi-folder-kanban"),
                    ("My exams", reverse("examinations:my_exams"), "bi-patch-question"),
                ],
            )
        )
        groups.append(
            (
                "Account",
                [
                    ("My profile", reverse("students:my_profile"), "bi-person"),
                    ("My payments", reverse("payments:my_payments"), "bi-credit-card"),
                    ("My certificates", reverse("certificates:my_certificates"), "bi-patch-check"),
                    ("My notifications", reverse("notifications:my_notifications"), "bi-bell"),
                ],
            )
        )

    if role == User.Role.AMBASSADOR:
        groups.append(
            (
                "Ambassador",
                [
                    ("My referrals", reverse("ambassadors:referral_list"), "bi-people"),
                    ("Rewards & balance", reverse("ambassadors:ledger"), "bi-wallet2"),
                    ("Withdrawal claims", reverse("ambassadors:withdrawal_claims"), "bi-cash-stack"),
                    ("My notifications", reverse("notifications:my_notifications"), "bi-bell"),
                ],
            )
        )

    if role in (User.Role.SUPER_ADMINISTRATOR, User.Role.AMBASSADOR_MANAGER):
        groups.append(
            (
                "Ambassadors",
                [
                    ("Manager dashboard", reverse("ambassadors:manager_dashboard"), "bi-speedometer2"),
                    ("Student Ambassadors", reverse("ambassadors:manager_student_list"), "bi-person-badge"),
                    ("Other Ambassadors", reverse("ambassadors:manager_other_list"), "bi-patch-check"),
                    ("Pending applications", reverse("ambassadors:manager_pending_list"), "bi-hourglass-split"),
                    ("Withdrawal claims", reverse("ambassadors:manager_claims"), "bi-cash-stack"),
                    ("Ambassador certificates", reverse("ambassadors:manager_certificates"), "bi-award"),
                ],
            )
        )

    return groups


def create_team_account(
    *,
    username: str,
    email: str,
    first_name: str = "",
    last_name: str = "",
    role: str,
    created_by=None,
    request=None,
):
    """Create a team account with a generated temporary password.

    The account starts ACTIVE with ``must_change_password`` set so the
    member must choose a real password at first login.
    """
    if role == User.Role.STUDENT:
        raise ValueError("Team accounts cannot be created with the Student role.")

    temporary_password = generate_temporary_password()
    user = User.objects.create_user(
        username=username,
        email=email,
        password=temporary_password,
        first_name=first_name,
        last_name=last_name,
        role=role,
    )
    user.account_status = User.AccountStatus.ACTIVE
    user.is_email_verified = False
    user.must_change_password = True
    user.save(
        update_fields=["account_status", "is_email_verified", "must_change_password"]
    )

    log_audit(
        action="ACCOUNT_CREATED",
        request=request,
        user=created_by,
        entity=user,
        description=f"Team account '{user.username}' created with role {role}.",
        new_value={
            "username": user.username,
            "email": user.email,
            "role": user.role,
            "account_status": user.account_status,
            "must_change_password": True,
        },
    )
    login_path = reverse("accounts:login")
    login_url = (
        request.build_absolute_uri(login_path)
        if request
        else f"{settings.SITE_BASE_URL.rstrip('/')}{login_path}"
    )
    display_name = user.get_full_name() or user.username
    email_message = (
        f"Hello {display_name},\n\n"
        f"A CodeAxis team account has been created for you.\n"
        f"Username: {user.username}\n"
        f"Role: {user.get_role_display()}\n"
        f"Temporary password: {temporary_password}\n\n"
        "Use this temporary password for your first-time login to your "
        f"CodeAxis panel: {login_url}\n"
        "After email verification and sign-in, you will be required to set "
        "a new password. An email verification code will be sent separately.\n\n"
        "If you did not expect this account, contact your CodeAxis "
        "administrator.\n\n- The CodeAxis team"
    )
    emit_workflow_event(
        WorkflowEvent.TEAM_ACCOUNT_CREATED,
        recipient=user.email,
        subject="Your CodeAxis team account is ready",
        message=email_message,
        context={
            "username": user.username,
            "role": user.get_role_display(),
            "temporary_password": temporary_password,
            "login_url": login_url,
        },
        notification_message=(
            "Your CodeAxis team account is ready. A temporary password and "
            "email verification code have been sent to your email address."
        ),
        notification_recipient=user,
        request=request,
    )
    issue_team_email_otp(user, request=request)
    return user, temporary_password


def set_account_status(user, status: str, *, actor=None, request=None) -> None:
    """Change a user's account status and keep ``is_active`` in sync.

    Non-ACTIVE statuses revoke all active sessions immediately.
    """
    old_status = user.account_status
    user.account_status = status
    user.is_active = status == User.AccountStatus.ACTIVE
    user.save(update_fields=["account_status", "is_active"])

    revoked = 0
    if status != User.AccountStatus.ACTIVE:
        revoked = revoke_user_sessions(user)

    log_audit(
        action="ACCOUNT_STATUS_CHANGED",
        request=request,
        user=actor,
        entity=user,
        description=(
            f"Account status of '{user.username}' changed from {old_status} "
            f"to {status}; sessions revoked: {revoked}."
        ),
        old_value={"account_status": old_status, "is_active": not user.is_active},
        new_value={"account_status": status, "is_active": user.is_active},
    )


def reset_user_password(user, *, actor=None, request=None) -> str:
    """Set a new generated temporary password and revoke existing sessions."""
    temporary_password = generate_temporary_password()
    user.set_password(temporary_password)
    user.must_change_password = True
    user.save(update_fields=["password", "must_change_password"])
    revoked = revoke_user_sessions(user)

    log_audit(
        action="PASSWORD_RESET",
        request=request,
        user=actor,
        entity=user,
        description=(
            f"Password reset for '{user.username}'; temporary password issued; "
            f"sessions revoked: {revoked}."
        ),
        new_value={"must_change_password": True, "sessions_revoked": revoked},
    )
    emit_workflow_event(
        WorkflowEvent.PASSWORD_RESET,
        recipient=user.email,
        subject="Your CodeAxis password has been reset",
        message=(
            f"Hello {user.get_full_name() or user.username},\n\n"
            f"Your password for '{user.username}' has been reset by an "
            f"administrator. A temporary password has been issued and your "
            f"sessions were revoked. You must change the password at your "
            f"next login.\n\n- The CodeAxis team"
        ),
        context={"username": user.username},
        notification_recipient=user,
        request=request,
    )
    return temporary_password


def change_user_password(user, raw_password: str, *, request=None) -> None:
    """Apply a new password chosen by the user and clear the forced-change flag."""
    old_must_change = user.must_change_password
    user.set_password(raw_password)
    user.must_change_password = False
    user.save(update_fields=["password", "must_change_password"])

    log_audit(
        action="PASSWORD_CHANGED",
        request=request,
        user=user,
        entity=user,
        description=f"Password changed for '{user.username}'.",
        old_value={"must_change_password": old_must_change},
        new_value={"must_change_password": False},
    )


def mark_password_changed(user, *, request=None) -> None:
    """Clear the forced-change flag after Django's PasswordChangeForm already
    hashed the new password and refreshed the session auth hash."""
    old_must_change = user.must_change_password
    user.must_change_password = False
    user.save(update_fields=["must_change_password"])

    log_audit(
        action="PASSWORD_CHANGED",
        request=request,
        user=user,
        entity=user,
        description=f"Password changed for '{user.username}'.",
        old_value={"must_change_password": old_must_change},
        new_value={"must_change_password": False},
    )


def change_user_role(user, role: str, *, actor=None, request=None) -> None:
    """Change a user's role."""
    old_role = user.role
    user.role = role
    user.save(update_fields=["role"])
    log_audit(
        action="ROLE_CHANGED",
        request=request,
        user=actor,
        entity=user,
        description=f"Role of '{user.username}' changed from {old_role} to {role}.",
        old_value={"role": old_role},
        new_value={"role": role},
    )


def revoke_user_sessions(user) -> int:
    """Delete every active session belonging to ``user``.

    Sessions are located by decoding each live session and comparing the
    stored auth user id. Returns the number of sessions removed.
    """
    from django.contrib.auth import SESSION_KEY

    user_key = str(user.pk)
    revoked = 0
    now = timezone.now()
    for session in Session.objects.filter(expire_date__gte=now):
        data = session.get_decoded()
        if data.get(SESSION_KEY) == user_key:
            session.delete()
            revoked += 1
    return revoked


__all__ = [
    "change_user_password",
    "change_user_role",
    "create_team_account",
    "generate_temporary_password",
    "mark_password_changed",
    "reset_user_password",
    "revoke_user_sessions",
    "role_dashboard_url",
    "set_account_status",
    "sidebar_groups",
]
