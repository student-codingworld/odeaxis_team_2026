"""Students views: public registration, student profile, admin review."""
from django.contrib import messages
from django.contrib.auth import login
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.views.generic import CreateView, DetailView, ListView

from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from accounts.services import role_dashboard_url

from .forms import StudentProfileEditForm, StudentRegistrationForm
from .models import StudentProfile
from .services import (
    activate_student,
    reject_student,
    register_student,
    reinstate_student,
    suspend_student,
)

ADMIN_ROLES = (User.Role.SUPER_ADMINISTRATOR, User.Role.ADMINISTRATOR)


class StudentRegisterView(CreateView):
    """Public student registration -> PENDING profile."""

    form_class = StudentRegistrationForm
    template_name = "students/register.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect(role_dashboard_url(request.user.role))
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            user, profile = register_student(
                username=data["username"],
                email=data["email"],
                password=data["password1"],
                full_name=data["full_name"],
                phone_number=data.get("phone_number", ""),
                current_course_or_qualification=data["current_course_or_qualification"],
                other_course_name=data.get("other_course_name", ""),
                college_name=data.get("college_name", ""),
                college_address=data.get("college_address", ""),
                academic_year=data.get("academic_year", ""),
                semester=data.get("semester", ""),
                branch=data.get("branch"),
                request=self.request,
            )
        except ValueError as exc:
            form.add_error("email", str(exc))
            return self.form_invalid(form)

        referral_code = (data.get("referral_code") or "").strip()
        if referral_code:
            try:
                from ambassadors.services import record_referral

                record_referral(
                    referral_code=referral_code,
                    student_profile=profile,
                    request=self.request,
                )
            except ValueError as exc:
                # Registration must not fail because of a bad referral code;
                # the form already validated the common cases.
                messages.warning(self.request, f"Referral code not applied: {exc}")

        login(self.request, user, backend="accounts.backends.AccountStatusBackend")
        messages.success(
            self.request,
            "Registration received! Your account is pending administrator "
            "activation - you will receive an email once it is reviewed.",
        )
        return redirect("accounts:student_dashboard")


class MyProfileView(RoleRequiredMixin, View):
    """Students may only ever see and edit their own profile."""

    allowed_roles = (User.Role.STUDENT,)
    template_name = "students/my_profile.html"

    def get(self, request):
        profile = get_object_or_404(
            StudentProfile, user=request.user
        )
        form = StudentProfileEditForm(instance=profile)
        return render(
            request, self.template_name, {"profile": profile, "form": form}
        )

    def post(self, request):
        profile = get_object_or_404(StudentProfile, user=request.user)
        form = StudentProfileEditForm(
            request.POST, request.FILES, instance=profile
        )
        if form.is_valid():
            form.save()
            messages.success(request, "Profile updated.")
            return redirect("students:my_profile")
        return render(request, self.template_name, {"profile": profile, "form": form})


class StudentAdminListView(RoleRequiredMixin, ListView):
    allowed_roles = ADMIN_ROLES
    model = StudentProfile
    template_name = "students/admin_list.html"
    context_object_name = "profiles"
    paginate_by = 25

    def get_queryset(self):
        queryset = StudentProfile.objects.select_related("user", "branch").order_by(
            "-created_at"
        )
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(full_name__icontains=query)
                | Q(user__username__icontains=query)
                | Q(user__email__icontains=query)
                | Q(enrollment_number__icontains=query)
            )
        status = self.request.GET.get("status", "")
        if status in dict(StudentProfile.Status.choices):
            queryset = queryset.filter(status=status)
        qualification = self.request.GET.get("qualification", "")
        if qualification in dict(StudentProfile.CourseQualification.choices):
            queryset = queryset.filter(
                current_course_or_qualification=qualification
            )
        branch = self.request.GET.get("branch", "")
        if branch.isdigit():
            queryset = queryset.filter(branch_id=branch)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from programs.models import Branch

        context["status_choices"] = StudentProfile.Status.choices
        context["qualification_choices"] = StudentProfile.CourseQualification.choices
        context["branch_choices"] = Branch.objects.all().order_by("name")
        context["current_filters"] = {
            "q": self.request.GET.get("q", ""),
            "status": self.request.GET.get("status", ""),
            "qualification": self.request.GET.get("qualification", ""),
            "branch": self.request.GET.get("branch", ""),
        }
        return context


class StudentAdminDetailView(RoleRequiredMixin, DetailView):
    allowed_roles = ADMIN_ROLES
    model = StudentProfile
    template_name = "students/admin_detail.html"
    context_object_name = "profile"


class _StudentActionMixin:
    profile = None

    def get_profile(self):
        return get_object_or_404(StudentProfile, pk=self.kwargs["pk"])


class StudentActivateView(RoleRequiredMixin, _StudentActionMixin, View):
    allowed_roles = ADMIN_ROLES

    def post(self, request, pk):
        profile = self.get_profile()
        try:
            activate_student(profile, actor=request.user, request=request)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(
                request, f"'{profile.full_name}' activated and enrolled."
            )
        return redirect("students:admin_detail", pk=pk)


class StudentRejectView(RoleRequiredMixin, _StudentActionMixin, View):
    allowed_roles = ADMIN_ROLES

    def post(self, request, pk):
        profile = self.get_profile()
        reason = request.POST.get("reason", "").strip()
        reject_student(profile, actor=request.user, reason=reason, request=request)
        messages.success(request, f"'{profile.full_name}' registration rejected.")
        return redirect("students:admin_detail", pk=pk)


class StudentSuspendView(RoleRequiredMixin, _StudentActionMixin, View):
    allowed_roles = ADMIN_ROLES

    def post(self, request, pk):
        profile = self.get_profile()
        reason = request.POST.get("reason", "").strip()
        suspend_student(profile, actor=request.user, reason=reason, request=request)
        messages.success(request, f"'{profile.full_name}' suspended.")
        return redirect("students:admin_detail", pk=pk)


class StudentReinstateView(RoleRequiredMixin, _StudentActionMixin, View):
    allowed_roles = ADMIN_ROLES

    def post(self, request, pk):
        profile = self.get_profile()
        reinstate_student(profile, actor=request.user, request=request)
        messages.success(request, f"'{profile.full_name}' reinstated to active.")
        return redirect("students:admin_detail", pk=pk)
