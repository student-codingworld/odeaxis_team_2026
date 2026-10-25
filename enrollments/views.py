"""Enrollments views: student application pages and administrator review."""
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.views.generic import DetailView, ListView

from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from campaigns.models import InternshipBatch
from students.models import StudentProfile

from .forms import ApplicationForm, ApplicationRejectForm, ApplicationWaitlistForm
from .models import Enrollment, InternshipApplication
from .services import (
    approve_application,
    reject_application,
    start_review,
    submit_application,
    waitlist_application,
    withdraw_application,
)

STUDENT_ROLE = (User.Role.STUDENT,)
REVIEWER_ROLES = (User.Role.SUPER_ADMINISTRATOR, User.Role.ADMINISTRATOR)


def _own_profile(request) -> StudentProfile:
    return get_object_or_404(StudentProfile, user=request.user)


class ApplyView(RoleRequiredMixin, View):
    """Students apply to a batch with a statement + optional document."""

    allowed_roles = STUDENT_ROLE
    template_name = "enrollments/apply.html"

    def get_batch(self):
        return get_object_or_404(
            InternshipBatch.objects.select_related(
                "campaign", "program"
            ),
            pk=self.kwargs["pk"],
        )

    def get(self, request, pk):
        batch = self.get_batch()
        _own_profile(request)
        return render(
            request,
            self.template_name,
            {"batch": batch, "form": ApplicationForm()},
        )

    def post(self, request, pk):
        batch = self.get_batch()
        profile = _own_profile(request)
        form = ApplicationForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                application = submit_application(
                    student=profile,
                    batch=batch,
                    statement=form.cleaned_data["statement"],
                    supporting_document=form.cleaned_data.get("supporting_document"),
                    request=request,
                )
            except ValueError as exc:
                form.add_error(None, str(exc))
            else:
                if application.status == InternshipApplication.Status.WAITLISTED:
                    messages.warning(
                        request,
                        "The batch is full - your application was added to "
                        "the waitlist.",
                    )
                else:
                    messages.success(
                        request,
                        f"Application {application.application_number} "
                        "submitted.",
                    )
                return redirect("enrollments:my_applications")
        return render(request, self.template_name, {"batch": batch, "form": form})


class MyApplicationsView(RoleRequiredMixin, ListView):
    allowed_roles = STUDENT_ROLE
    template_name = "enrollments/my_applications.html"
    context_object_name = "applications"
    paginate_by = 20

    def get_queryset(self):
        return (
            InternshipApplication.objects.filter(
                student__user=self.request.user
            )
            .select_related("batch__campaign", "batch__program", "student__user")
        )


class WithdrawApplicationView(RoleRequiredMixin, View):
    allowed_roles = STUDENT_ROLE

    def post(self, request, pk):
        profile = _own_profile(request)
        application = get_object_or_404(
            InternshipApplication, pk=pk, student=profile
        )
        try:
            withdraw_application(application, actor=request.user, request=request)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Application withdrawn.")
        return redirect("enrollments:my_applications")


class MyEnrollmentsView(RoleRequiredMixin, ListView):
    allowed_roles = STUDENT_ROLE
    template_name = "enrollments/my_enrollments.html"
    context_object_name = "enrollments"
    paginate_by = 20

    def get_queryset(self):
        profile = getattr(self.request.user, "student_profile", None)
        if profile is None:
            return Enrollment.objects.none()
        return profile.enrollments.select_related(
            "batch__campaign", "batch__program", "offer"
        )


# --- Administrator review ---------------------------------------------------


class ApplicationListView(RoleRequiredMixin, ListView):
    allowed_roles = REVIEWER_ROLES
    model = InternshipApplication
    template_name = "enrollments/admin_list.html"
    context_object_name = "applications"
    paginate_by = 25

    def get_queryset(self):
        queryset = InternshipApplication.objects.select_related(
            "student__user", "batch__campaign", "reviewed_by"
        )
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(student__full_name__icontains=query)
                | Q(student__user__username__icontains=query)
                | Q(student__user__email__icontains=query)
                | Q(application_number__icontains=query)
            )
        status = self.request.GET.get("status", "")
        if status in dict(InternshipApplication.Status.choices):
            queryset = queryset.filter(status=status)
        batch = self.request.GET.get("batch", "")
        if batch.isdigit():
            queryset = queryset.filter(batch_id=batch)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from campaigns.models import InternshipBatch

        context["status_choices"] = InternshipApplication.Status.choices
        context["batch_choices"] = InternshipBatch.objects.select_related(
            "campaign"
        ).order_by("start_date")
        context["current_filters"] = {
            "q": self.request.GET.get("q", ""),
            "status": self.request.GET.get("status", ""),
            "batch": self.request.GET.get("batch", ""),
        }
        return context


class ApplicationDetailView(RoleRequiredMixin, DetailView):
    allowed_roles = REVIEWER_ROLES
    model = InternshipApplication
    template_name = "enrollments/admin_detail.html"
    context_object_name = "application"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["reject_form"] = ApplicationRejectForm()
        context["waitlist_form"] = ApplicationWaitlistForm()
        status = self.object.status
        context["can_review"] = status in (
            InternshipApplication.Status.SUBMITTED,
            InternshipApplication.Status.WAITLISTED,
        )
        context["can_decide"] = status in (
            InternshipApplication.Status.SUBMITTED,
            InternshipApplication.Status.UNDER_REVIEW,
            InternshipApplication.Status.WAITLISTED,
        )
        context["can_waitlist"] = status in (
            InternshipApplication.Status.SUBMITTED,
            InternshipApplication.Status.UNDER_REVIEW,
        )
        return context


class _ApplicationActionMixin:
    def get_application(self):
        return get_object_or_404(
            InternshipApplication.objects.select_related(
                "student__user", "batch__campaign"
            ),
            pk=self.kwargs["pk"],
        )

    def redirect_back(self, pk):
        return redirect("enrollments:admin_detail", pk=pk)


class ApplicationReviewActionView(RoleRequiredMixin, _ApplicationActionMixin, View):
    allowed_roles = REVIEWER_ROLES

    def post(self, request, pk):
        application = self.get_application()
        try:
            start_review(application, actor=request.user, request=request)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Application moved to under review.")
        return self.redirect_back(pk)


class ApplicationApproveView(RoleRequiredMixin, _ApplicationActionMixin, View):
    allowed_roles = REVIEWER_ROLES

    def post(self, request, pk):
        application = self.get_application()
        try:
            enrollment = approve_application(
                application, actor=request.user, request=request
            )
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(
                request,
                f"Approved - enrollment {enrollment.enrollment_number} "
                "confirmed.",
            )
        return self.redirect_back(pk)


class ApplicationRejectActionView(RoleRequiredMixin, _ApplicationActionMixin, View):
    allowed_roles = REVIEWER_ROLES

    def post(self, request, pk):
        application = self.get_application()
        form = ApplicationRejectForm(request.POST)
        if form.is_valid():
            try:
                reject_application(
                    application,
                    actor=request.user,
                    reason=form.cleaned_data["reason"],
                    request=request,
                )
            except ValueError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, "Application rejected.")
        else:
            messages.error(request, "A reason is required to reject.")
        return self.redirect_back(pk)


class ApplicationWaitlistActionView(RoleRequiredMixin, _ApplicationActionMixin, View):
    allowed_roles = REVIEWER_ROLES

    def post(self, request, pk):
        application = self.get_application()
        form = ApplicationWaitlistForm(request.POST)
        reason = form.cleaned_data.get("reason", "") if form.is_valid() else ""
        try:
            waitlist_application(
                application, actor=request.user, reason=reason, request=request
            )
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Application waitlisted.")
        return self.redirect_back(pk)


class ApplicationDocumentView(RoleRequiredMixin, View):
    """Protected application document: owner student or reviewers."""

    allowed_roles = STUDENT_ROLE + REVIEWER_ROLES

    def get(self, request, pk):
        from django.http import Http404

        from core.files import protected_file_response

        application = get_object_or_404(InternshipApplication, pk=pk)
        if request.user.role == User.Role.STUDENT:
            if application.student.user_id != request.user.pk:
                raise Http404("Document is not available.")
        return protected_file_response(application.supporting_document)
