"""Content manager project portal (SUPER_ADMINISTRATOR +
ACADEMIC_CONTENT_MANAGER): templates, categories, lifecycle actions.
Administrator allocation/review (SUPER_ADMINISTRATOR + ADMINISTRATOR)
and the student project pages."""
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View
from django.views.generic import DetailView, ListView

from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from audit.services import log_audit
from programs.qualifications import Qualification

from .forms import (
    ProjectAllocationForm,
    ProjectCategoryForm,
    ProjectSubmissionForm,
    ProjectTemplateForm,
    RevisionRequestForm,
    SubmissionRejectForm,
    SubmissionReviewForm,
)
from .models import (
    OPEN_ALLOCATION_STATUSES,
    ContentStatus,
    ProjectAllocation,
    ProjectCategory,
    ProjectSubmission,
    ProjectTemplate,
)
from .services import (
    TRANSITIONS,
    activate_project,
    allocate_project,
    approve_project,
    approve_submission,
    archive_project,
    create_project_template,
    deactivate_project,
    eligible_project_pool,
    reject_project,
    reject_submission,
    request_revision,
    revert_project,
    start_submission_review,
    submit_project,
    submit_project_submission,
    suggest_allocation_difficulty,
    update_project_template,
)

CONTENT_MANAGERS = (
    User.Role.SUPER_ADMINISTRATOR,
    User.Role.ACADEMIC_CONTENT_MANAGER,
)
# Allocation + submission review: student operations roles (same as Phase 5).
REVIEWER_ROLES = (User.Role.SUPER_ADMINISTRATOR, User.Role.ADMINISTRATOR)
STUDENT_ROLE = (User.Role.STUDENT,)

ACTION_HANDLERS = {
    "submit": submit_project,
    "approve": approve_project,
    "reject": reject_project,
    "activate": activate_project,
    "deactivate": deactivate_project,
    "archive": archive_project,
    "revert": revert_project,
}


class ProjectListView(RoleRequiredMixin, ListView):
    allowed_roles = CONTENT_MANAGERS
    model = ProjectTemplate
    template_name = "projects/project_list.html"
    context_object_name = "projects"
    paginate_by = 20

    def get_queryset(self):
        queryset = ProjectTemplate.objects.select_related(
            "program", "branch", "category"
        )
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(title__icontains=query)
                | Q(project_code__icontains=query)
                | Q(description__icontains=query)
            )
        status = self.request.GET.get("status", "")
        if status in dict(ContentStatus.choices):
            queryset = queryset.filter(content_status=status)
        program = self.request.GET.get("program", "")
        if program.isdigit():
            queryset = queryset.filter(program_id=program)
        branch = self.request.GET.get("branch", "")
        if branch.isdigit():
            queryset = queryset.filter(branch_id=branch)
        qualification = self.request.GET.get("qualification", "")
        if qualification in Qualification.CODES:
            queryset = queryset.filter(
                applicable_qualifications__contains=[qualification]
            )
        difficulty = self.request.GET.get("difficulty", "")
        if difficulty in {"EASY", "MEDIUM", "HARD"}:
            queryset = queryset.filter(difficulty=difficulty)
        category = self.request.GET.get("category", "")
        if category.isdigit():
            queryset = queryset.filter(category_id=category)
        return queryset

    def get_context_data(self, **kwargs):
        from programs.models import Branch, Program

        context = super().get_context_data(**kwargs)
        context["status_choices"] = ContentStatus.choices
        context["qualification_choices"] = Qualification.CHOICES
        context["difficulty_choices"] = ProjectTemplate.Difficulty.choices
        context["program_choices"] = Program.objects.all().order_by("name")
        context["branch_choices"] = Branch.objects.all().order_by("name")
        context["category_choices"] = ProjectCategory.objects.filter(
            is_active=True
        ).order_by("name")
        context["current_filters"] = {
            key: self.request.GET.get(key, "")
            for key in ("q", "status", "program", "branch", "qualification", "difficulty", "category")
        }
        return context


class ProjectDetailView(RoleRequiredMixin, DetailView):
    allowed_roles = CONTENT_MANAGERS
    model = ProjectTemplate
    template_name = "projects/project_detail.html"
    context_object_name = "project"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        status = self.object.content_status
        context["allowed_actions"] = [
            action
            for action, (sources, _target, _audit) in TRANSITIONS.items()
            if status in sources
        ]
        context["qualification_labels"] = dict(Qualification.CHOICES)
        return context


class ProjectCreateView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS
    template_name = "projects/project_form.html"

    def get(self, request):
        return render(
            request, self.template_name, {"form": ProjectTemplateForm()}
        )

    def post(self, request):
        form = ProjectTemplateForm(request.POST, request.FILES)
        if form.is_valid():
            fields = {
                name: form.cleaned_data[name]
                for name in ProjectTemplateForm.Meta.fields
            }
            project = create_project_template(
                actor=request.user, request=request, **fields
            )
            messages.success(
                request, f"Project template {project.project_code} created."
            )
            return redirect("projects:detail", pk=project.pk)
        return render(request, self.template_name, {"form": form})


class ProjectUpdateView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS
    template_name = "projects/project_form.html"

    def get_object(self):
        return get_object_or_404(ProjectTemplate, pk=self.kwargs["pk"])

    def get(self, request, pk):
        project = self.get_object()
        return render(
            request,
            self.template_name,
            {"form": ProjectTemplateForm(instance=project), "project": project},
        )

    def post(self, request, pk):
        project = self.get_object()
        form = ProjectTemplateForm(request.POST, request.FILES, instance=project)
        if form.is_valid():
            fields = {
                name: form.cleaned_data[name]
                for name in ProjectTemplateForm.Meta.fields
            }
            update_project_template(
                project, actor=request.user, request=request, **fields
            )
            messages.success(request, "Project template updated.")
            return redirect("projects:detail", pk=project.pk)
        return render(
            request,
            self.template_name,
            {"form": form, "project": project},
        )


class ProjectActionView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS

    def post(self, request, pk, action):
        project = get_object_or_404(ProjectTemplate, pk=pk)
        handler = ACTION_HANDLERS.get(action)
        if handler is None:
            messages.error(request, "Unknown action.")
            return redirect("projects:detail", pk=pk)
        try:
            handler(
                project,
                actor=request.user,
                reason=(request.POST.get("reason") or "").strip(),
                request=request,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Project {action}d.")
        return redirect("projects:detail", pk=pk)


# --- Categories ---------------------------------------------------------------


class ProjectCategoryListView(RoleRequiredMixin, ListView):
    allowed_roles = CONTENT_MANAGERS
    model = ProjectCategory
    template_name = "projects/category_list.html"
    context_object_name = "categories"
    paginate_by = 50

    def get_queryset(self):
        return ProjectCategory.objects.all()


class ProjectCategoryCreateView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS
    template_name = "projects/category_form.html"

    def get(self, request):
        return render(
            request, self.template_name, {"form": ProjectCategoryForm()}
        )

    def post(self, request):
        form = ProjectCategoryForm(request.POST)
        if form.is_valid():
            category = form.save()
            log_audit(
                action="PROJECT_CATEGORY_CREATED",
                request=request,
                user=request.user,
                entity=category,
                description=f"Project category '{category.name}' created.",
            )
            messages.success(request, "Category created.")
            return redirect("projects:category_list")
        return render(request, self.template_name, {"form": form})


class ProjectCategoryUpdateView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS
    template_name = "projects/category_form.html"

    def get_object(self):
        return get_object_or_404(ProjectCategory, pk=self.kwargs["pk"])

    def get(self, request, pk):
        category = self.get_object()
        return render(
            request,
            self.template_name,
            {"form": ProjectCategoryForm(instance=category), "category": category},
        )

    def post(self, request, pk):
        category = self.get_object()
        form = ProjectCategoryForm(request.POST, instance=category)
        if form.is_valid():
            category = form.save()
            log_audit(
                action="PROJECT_CATEGORY_UPDATED",
                request=request,
                user=request.user,
                entity=category,
                description=f"Project category '{category.name}' updated.",
            )
            messages.success(request, "Category updated.")
            return redirect("projects:category_list")
        return render(
            request,
            self.template_name,
            {"form": form, "category": category},
        )


# --- Administrator allocation (REVIEWER_ROLES) -------------------------------


def _suggestion_map(enrollments):
    return {
        enrollment.pk: suggest_allocation_difficulty(enrollment.student)
        for enrollment in enrollments
    }


class ProjectAllocationListView(RoleRequiredMixin, ListView):
    allowed_roles = REVIEWER_ROLES
    model = ProjectAllocation
    template_name = "projects/allocation_list.html"
    context_object_name = "allocations"
    paginate_by = 25

    def get_queryset(self):
        queryset = ProjectAllocation.objects.select_related(
            "enrollment__student__user",
            "enrollment__batch__program",
            "project_template",
            "allocated_by",
        )
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(enrollment__student__full_name__icontains=query)
                | Q(enrollment__student__user__username__icontains=query)
                | Q(enrollment__enrollment_number__icontains=query)
                | Q(project_template__project_code__icontains=query)
            )
        status = self.request.GET.get("status", "")
        if status in dict(ProjectAllocation.Status.choices):
            queryset = queryset.filter(status=status)
        difficulty = self.request.GET.get("difficulty", "")
        if difficulty in dict(ProjectTemplate.Difficulty.choices):
            queryset = queryset.filter(selected_difficulty=difficulty)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_choices"] = ProjectAllocation.Status.choices
        context["difficulty_choices"] = ProjectTemplate.Difficulty.choices
        context["current_filters"] = {
            "q": self.request.GET.get("q", ""),
            "status": self.request.GET.get("status", ""),
            "difficulty": self.request.GET.get("difficulty", ""),
        }
        return context


class ProjectAllocationCreateView(RoleRequiredMixin, View):
    allowed_roles = REVIEWER_ROLES
    template_name = "projects/allocation_form.html"

    def _form_context(self, form):
        import json

        enrollments = list(form.fields["enrollment"].queryset[:500])
        return {
            "form": form,
            "suggestion_map_json": json.dumps(_suggestion_map(enrollments)),
            "difficulty_choices": ProjectTemplate.Difficulty.choices,
        }

    def get(self, request):
        form = ProjectAllocationForm()
        return render(request, self.template_name, self._form_context(form))

    def post(self, request):
        form = ProjectAllocationForm(request.POST)
        if form.is_valid():
            enrollment = form.cleaned_data["enrollment"]
            try:
                # Show the pool size so the "no match" error is actionable.
                pool_size = eligible_project_pool(
                    enrollment, form.cleaned_data["difficulty"]
                ).count()
                allocation = allocate_project(
                    enrollment,
                    difficulty=form.cleaned_data["difficulty"],
                    allocated_by=request.user,
                    start_date=form.cleaned_data.get("start_date"),
                    due_date=form.cleaned_data.get("due_date"),
                    special_instructions=form.cleaned_data.get(
                        "special_instructions", ""
                    ),
                    request=request,
                )
            except ValueError as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(
                    request,
                    f"Project {allocation.project_template.project_code} "
                    f"allocated to {enrollment.enrollment_number} "
                    f"(pool: {pool_size}).",
                )
                return redirect("projects:allocation_detail", pk=allocation.pk)
        return render(request, self.template_name, self._form_context(form))


class ProjectAllocationDetailView(RoleRequiredMixin, DetailView):
    allowed_roles = REVIEWER_ROLES
    model = ProjectAllocation
    template_name = "projects/allocation_detail.html"
    context_object_name = "allocation"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        allocation = self.object
        context["submissions"] = allocation.submissions.select_related(
            "reviewed_by"
        )
        context["qualification_labels"] = dict(Qualification.CHOICES)
        context["reviewable"] = allocation.submissions.filter(
            status__in=(
                ProjectSubmission.Status.SUBMITTED,
                ProjectSubmission.Status.RESUBMITTED,
            )
        ).order_by("-version_number")
        status = allocation.status
        context["can_submit"] = status in (
            ProjectAllocation.Status.ASSIGNED,
            ProjectAllocation.Status.REVISION_REQUESTED,
        )
        latest = allocation.submissions.order_by("-version_number").first()
        context["latest_submission"] = latest
        if latest and latest.status in (
            ProjectSubmission.Status.SUBMITTED,
            ProjectSubmission.Status.RESUBMITTED,
            ProjectSubmission.Status.UNDER_REVIEW,
        ):
            context["review_form"] = SubmissionReviewForm(
                maximum_marks=allocation.project_template.maximum_marks
            )
            context["revision_form"] = RevisionRequestForm()
            context["reject_form"] = SubmissionRejectForm()
        return context


class SubmissionReviewActionView(RoleRequiredMixin, View):
    allowed_roles = REVIEWER_ROLES

    def post(self, request, pk):
        submission = get_object_or_404(ProjectSubmission, pk=pk)
        try:
            start_submission_review(submission, actor=request.user, request=request)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Submission moved to under review.")
        return redirect("projects:allocation_detail", pk=submission.allocation_id)


class SubmissionApproveView(RoleRequiredMixin, View):
    allowed_roles = REVIEWER_ROLES

    def post(self, request, pk):
        submission = get_object_or_404(ProjectSubmission, pk=pk)
        maximum = submission.allocation.project_template.maximum_marks
        form = SubmissionReviewForm(request.POST, maximum_marks=maximum)
        if form.is_valid():
            try:
                approve_submission(
                    submission,
                    actor=request.user,
                    marks=form.cleaned_data.get("marks_awarded"),
                    feedback=form.cleaned_data.get("reviewer_feedback", ""),
                    request=request,
                )
            except ValueError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, "Submission approved.")
        else:
            messages.error(request, "Invalid marks or feedback.")
        return redirect("projects:allocation_detail", pk=submission.allocation_id)


class SubmissionRevisionView(RoleRequiredMixin, View):
    allowed_roles = REVIEWER_ROLES

    def post(self, request, pk):
        submission = get_object_or_404(ProjectSubmission, pk=pk)
        form = RevisionRequestForm(request.POST)
        if form.is_valid():
            try:
                request_revision(
                    submission,
                    actor=request.user,
                    feedback=form.cleaned_data["feedback"],
                    revision_deadline=form.cleaned_data["revision_deadline"],
                    request=request,
                )
            except ValueError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, "Revision requested.")
        else:
            messages.error(request, "Feedback and a future deadline are required.")
        return redirect("projects:allocation_detail", pk=submission.allocation_id)


class SubmissionRejectView(RoleRequiredMixin, View):
    allowed_roles = REVIEWER_ROLES

    def post(self, request, pk):
        submission = get_object_or_404(ProjectSubmission, pk=pk)
        form = SubmissionRejectForm(request.POST)
        if form.is_valid():
            try:
                reject_submission(
                    submission,
                    actor=request.user,
                    feedback=form.cleaned_data["feedback"],
                    request=request,
                )
            except ValueError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, "Submission rejected.")
        else:
            messages.error(request, "A rejection reason is required.")
        return redirect("projects:allocation_detail", pk=submission.allocation_id)


# --- Student project pages ----------------------------------------------------


class MyProjectListView(RoleRequiredMixin, ListView):
    allowed_roles = STUDENT_ROLE
    template_name = "projects/my_projects.html"
    context_object_name = "allocations"
    paginate_by = 20

    def get_queryset(self):
        profile = getattr(self.request.user, "student_profile", None)
        if profile is None:
            return ProjectAllocation.objects.none()
        return (
            ProjectAllocation.objects.filter(enrollment__student=profile)
            .select_related(
                "project_template",
                "enrollment__batch__program",
            )
            .order_by("-allocation_date")
        )


class MyProjectSubmitView(RoleRequiredMixin, View):
    allowed_roles = STUDENT_ROLE

    def get_allocation(self):
        from students.models import StudentProfile

        profile = get_object_or_404(StudentProfile, user=self.request.user)
        return get_object_or_404(
            ProjectAllocation, pk=self.kwargs["pk"], enrollment__student=profile
        )

    def post(self, request, pk):
        allocation = self.get_allocation()
        if allocation.status not in (
            ProjectAllocation.Status.ASSIGNED,
            ProjectAllocation.Status.REVISION_REQUESTED,
        ):
            messages.error(request, "This project is not accepting submissions.")
            return redirect("projects:my_project_detail", pk=pk)
        form = ProjectSubmissionForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                submission = submit_project_submission(
                    allocation,
                    submission_file=form.cleaned_data["submission_file"],
                    source_code_link=form.cleaned_data.get("source_code_link", ""),
                    live_project_link=form.cleaned_data.get("live_project_link", ""),
                    student_notes=form.cleaned_data.get("student_notes", ""),
                    request=request,
                )
            except ValueError as exc:
                form.add_error(None, str(exc))
            else:
                late_note = " (marked late)" if submission.is_late else ""
                messages.success(
                    request,
                    f"Submission v{submission.version_number} received{late_note}.",
                )
                return redirect("projects:my_project_detail", pk=pk)
        return render(
            request,
            "projects/my_project_detail.html",
            self._context(allocation, form),
        )

    def _context(self, allocation, form):
        return {
            "allocation": allocation,
            "template": allocation.project_template,
            "submissions": allocation.submissions.order_by("-version_number"),
            "form": form,
            "can_submit": allocation.status
            in (
                ProjectAllocation.Status.ASSIGNED,
                ProjectAllocation.Status.REVISION_REQUESTED,
            ),
        }


class MyProjectDetailView(RoleRequiredMixin, View):
    allowed_roles = STUDENT_ROLE
    template_name = "projects/my_project_detail.html"

    def get_allocation(self):
        from students.models import StudentProfile

        profile = get_object_or_404(StudentProfile, user=self.request.user)
        return get_object_or_404(
            ProjectAllocation, pk=self.kwargs["pk"], enrollment__student=profile
        )

    def get(self, request, pk):
        allocation = self.get_allocation()
        return render(
            request, self.template_name, self._context(allocation, ProjectSubmissionForm())
        )

    def _context(self, allocation, form):
        return {
            "allocation": allocation,
            "template": allocation.project_template,
            "submissions": allocation.submissions.order_by("-version_number"),
            "form": form,
            "can_submit": allocation.status
            in (
                ProjectAllocation.Status.ASSIGNED,
                ProjectAllocation.Status.REVISION_REQUESTED,
            ),
        }


class SubmissionFileView(RoleRequiredMixin, View):
    """Protected submission download: owner student or reviewers."""

    allowed_roles = STUDENT_ROLE + REVIEWER_ROLES

    def get(self, request, pk):
        from django.http import Http404

        from core.files import protected_file_response

        submission = get_object_or_404(
            ProjectSubmission.objects.select_related(
                "allocation__enrollment__student"
            ),
            pk=pk,
        )
        if request.user.role == User.Role.STUDENT:
            if (
                submission.allocation.enrollment.student.user_id
                != request.user.pk
            ):
                raise Http404("Submission file is not available.")
        return protected_file_response(submission.submission_file)


class SupportingFileView(RoleRequiredMixin, View):
    """Project supporting file: content managers or reviewers."""

    allowed_roles = CONTENT_MANAGERS + REVIEWER_ROLES

    def get(self, request, pk):
        from core.files import protected_file_response

        project = get_object_or_404(ProjectTemplate, pk=pk)
        return protected_file_response(project.supporting_file)
