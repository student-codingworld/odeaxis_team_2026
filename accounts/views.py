"""Accounts views: authentication, dashboards and team management."""
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordChangeView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import DetailView, FormView, ListView, TemplateView

from audit.models import AuditLog
from audit.services import log_audit

from .forms import (
    TeamAccountCreateForm,
    TeamAccountUpdateForm,
    TeamEmailOTPResendForm,
    TeamEmailVerificationForm,
)
from .models import User
from .permissions import RoleRequiredMixin
from .security import (
    LOCKOUT_MESSAGE,
    clear_failures,
    client_ip,
    is_locked_out,
    record_attempt,
)
from .services import (
    create_team_account,
    issue_team_email_otp,
    mark_password_changed,
    reset_user_password,
    revoke_user_sessions,
    role_dashboard_url,
    set_account_status,
    sidebar_groups,
    verify_team_email_otp,
)

# --- Authentication ---------------------------------------------------------


class RoleLoginView(LoginView):
    """Login with audit trail, brute-force lockout and role redirect.

    Outcomes are audited by signals (accounts/signals.py). This view
    additionally enforces the lockout BEFORE authentication runs, so a
    locked client can never verify passwords through response
    differences. The lockout notice is passed via ``lockout_message``
    to keep the generic invalid-credentials message unchanged.
    """

    template_name = "registration/login.html"
    redirect_authenticated_user = True

    @staticmethod
    def _attempt_username(request):
        return (request.POST.get("username") or "").strip()[:150]

    def post(self, request, *args, **kwargs):
        username = self._attempt_username(request)
        ip = client_ip(request)
        if is_locked_out(username, ip):
            log_audit(
                action="LOGIN_LOCKED",
                request=request,
                user=None,
                description=(
                    f"Sign-in blocked for username '{username}': "
                    "failed-attempt lockout active."
                ),
                new_value={"attempted_username": username},
                result_status=AuditLog.ResultStatus.DENIED,
            )
            form = self.get_form()  # bound from request.POST via get_form_kwargs
            context = self.get_context_data(form=form)
            context["lockout_message"] = LOCKOUT_MESSAGE
            return self.render_to_response(context)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        username = self._attempt_username(self.request)
        record_attempt(username, client_ip(self.request), successful=True)
        clear_failures(username)
        return super().form_valid(form)

    def form_invalid(self, form):
        record_attempt(
            self._attempt_username(self.request),
            client_ip(self.request),
            successful=False,
        )
        return super().form_invalid(form)

    def get_success_url(self):
        return self.get_redirect_url() or role_dashboard_url(self.request.user.role)


class RoleLogoutView(LogoutView):
    """POST-only logout (Django default) with audit via signals."""

    next_page = reverse_lazy("core:home")


class RolePasswordChangeView(PasswordChangeView):
    """Change password, clear forced-change flag, audit the event."""

    template_name = "registration/password_change.html"
    success_url = reverse_lazy("core:home")

    def form_valid(self, form):
        response = super().form_valid(form)
        # Django's form already hashed the password and refreshed the session
        # auth hash; only clear the flag and record the audit entry.
        mark_password_changed(form.user, request=self.request)
        messages.success(self.request, "Your password has been changed.")
        return response

    def get_success_url(self):
        return role_dashboard_url(self.request.user.role)


class TeamEmailVerificationView(View):
    """Verify the email address of a newly provisioned team account."""

    template_name = "accounts/verify_email.html"

    def get(self, request):
        return self._render()

    def post(self, request):
        action = request.POST.get("action")
        if action == "verify":
            form = TeamEmailVerificationForm(request.POST)
            if form.is_valid() and verify_team_email_otp(
                form.cleaned_data["email"], form.cleaned_data["code"]
            ):
                messages.success(
                    request, "Email verified. You can now sign in to your account."
                )
                return redirect("accounts:login")
            if form.is_valid():
                form.add_error(
                    None,
                    "The email or verification code is invalid, expired, or already used.",
                )
            return self._render(verification_form=form)

        if action == "resend":
            form = TeamEmailOTPResendForm(request.POST)
            if form.is_valid():
                user = User.objects.filter(
                    email__iexact=form.cleaned_data["email"],
                    is_email_verified=False,
                    account_status=User.AccountStatus.ACTIVE,
                ).exclude(role=User.Role.STUDENT).first()
                if user:
                    issue_team_email_otp(user, request=request)
                messages.info(
                    request,
                    "If this address has an eligible account, a new code will "
                    "be sent when resending is allowed.",
                )
                return redirect("accounts:verify_team_email")
            return self._render(resend_form=form)

        messages.error(request, "Choose whether to verify or resend a code.")
        return self._render()

    def _render(self, verification_form=None, resend_form=None):
        from django.shortcuts import render

        return render(
            self.request,
            self.template_name,
            {
                "verification_form": verification_form or TeamEmailVerificationForm(),
                "resend_form": resend_form or TeamEmailOTPResendForm(),
            },
        )

class RolePasswordResetView(PasswordResetView):
    template_name = "registration/password_reset_form.html"
    email_template_name = "registration/password_reset_email.txt"
    subject_template_name = "registration/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")


class RolePasswordResetDoneView(PasswordResetDoneView):
    template_name = "registration/password_reset_done.html"


class RolePasswordResetConfirmView(PasswordResetConfirmView):
    template_name = "registration/password_reset_confirm.html"
    success_url = reverse_lazy("accounts:password_reset_complete")


class RolePasswordResetCompleteView(PasswordResetCompleteView):
    template_name = "registration/password_reset_complete.html"


# --- Role dashboards (placeholders until later phases) ----------------------


class _DashboardBase(LoginRequiredMixin, RoleRequiredMixin, TemplateView):
    template_name = "accounts/dashboard.html"
    portal_title = ""
    phase_note = ""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        # Quick links mirror the sidebar (minus its Overview entry) so the
        # dashboard chips and the responsive navigation never drift apart.
        groups = sidebar_groups(user)
        quick_links = [
            (label, url)
            for _group, links in groups[1:]
            for label, url, _icon in links
        ]
        context.update(
            {
                "portal_title": self.portal_title,
                "role_label": user.get_role_display(),
                "role": user.role,
                "phase_note": self.phase_note,
                "is_super_administrator": user.role == User.Role.SUPER_ADMINISTRATOR,
                "quick_links": quick_links,
            }
        )
        return context


class SuperAdministratorDashboardView(_DashboardBase):
    allowed_roles = (User.Role.SUPER_ADMINISTRATOR,)
    portal_title = "Super Administrator Dashboard"
    phase_note = "Team accounts, reports, exports and audit logs are live."


class AdministratorDashboardView(_DashboardBase):
    allowed_roles = (User.Role.ADMINISTRATOR,)
    portal_title = "Administrator Dashboard"
    phase_note = "Student activation, project review and examinations are live. Certificates arrive in a later phase."


class InternshipManagerDashboardView(_DashboardBase):
    allowed_roles = (User.Role.INTERNSHIP_OFFER_MANAGER,)
    portal_title = "Internship Offer Manager Dashboard"
    phase_note = "Campaign, batch, pricing and offer management is live."


class ContentManagerDashboardView(_DashboardBase):
    allowed_roles = (User.Role.ACADEMIC_CONTENT_MANAGER,)
    portal_title = "Academic Content Manager Dashboard"
    phase_note = "Project templates, question bank and examination templates are live and managed here."


class ReportsDashboardView(_DashboardBase):
    allowed_roles = (User.Role.REPORTING_AUDIT_VIEWER,)
    portal_title = "Reports & Audit Dashboard"
    phase_note = "Read-only reports, CSV exports, print layouts, saved filters and the audit viewer are live."


class StudentDashboardView(_DashboardBase):
    allowed_roles = (User.Role.STUDENT,)
    portal_title = "Student Dashboard"
    phase_note = "Applications, projects, examinations, payments and certificates are live."

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile = getattr(self.request.user, "student_profile", None)
        context["student_profile"] = profile
        return context


# --- Team account management (Super Administrator only) ---------------------


class _SuperAdminOnlyMixin(LoginRequiredMixin, RoleRequiredMixin):
    allowed_roles = (User.Role.SUPER_ADMINISTRATOR,)


class TeamAccountListView(_SuperAdminOnlyMixin, ListView):
    model = User
    template_name = "accounts/team_list.html"
    context_object_name = "team_accounts"
    paginate_by = 20

    def get_queryset(self):
        queryset = User.objects.filter(
            role__in=[r[0] for r in User.Role.choices if r[0] != User.Role.STUDENT]
        ).order_by("username")
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(username__icontains=query)
                | Q(email__icontains=query)
                | Q(first_name__icontains=query)
                | Q(last_name__icontains=query)
            )
        role = self.request.GET.get("role", "")
        if role in dict(User.Role.choices):
            queryset = queryset.filter(role=role)
        status = self.request.GET.get("status", "")
        if status in dict(User.AccountStatus.choices):
            queryset = queryset.filter(account_status=status)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["role_choices"] = User.Role.choices
        context["status_choices"] = User.AccountStatus.choices
        context["current_filters"] = {
            "q": self.request.GET.get("q", ""),
            "role": self.request.GET.get("role", ""),
            "status": self.request.GET.get("status", ""),
        }
        return context


class TeamAccountCreateView(_SuperAdminOnlyMixin, FormView):
    form_class = TeamAccountCreateForm
    template_name = "accounts/team_form.html"

    def form_valid(self, form):
        data = form.cleaned_data
        user, temporary_password = create_team_account(
            username=data["username"],
            email=data["email"],
            first_name=data.get("first_name", ""),
            last_name=data.get("last_name", ""),
            role=data["role"],
            created_by=self.request.user,
            request=self.request,
        )
        from notifications.models import EmailDeliveryLog
        from notifications.services import WorkflowEvent

        otp_email = EmailDeliveryLog.objects.filter(
            event=WorkflowEvent.TEAM_ACCOUNT_OTP, recipient=user.email
        ).first()
        account_email = EmailDeliveryLog.objects.filter(
            event=WorkflowEvent.TEAM_ACCOUNT_CREATED, recipient=user.email
        ).first()
        if account_email and account_email.status == EmailDeliveryLog.Status.FAILED:
            messages.warning(
                self.request,
                "Account created, but the temporary-password email could not be "
                "sent. Check Email deliveries and reset the password after "
                "resolving the email issue.",
            )
        if otp_email and otp_email.status == EmailDeliveryLog.Status.FAILED:
            messages.warning(
                self.request,
                "Account created, but the verification email could not be sent. "
                "Check Email deliveries and have the user request a new code.",
            )
        messages.success(
            self.request,
            f"Team account '{user.username}' created. "
            f"Temporary password: {temporary_password} "
            "(shown once - the member must change it at first login). "
            "A verification code was emailed to the new account.",
        )
        return redirect("accounts:team_detail", pk=user.pk)


class TeamAccountDetailView(_SuperAdminOnlyMixin, DetailView):
    model = User
    template_name = "accounts/team_detail.html"
    context_object_name = "team_member"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        member = self.object
        context["update_form"] = TeamAccountUpdateForm(instance=member)
        context["role_choices"] = [
            (r, l) for r, l in User.Role.choices if r != User.Role.STUDENT
        ]
        context["audit_logs"] = member.audit_logs.all()[:25]
        return context


class TeamAccountUpdateView(_SuperAdminOnlyMixin, View):
    """POST-only update of email/name/role."""

    def post(self, request, pk):
        member = get_object_or_404(User, pk=pk)
        form = TeamAccountUpdateForm(request.POST, instance=member)
        if not form.is_valid():
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"{field}: {error}")
            return redirect("accounts:team_detail", pk=pk)

        old_role = member.role
        old_email = member.email
        updated = form.save()
        if updated.email.casefold() != old_email.casefold():
            updated.is_email_verified = False
            updated.save(update_fields=["is_email_verified"])
            issue_team_email_otp(updated, request=request, force=True)
        log_audit(
            action="ACCOUNT_UPDATED",
            request=request,
            user=request.user,
            entity=updated,
            description=f"Team account '{updated.username}' updated.",
            old_value={"role": old_role},
            new_value={"role": updated.role},
        )
        if updated.role != old_role:
            change_user_role(updated, updated.role, actor=request.user, request=request)
        messages.success(request, f"Account '{updated.username}' updated.")
        return redirect("accounts:team_detail", pk=pk)


class TeamAccountStatusView(_SuperAdminOnlyMixin, View):
    """POST-only account status transitions."""

    ACTION_MAP = {
        "activate": User.AccountStatus.ACTIVE,
        "deactivate": User.AccountStatus.INACTIVE,
        "suspend": User.AccountStatus.SUSPENDED,
        "lock": User.AccountStatus.LOCKED,
    }

    def post(self, request, pk):
        member = get_object_or_404(User, pk=pk)
        action = request.POST.get("action", "")
        if action not in self.ACTION_MAP:
            messages.error(request, "Unknown status action.")
            return redirect("accounts:team_detail", pk=pk)
        set_account_status(
            member, self.ACTION_MAP[action], actor=request.user, request=request
        )
        messages.success(
            request, f"Account '{member.username}' is now {member.get_account_status_display()}."
        )
        return redirect("accounts:team_detail", pk=pk)


class TeamAccountPasswordResetView(_SuperAdminOnlyMixin, View):
    """POST-only temporary password reset; shows the password once."""

    def post(self, request, pk):
        member = get_object_or_404(User, pk=pk)
        temporary_password = reset_user_password(
            member, actor=request.user, request=request
        )
        messages.success(
            request,
            f"Password reset for '{member.username}'. "
            f"New temporary password: {temporary_password} (shown once).",
        )
        return redirect("accounts:team_detail", pk=pk)


class TeamAccountRevokeSessionsView(_SuperAdminOnlyMixin, View):
    """POST-only session revocation."""

    def post(self, request, pk):
        member = get_object_or_404(User, pk=pk)
        revoked = revoke_user_sessions(member)
        log_audit(
            action="SESSIONS_REVOKED",
            request=request,
            user=request.user,
            entity=member,
            description=(
                f"Revoked {revoked} session(s) for '{member.username}'."
            ),
            new_value={"sessions_revoked": revoked},
        )
        messages.success(
            request, f"Revoked {revoked} session(s) for '{member.username}'."
        )
        return redirect("accounts:team_detail", pk=pk)
