"""Ambassador Program views.

Public pages (info + registration), the ambassador dashboard and the
Ambassador Manager portal. Every privileged surface is server-side gated.
"""
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import login
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import DetailView, ListView, TemplateView

from accounts.backends import AccountStatusBackend
from accounts.permissions import RoleRequiredMixin, role_required

from . import policy, services
from .forms import (
    AmbassadorRegistrationForm,
    CategoryAssignForm,
    ManualAdjustmentForm,
    ProgramStatusForm,
    WithdrawalClaimForm,
)
from .models import (
    AmbassadorCertificate,
    AmbassadorCategory,
    AmbassadorProgramConfig,
    AmbassadorProfile,
    AmbassadorStatus,
    Referral,
    RewardTransaction,
    RewardTransactionType,
    WithdrawalClaim,
    WithdrawalStatus,
)

AMBASSADOR_ROLES = ("AMBASSADOR",)
MANAGER_ROLES = ("SUPER_ADMINISTRATOR", "AMBASSADOR_MANAGER")
PUBLIC_NO_DECORATOR = True


def _get_ambassador_profile(user) -> AmbassadorProfile:
    return get_object_or_404(AmbassadorProfile, user=user)


# ---------------------------------------------------------------------------
# Public pages
# ---------------------------------------------------------------------------

def program_info(request):
    """Public Ambassador Program information page."""
    context = {
        "reward_summary": policy.public_reward_summary(),
        "program_active": services.program_is_active(),
        "program_config": AmbassadorProgramConfig.get_solo(),
    }
    return render(request, "ambassadors/program_info.html", context)


class AmbassadorRegisterView(View):
    """Public ambassador registration, separate from student registration."""

    template_name = "ambassadors/register.html"

    def get(self, request):
        if request.user.is_authenticated:
            return redirect("core:home")
        if not services.program_is_active():
            messages.info(
                request,
                "The Ambassador Program is currently not accepting new applications.",
            )
            return redirect("ambassadors:program_info")
        return render(
            request,
            self.template_name,
            {"form": AmbassadorRegistrationForm(), "program_active": True},
        )

    def post(self, request):
        if not services.program_is_active():
            messages.error(request, "The Ambassador Program is currently paused.")
            return redirect("ambassadors:program_info")
        form = AmbassadorRegistrationForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form, "program_active": True})
        data = form.cleaned_data
        try:
            user, profile = services.register_ambassador(
                full_name=data["full_name"],
                phone_number=data["phone_number"],
                email=data["email"],
                username=data["username"],
                password=data["password1"],
                payment_method=data["payment_method"],
                upi_id=data.get("upi_id", ""),
                bank_name=data.get("bank_name", ""),
                account_holder_name=data.get("account_holder_name", ""),
                account_number=data.get("account_number", ""),
                bank_ifsc=data.get("bank_ifsc", ""),
                has_qualifying_certificate=data["has_qualifying_certificate"] == "yes",
                claimed_certificate_number=data.get("claimed_certificate_number", ""),
                request=request,
            )
        except ValueError as exc:
            form.add_error(None, str(exc))
            return render(request, self.template_name, {"form": form, "program_active": True})
        login(request, user, backend="accounts.backends.AccountStatusBackend")
        messages.success(
            request,
            "Your Ambassador application has been received. Our team will review it shortly.",
        )
        return redirect("ambassadors:dashboard")


def verify_ambassador_certificate(request):
    """Public verification for ambassador certificates."""
    query = (request.GET.get("q") or request.GET.get("code") or "").strip()
    certificate = None
    if query:
        certificate = services.find_ambassador_certificate_by_verification(query)
    context = {"query": query, "certificate": certificate}
    return render(request, "ambassadors/verify_certificate.html", context)


# ---------------------------------------------------------------------------
# Ambassador dashboard
# ---------------------------------------------------------------------------

class AmbassadorDashboardView(RoleRequiredMixin, TemplateView):
    allowed_roles = AMBASSADOR_ROLES
    template_name = "ambassadors/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile = _get_ambassador_profile(self.request.user)
        referrals = profile.referrals.select_related("student", "student__user")
        successful = services.qualifying_referral_count(profile)
        balance = services.available_balance(profile)
        totals = profile.ledger_entries.aggregate(
            rewards=Sum("amount", filter=Q(transaction_type=RewardTransactionType.REFERRAL_REWARD)),
            bonuses=Sum("amount", filter=Q(transaction_type=RewardTransactionType.MILESTONE_BONUS)),
            credits=Sum("amount", filter=Q(transaction_type=RewardTransactionType.MANUAL_CREDIT)),
            debits=Sum("amount", filter=Q(transaction_type=RewardTransactionType.MANUAL_DEBIT)),
            withdrawals=Sum("amount", filter=Q(transaction_type=RewardTransactionType.WITHDRAWAL_DEBIT)),
        )
        for referral in referrals:
            services.refresh_referral_status(referral)
        live_cert = AmbassadorCertificate.objects.filter(
            ambassador=profile, status=AmbassadorCertificate.Status.VALID
        ).first()
        context.update(
            {
                "profile": profile,
                "referrals": referrals[:20],
                "total_referrals": referrals.count(),
                "successful_referrals": successful,
                "balance": balance,
                "totals": totals,
                "next_milestone": policy.next_milestone(profile.category, successful),
                "milestone_progress": {
                    "toward_bonus": min(successful, policy.STUDENT_MILESTONE_REFERRAL_COUNT),
                    "bonus_target": policy.STUDENT_MILESTONE_REFERRAL_COUNT,
                    "toward_certificate": min(successful, policy.STUDENT_CERTIFICATE_REFERRAL_COUNT),
                    "certificate_target": policy.STUDENT_CERTIFICATE_REFERRAL_COUNT,
                    "toward_tier3": min(successful, policy.STUDENT_TIER3_START - 1)
                    if profile.category == AmbassadorCategory.STUDENT
                    else min(successful, policy.OTHER_TIER2_START - 1),
                    "tier3_target": policy.STUDENT_TIER3_START
                    if profile.category == AmbassadorCategory.STUDENT
                    else policy.OTHER_TIER2_START,
                },
                "recent_transactions": profile.ledger_entries.select_related("referral")[:10],
                "live_certificate": live_cert,
                "program_active": services.program_is_active(),
                "withdrawal_min": policy.MINIMUM_WITHDRAWAL,
            }
        )
        return context


class AmbassadorReferralListView(RoleRequiredMixin, ListView):
    allowed_roles = AMBASSADOR_ROLES
    template_name = "ambassadors/referral_list.html"
    context_object_name = "referrals"
    paginate_by = 20

    def get_queryset(self):
        profile = _get_ambassador_profile(self.request.user)
        qs = profile.referrals.select_related("student", "student__user").order_by("-referred_at")
        status = self.request.GET.get("status", "")
        if status:
            qs = qs.filter(status=status)
        q = (self.request.GET.get("q") or "").strip()
        if q:
            qs = qs.filter(
                Q(student__full_name__icontains=q)
                | Q(student__user__email__icontains=q)
                | Q(student__enrollment_number__icontains=q)
            )
        for referral in qs:
            services.refresh_referral_status(referral)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_choices"] = Referral.Status.choices
        context["current_status"] = self.request.GET.get("status", "")
        context["q"] = self.request.GET.get("q", "")
        return context


class AmbassadorLedgerView(RoleRequiredMixin, ListView):
    allowed_roles = AMBASSADOR_ROLES
    template_name = "ambassadors/ledger.html"
    context_object_name = "transactions"
    paginate_by = 25

    def get_queryset(self):
        profile = _get_ambassador_profile(self.request.user)
        return profile.ledger_entries.select_related("referral", "enrollment").order_by("-created_at")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile = _get_ambassador_profile(self.request.user)
        context["profile"] = profile
        context["balance"] = services.available_balance(profile)
        return context


class AmbassadorWithdrawalClaimView(RoleRequiredMixin, View):
    allowed_roles = AMBASSADOR_ROLES
    template_name = "ambassadors/withdrawal_claims.html"

    def get(self, request):
        profile = _get_ambassador_profile(request.user)
        form = WithdrawalClaimForm(
            initial={"contact_email": profile.user.email}
        )
        claims = profile.withdrawal_claims.order_by("-requested_at")
        context = {
            "profile": profile,
            "form": form,
            "claims": claims,
            "balance": services.available_balance(profile),
            "withdrawal_min": policy.MINIMUM_WITHDRAWAL,
            "withdrawal_email": "coderzone7565@gmail.com",
        }
        return render(request, self.template_name, context)

    def post(self, request):
        profile = _get_ambassador_profile(request.user)
        form = WithdrawalClaimForm(request.POST)
        if not form.is_valid():
            claims = profile.withdrawal_claims.order_by("-requested_at")
            return render(
                request,
                self.template_name,
                {
                    "profile": profile,
                    "form": form,
                    "claims": claims,
                    "balance": services.available_balance(profile),
                    "withdrawal_min": policy.MINIMUM_WITHDRAWAL,
                    "withdrawal_email": "coderzone7565@gmail.com",
                },
            )
        try:
            claim = services.create_withdrawal_claim(
                profile,
                amount=form.cleaned_data["amount"],
                contact_email=form.cleaned_data.get("contact_email", ""),
                request=request,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("ambassadors:withdrawal_claims")
        messages.success(
            request,
            f"Withdrawal claim of ₹{claim.amount} recorded. Payouts are processed manually by the CodeAxis team.",
        )
        return redirect("ambassadors:withdrawal_claims")


class AmbassadorCertificateDownloadView(RoleRequiredMixin, View):
    allowed_roles = AMBASSADOR_ROLES

    def get(self, request, pk):
        from core.files import protected_file_response

        profile = _get_ambassador_profile(request.user)
        cert = get_object_or_404(AmbassadorCertificate, pk=pk, ambassador=profile)
        which = request.GET.get("format", "pdf")
        if which == "jpg" and cert.jpg_file:
            return protected_file_response(cert.jpg_file, f"{cert.certificate_number}.jpg")
        if which == "qr" and cert.qr_code:
            return protected_file_response(cert.qr_code, f"{cert.certificate_number}-qr.png")
        if cert.pdf_file:
            return protected_file_response(cert.pdf_file, f"{cert.certificate_number}.pdf")
        messages.error(request, "Certificate files are not available yet.")
        return redirect("ambassadors:dashboard")


# ---------------------------------------------------------------------------
# Ambassador Manager portal
# ---------------------------------------------------------------------------

class ManagerDashboardView(RoleRequiredMixin, TemplateView):
    allowed_roles = MANAGER_ROLES
    template_name = "ambassadors/manager_dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profiles = AmbassadorProfile.objects.all()
        referrals = Referral.objects.all()
        ledger = RewardTransaction.objects.all()
        context.update(
            {
                "config": AmbassadorProgramConfig.get_solo(),
                "total_student": profiles.filter(category=AmbassadorCategory.STUDENT).count(),
                "total_other": profiles.filter(category=AmbassadorCategory.OTHER).count(),
                "pending": profiles.filter(status=AmbassadorStatus.PENDING).count(),
                "active": profiles.filter(status=AmbassadorStatus.ACTIVE).count(),
                "suspended": profiles.filter(status=AmbassadorStatus.SUSPENDED).count(),
                "deactivated": profiles.filter(status=AmbassadorStatus.DEACTIVATED).count(),
                "rejected": profiles.filter(status=AmbassadorStatus.REJECTED).count(),
                "total_referrals": referrals.count(),
                "total_successful": Referral.objects.filter(
                    reward_credited_at__isnull=False
                ).count(),
                "total_rewards": ledger.filter(
                    transaction_type=RewardTransactionType.REFERRAL_REWARD
                ).aggregate(total=Sum("amount"))["total"]
                or Decimal("0.00"),
                "total_bonuses": ledger.filter(
                    transaction_type=RewardTransactionType.MILESTONE_BONUS
                ).aggregate(total=Sum("amount"))["total"]
                or Decimal("0.00"),
                "total_outstanding": _manager_outstanding_balance(),
                "total_certificates": AmbassadorCertificate.objects.filter(
                    status=AmbassadorCertificate.Status.VALID
                ).count(),
                "open_claims": WithdrawalClaim.objects.filter(
                    status__in=(
                        WithdrawalStatus.REQUESTED,
                        WithdrawalStatus.UNDER_REVIEW,
                        WithdrawalStatus.APPROVED,
                    )
                ).count(),
                "program_form": ProgramStatusForm(),
                "adjustment_form": ManualAdjustmentForm(),
            }
        )
        return context


def _manager_outstanding_balance() -> Decimal:
    from django.db.models import F

    total = Decimal("0.00")
    for profile in AmbassadorProfile.objects.filter(status=AmbassadorStatus.ACTIVE):
        total += services.available_balance(profile)
    return total


class _ManagerAmbassadorList(ListView):
    allowed_roles = MANAGER_ROLES
    template_name = "ambassadors/manager_list.html"
    context_object_name = "profiles"
    paginate_by = 25
    category_filter = None
    status_filter = None

    def get_queryset(self):
        qs = AmbassadorProfile.objects.select_related("user", "verified_certificate").order_by(
            "-created_at"
        )
        if self.category_filter:
            qs = qs.filter(category=self.category_filter)
        if self.status_filter:
            qs = qs.filter(status=self.status_filter)
        status = self.request.GET.get("status", "")
        if status and not self.status_filter:
            qs = qs.filter(status=status)
        q = (self.request.GET.get("q") or "").strip()
        if q:
            qs = qs.filter(
                Q(full_name__icontains=q)
                | Q(user__email__icontains=q)
                | Q(referral_code__icontains=q)
                | Q(phone_number__icontains=q)
            )
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_choices"] = AmbassadorStatus.choices
        context["current_status"] = self.request.GET.get("status", "")
        context["q"] = self.request.GET.get("q", "")
        context["heading"] = getattr(self, "heading", "Ambassadors")
        context["category_filter"] = self.category_filter
        return context


class ManagerStudentListView(_ManagerAmbassadorList):
    category_filter = AmbassadorCategory.STUDENT
    heading = "Student Ambassadors"


class ManagerOtherListView(_ManagerAmbassadorList):
    category_filter = AmbassadorCategory.OTHER
    heading = "Other Ambassadors"


class ManagerPendingListView(_ManagerAmbassadorList):
    status_filter = AmbassadorStatus.PENDING
    heading = "Pending Applications"


class ManagerAmbassadorDetailView(RoleRequiredMixin, DetailView):
    allowed_roles = MANAGER_ROLES
    model = AmbassadorProfile
    template_name = "ambassadors/manager_detail.html"
    context_object_name = "profile"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile = self.object
        referrals = profile.referrals.select_related("student", "student__user").order_by("-referred_at")
        for referral in referrals:
            services.refresh_referral_status(referral)
        enrollments = []
        for referral in referrals:
            for enrollment in referral.student.enrollments.select_related(
                "batch__program", "batch__campaign", "payment"
            ):
                enrollments.append({"referral": referral, "enrollment": enrollment})
        context.update(
            {
                "referrals": referrals,
                "enrollment_rows": enrollments,
                "ledger": profile.ledger_entries.select_related("referral", "enrollment")[:50],
                "balance": services.available_balance(profile),
                "successful": services.qualifying_referral_count(profile),
                "claims": profile.withdrawal_claims.order_by("-requested_at"),
                "category_form": CategoryAssignForm(initial={"category": profile.category}),
            }
        )
        return context


class ManagerAmbassadorActionView(RoleRequiredMixin, View):
    allowed_roles = MANAGER_ROLES

    def post(self, request, pk):
        profile = get_object_or_404(AmbassadorProfile, pk=pk)
        action = request.POST.get("action", "")
        reason = (request.POST.get("reason") or "").strip()
        try:
            if action == "activate":
                services.activate_ambassador(profile, actor=request.user, request=request)
                messages.success(request, f"{profile.full_name} activated.")
            elif action == "suspend":
                services.suspend_ambassador(
                    profile, reason=reason, actor=request.user, request=request
                )
                messages.success(request, f"{profile.full_name} suspended.")
            elif action == "deactivate":
                services.deactivate_ambassador(
                    profile, reason=reason, actor=request.user, request=request
                )
                messages.success(request, f"{profile.full_name} deactivated.")
            elif action == "restore":
                services.restore_ambassador(profile, actor=request.user, request=request)
                messages.success(request, f"{profile.full_name} restored to active.")
            elif action == "reject":
                services.reject_ambassador(
                    profile, reason=reason, actor=request.user, request=request
                )
                messages.success(request, f"{profile.full_name} rejected.")
            elif action == "assign_category":
                category = request.POST.get("category", "")
                services.assign_category(
                    profile, category=category, actor=request.user, request=request
                )
                messages.success(request, f"Category set to {category}.")
            else:
                messages.error(request, "Unknown action.")
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect("ambassadors:manager_detail", pk=pk)


class ManagerProgramStatusView(RoleRequiredMixin, View):
    allowed_roles = MANAGER_ROLES

    def post(self, request):
        form = ProgramStatusForm(request.POST)
        if not form.is_valid():
            for error in form.errors.values():
                messages.error(request, " ".join(error))
            return redirect("ambassadors:manager_dashboard")
        is_active = form.cleaned_data["action"] == "activate"
        services.set_program_status(
            is_active=is_active,
            reason=form.cleaned_data.get("reason", ""),
            actor=request.user,
            request=request,
        )
        messages.success(
            request,
            "Ambassador program activated." if is_active else "Ambassador program paused.",
        )
        return redirect("ambassadors:manager_dashboard")


class ManagerAdjustmentView(RoleRequiredMixin, View):
    allowed_roles = MANAGER_ROLES

    def post(self, request):
        form = ManualAdjustmentForm(request.POST)
        if not form.is_valid():
            for error in form.errors.values():
                messages.error(request, " ".join(error))
            return redirect("ambassadors:manager_dashboard")
        data = form.cleaned_data
        try:
            tx = services.apply_manual_adjustment(
                data["ambassador"],
                adjustment_type=data["adjustment_type"],
                amount=data["amount"],
                reason=data["reason"],
                actor=request.user,
                request=request,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("ambassadors:manager_dashboard")
        messages.success(
            request,
            f"Adjustment recorded ({tx.transaction_type} ₹{tx.amount}).",
        )
        return redirect("ambassadors:manager_detail", pk=data["ambassador"].pk)


class ManagerClaimListView(RoleRequiredMixin, ListView):
    allowed_roles = MANAGER_ROLES
    template_name = "ambassadors/manager_claims.html"
    context_object_name = "claims"
    paginate_by = 25

    def get_queryset(self):
        qs = WithdrawalClaim.objects.select_related(
            "ambassador", "ambassador__user", "reviewer", "ledger_transaction"
        ).order_by("-requested_at")
        status = self.request.GET.get("status", "")
        if status:
            qs = qs.filter(status=status)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_choices"] = WithdrawalStatus.choices
        context["current_status"] = self.request.GET.get("status", "")
        return context


class ManagerClaimActionView(RoleRequiredMixin, View):
    allowed_roles = MANAGER_ROLES

    def post(self, request, pk):
        claim = get_object_or_404(WithdrawalClaim, pk=pk)
        new_status = request.POST.get("status", "")
        reason = (request.POST.get("reason") or "").strip()
        payment_reference = (request.POST.get("payment_reference") or "").strip()
        try:
            services.review_withdrawal_claim(
                claim,
                new_status=new_status,
                reason=reason,
                payment_reference=payment_reference,
                actor=request.user,
                request=request,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("ambassadors:manager_claims")
        messages.success(request, f"Claim {claim.pk} updated to {new_status}.")
        return redirect("ambassadors:manager_claims")


class ManagerCertificateListView(RoleRequiredMixin, ListView):
    allowed_roles = MANAGER_ROLES
    template_name = "ambassadors/manager_certificates.html"
    context_object_name = "certificates"
    paginate_by = 25

    def get_queryset(self):
        return AmbassadorCertificate.objects.select_related("ambassador", "ambassador__user").order_by(
            "-issued_at"
        )
