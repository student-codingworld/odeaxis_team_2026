"""Student payment pages (instructions, QR, proof upload, history) and
the administrator verification portal (SUPER_ADMINISTRATOR +
ADMINISTRATOR)."""
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.views.generic import DetailView, ListView

from accounts.permissions import RoleRequiredMixin

from .forms import PaymentProofForm, PaymentRejectForm
from .models import Payment
from .services import (
    get_or_create_payment,
    reject_payment,
    start_payment_review,
    submit_payment_proof,
    verify_payment,
)

STUDENT_ROLES = ("STUDENT",)
REVIEWER_ROLES = ("SUPER_ADMINISTRATOR", "ADMINISTRATOR")


class MyPaymentsView(RoleRequiredMixin, ListView):
    """Payment history for the logged-in student."""

    allowed_roles = STUDENT_ROLES
    template_name = "payments/my_payments.html"
    context_object_name = "enrollments"

    def get_queryset(self):
        student = self.request.user.student_profile
        return (
            student.enrollments.filter(
                status__in=("ACTIVE", "COMPLETED")
            )
            .select_related("batch__program", "batch__campaign")
            .order_by("-enrollment_date")
        )


class MyPaymentDetailView(RoleRequiredMixin, View):
    """Payment detail + instructions/QR + proof upload for one enrollment.

    The payment record (with price snapshots) is created on first visit.
    Object ownership is enforced: other students' enrollments 404.
    """

    allowed_roles = STUDENT_ROLES

    def get_object(self):
        enrollment = get_object_or_404(
            self.request.user.student_profile.enrollments.select_related(
                "batch__program", "batch__campaign", "payment"
            ),
            pk=self.kwargs["pk"],
        )
        return enrollment

    def get(self, request, pk):
        enrollment = self.get_object()
        if enrollment.is_free or enrollment.payment_status == "NOT_REQUIRED":
            context = {
                "enrollment": enrollment,
                "payment": None,
                "proof_form": None,
                "not_required": True,
            }
            return render(request, "payments/my_payment_detail.html", context)
        try:
            payment = get_or_create_payment(enrollment, request=request)
        except ValueError as exc:
            messages.info(request, str(exc))
            return redirect("payments:my_payments")

        proof_form = None
        if payment.status in (
            Payment.Status.PENDING,
            Payment.Status.REJECTED,
            Payment.Status.FAILED,
        ):
            proof_form = PaymentProofForm()
        context = {
            "enrollment": enrollment,
            "payment": payment,
            "proof_form": proof_form,
            "not_required": False,
        }
        return render(request, "payments/my_payment_detail.html", context)

    def post(self, request, pk):
        enrollment = self.get_object()
        if enrollment.is_free or enrollment.payment_status == "NOT_REQUIRED":
            messages.info(request, "This enrollment is free - no payment is required.")
            return redirect("payments:my_payments")
        try:
            payment = get_or_create_payment(enrollment, request=request)
        except ValueError as exc:
            messages.info(request, str(exc))
            return redirect("payments:my_payments")
        form = PaymentProofForm(request.POST, request.FILES)
        if not form.is_valid():
            for error in form.errors.values():
                messages.error(request, " ".join(error))
            return redirect("payments:my_payment_detail", pk=pk)
        cleaned = form.cleaned_data
        try:
            submit_payment_proof(
                payment,
                transaction_id=cleaned["transaction_id"],
                payment_method=cleaned["payment_method"],
                payment_proof=cleaned["payment_proof"],
                payment_reference=cleaned.get("payment_reference", ""),
                amount_paid=cleaned.get("amount_paid"),
                actor=request.user,
                request=request,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("payments:my_payment_detail", pk=pk)
        messages.success(
            request,
            "Payment proof submitted. Our team will verify it manually.",
        )
        return redirect("payments:my_payment_detail", pk=pk)


class PaymentListView(RoleRequiredMixin, ListView):
    """Administrator payment list with search and status filter."""

    allowed_roles = REVIEWER_ROLES
    template_name = "payments/payment_list.html"
    context_object_name = "payments"
    paginate_by = 25

    def get_queryset(self):
        queryset = Payment.objects.select_related(
            "enrollment__student__user",
            "enrollment__batch__program",
            "verified_by",
        ).order_by("-created_at")
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(enrollment__student__full_name__icontains=query)
                | Q(enrollment__student__user__username__icontains=query)
                | Q(enrollment__enrollment_number__icontains=query)
                | Q(transaction_id__icontains=query)
            )
        status = self.request.GET.get("status", "")
        if status in dict(Payment.Status.choices):
            queryset = queryset.filter(status=status)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_choices"] = Payment.Status.choices
        context["current_filters"] = {
            "q": self.request.GET.get("q", ""),
            "status": self.request.GET.get("status", ""),
        }
        return context


class PaymentDetailView(RoleRequiredMixin, DetailView):
    """Administrator payment detail with verification actions."""

    allowed_roles = REVIEWER_ROLES
    template_name = "payments/payment_detail.html"
    context_object_name = "payment"

    def get_queryset(self):
        return Payment.objects.select_related(
            "enrollment__student__user",
            "enrollment__batch__program",
            "enrollment__batch__campaign",
            "verified_by",
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["reject_form"] = PaymentRejectForm()
        return context


class PaymentReviewActionView(RoleRequiredMixin, View):
    """POST-only: move SUBMITTED -> UNDER_REVIEW."""

    allowed_roles = REVIEWER_ROLES

    def post(self, request, pk):
        payment = get_object_or_404(Payment, pk=pk)
        try:
            start_payment_review(payment, actor=request.user, request=request)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Payment marked under review.")
        return redirect("payments:payment_detail", pk=pk)


class PaymentVerifyView(RoleRequiredMixin, View):
    """POST-only manual verification. Never called by proof uploads."""

    allowed_roles = REVIEWER_ROLES

    def post(self, request, pk):
        payment = get_object_or_404(Payment, pk=pk)
        try:
            verify_payment(payment, actor=request.user, request=request)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Payment verified.")
        return redirect("payments:payment_detail", pk=pk)


class PaymentRejectView(RoleRequiredMixin, View):
    """POST-only rejection with a required reason."""

    allowed_roles = REVIEWER_ROLES

    def post(self, request, pk):
        payment = get_object_or_404(Payment, pk=pk)
        form = PaymentRejectForm(request.POST)
        if not form.is_valid():
            for error in form.errors.values():
                messages.error(request, " ".join(error))
            return redirect("payments:payment_detail", pk=pk)
        try:
            reject_payment(
                payment,
                reason=form.cleaned_data["rejection_reason"],
                actor=request.user,
                request=request,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Payment rejected.")
        return redirect("payments:payment_detail", pk=pk)


class PaymentProofFileView(RoleRequiredMixin, View):
    """Protected payment-proof download.

    Owners see their own proof; administrators (reviewers) see any proof.
    Anonymous users are redirected, other students and non-reviewer staff
    receive 404 so payment ids are not enumerable from outside.
    """

    allowed_roles = STUDENT_ROLES + REVIEWER_ROLES

    def get(self, request, pk):
        from django.http import Http404

        from core.files import protected_file_response

        payment = get_object_or_404(
            Payment.objects.select_related("enrollment__student"),
            pk=pk,
        )
        if request.user.role == "STUDENT":
            if payment.enrollment.student.user_id != request.user.pk:
                raise Http404("Payment proof is not available.")
        return protected_file_response(payment.payment_proof)
