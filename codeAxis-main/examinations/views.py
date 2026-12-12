"""Content manager question/examination portal plus administrator
assignment/monitoring and the student examination flow (spec 12)."""
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View
from django.views.generic import DetailView, ListView, TemplateView

from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from audit.services import log_audit
from programs.models import Branch, Program
from programs.qualifications import Difficulty, Qualification
from projects.models import ContentStatus

from .forms import (
    ExaminationAssignmentForm,
    ExaminationTemplateForm,
    ExamAnswerForm,
    QuestionCSVImportForm,
    QuestionCategoryForm,
    QuestionForm,
    QuestionOptionFormSet,
)
from .models import (
    ExaminationAssignment,
    ExaminationTemplate,
    ExamAttempt,
    QuestionBank,
    QuestionCategory,
)
from .services import (
    TRANSITIONS,
    activate_question,
    approve_question,
    archive_question,
    attempt_result_context,
    content_coverage_rows,
    create_examination_assignment,
    deactivate_question,
    examination_template_count,
    import_questions_from_csv,
    reject_question,
    remaining_attempts,
    revert_question,
    save_answer,
    start_exam_attempt,
    submit_attempt,
    submit_question,
    suggest_exam_difficulty,
    transition_question,
)

CONTENT_MANAGERS = (
    User.Role.SUPER_ADMINISTRATOR,
    User.Role.ACADEMIC_CONTENT_MANAGER,
)
# Exam assignment + monitoring: student operations roles.
REVIEWER_ROLES = (User.Role.SUPER_ADMINISTRATOR, User.Role.ADMINISTRATOR)
STUDENT_ROLE = (User.Role.STUDENT,)

ACTION_HANDLERS = {
    "submit": submit_question,
    "approve": approve_question,
    "reject": reject_question,
    "activate": activate_question,
    "deactivate": deactivate_question,
    "archive": archive_question,
    "revert": revert_question,
}


class QuestionListView(RoleRequiredMixin, ListView):
    allowed_roles = CONTENT_MANAGERS
    model = QuestionBank
    template_name = "examinations/question_list.html"
    context_object_name = "questions"
    paginate_by = 25

    def get_queryset(self):
        queryset = QuestionBank.objects.select_related(
            "program", "branch", "category"
        )
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(question_text__icontains=query)
                | Q(explanation__icontains=query)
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
        context = super().get_context_data(**kwargs)
        context["status_choices"] = ContentStatus.choices
        context["qualification_choices"] = Qualification.CHOICES
        context["difficulty_choices"] = (("EASY", "Easy"), ("MEDIUM", "Medium"), ("HARD", "Hard"))
        context["program_choices"] = Program.objects.all().order_by("name")
        context["branch_choices"] = Branch.objects.all().order_by("name")
        context["category_choices"] = QuestionCategory.objects.filter(
            is_active=True
        ).order_by("name")
        context["current_filters"] = {
            key: self.request.GET.get(key, "")
            for key in (
                "q",
                "status",
                "program",
                "branch",
                "qualification",
                "difficulty",
                "category",
            )
        }
        return context


def _render_question_form(request, form, formset, question=None):
    return render(
        request,
        "examinations/question_form.html",
        {
            "form": form,
            "formset": formset,
            "question": question,
            "import_form": QuestionCSVImportForm(),
        },
    )


class QuestionCreateView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS

    def get(self, request):
        form = QuestionForm()
        formset = QuestionOptionFormSet()
        return _render_question_form(request, form, formset)

    def post(self, request):
        form = QuestionForm(request.POST)
        if form.is_valid():
            question = form.save(commit=False)
            question.created_by = request.user
            formset = QuestionOptionFormSet(request.POST, instance=question)
            if formset.is_valid():
                question.save()
                formset.save()
                log_audit(
                    action="QUESTION_CREATED",
                    request=request,
                    user=request.user,
                    entity=question,
                    description=f"Question #{question.pk} created.",
                    new_value={
                        "program": question.program.program_code,
                        "branch": question.branch.code,
                        "difficulty": question.difficulty,
                        "qualifications": question.applicable_qualifications,
                    },
                )
                messages.success(request, "Question created.")
                return redirect("examinations:detail", pk=question.pk)
        else:
            formset = QuestionOptionFormSet()
        return _render_question_form(request, form, formset)


class QuestionUpdateView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS

    def get_object(self):
        return get_object_or_404(QuestionBank, pk=self.kwargs["pk"])

    def get(self, request, pk):
        question = self.get_object()
        form = QuestionForm(instance=question)
        formset = QuestionOptionFormSet(instance=question)
        return _render_question_form(request, form, formset, question)

    def post(self, request, pk):
        question = self.get_object()
        form = QuestionForm(request.POST, instance=question)
        if form.is_valid():
            question = form.save(commit=False)
            formset = QuestionOptionFormSet(request.POST, instance=question)
            if formset.is_valid():
                question.save()
                formset.save()
                log_audit(
                    action="QUESTION_UPDATED",
                    request=request,
                    user=request.user,
                    entity=question,
                    description=f"Question #{question.pk} updated.",
                )
                messages.success(request, "Question updated.")
                return redirect("examinations:detail", pk=question.pk)
        else:
            formset = QuestionOptionFormSet(request.POST, instance=question)
        return _render_question_form(request, form, formset, question)


class QuestionDetailView(RoleRequiredMixin, DetailView):
    """Content-manager preview - the only place correct answers are shown."""

    allowed_roles = CONTENT_MANAGERS
    model = QuestionBank
    template_name = "examinations/question_detail.html"
    context_object_name = "question"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        status = self.object.content_status
        context["options"] = self.object.options.all()
        context["allowed_actions"] = [
            action
            for action, (sources, _target, _audit) in TRANSITIONS.items()
            if status in sources
        ]
        context["qualification_labels"] = dict(Qualification.CHOICES)
        return context


class QuestionActionView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS

    def post(self, request, pk, action):
        question = get_object_or_404(QuestionBank, pk=pk)
        handler = ACTION_HANDLERS.get(action)
        if handler is None:
            messages.error(request, "Unknown action.")
            return redirect("examinations:detail", pk=pk)
        try:
            handler(
                question,
                actor=request.user,
                reason=(request.POST.get("reason") or "").strip(),
                request=request,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Question {action}d.")
        return redirect("examinations:detail", pk=pk)


class QuestionImportView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS
    template_name = "examinations/question_import.html"

    def get(self, request):
        return render(
            request, self.template_name, {"form": QuestionCSVImportForm()}
        )

    def post(self, request):
        form = QuestionCSVImportForm(request.POST, request.FILES)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form})
        result = import_questions_from_csv(
            form.cleaned_data["file"], actor=request.user, request=request
        )
        if result.errors:
            return render(
                request,
                self.template_name,
                {"form": form, "errors": result.errors},
            )
        messages.success(
            request, f"Imported {result.created} question(s) as drafts."
        )
        return redirect("examinations:list")


# --- Question categories ------------------------------------------------------


class QuestionCategoryListView(RoleRequiredMixin, ListView):
    allowed_roles = CONTENT_MANAGERS
    model = QuestionCategory
    template_name = "examinations/question_category_list.html"
    context_object_name = "categories"
    paginate_by = 50

    def get_queryset(self):
        queryset = QuestionCategory.objects.all()
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(name__icontains=query) | Q(description__icontains=query)
            )
        return queryset


class QuestionCategoryCreateView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS
    template_name = "examinations/question_category_form.html"

    def get(self, request):
        return render(
            request, self.template_name, {"form": QuestionCategoryForm()}
        )

    def post(self, request):
        form = QuestionCategoryForm(request.POST)
        if form.is_valid():
            category = form.save()
            log_audit(
                action="QUESTION_CATEGORY_CREATED",
                request=request,
                user=request.user,
                entity=category,
                description=f"Question category '{category.name}' created.",
            )
            messages.success(request, "Category created.")
            return redirect("examinations:category_list")
        return render(request, self.template_name, {"form": form})


class QuestionCategoryUpdateView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS
    template_name = "examinations/question_category_form.html"

    def get_object(self):
        return get_object_or_404(QuestionCategory, pk=self.kwargs["pk"])

    def get(self, request, pk):
        category = self.get_object()
        return render(
            request,
            self.template_name,
            {"form": QuestionCategoryForm(instance=category), "category": category},
        )

    def post(self, request, pk):
        category = self.get_object()
        form = QuestionCategoryForm(request.POST, instance=category)
        if form.is_valid():
            category = form.save()
            log_audit(
                action="QUESTION_CATEGORY_UPDATED",
                request=request,
                user=request.user,
                entity=category,
                description=f"Question category '{category.name}' updated.",
            )
            messages.success(request, "Category updated.")
            return redirect("examinations:category_list")
        return render(
            request,
            self.template_name,
            {"form": form, "category": category},
        )


# --- Examination templates ----------------------------------------------------


class ExaminationTemplateListView(RoleRequiredMixin, ListView):
    allowed_roles = CONTENT_MANAGERS
    model = ExaminationTemplate
    template_name = "examinations/exam_template_list.html"
    context_object_name = "templates"
    paginate_by = 20

    def get_queryset(self):
        queryset = ExaminationTemplate.objects.select_related(
            "program", "branch", "question_category"
        )
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(title__icontains=query)
                | Q(program__name__icontains=query)
                | Q(program__program_code__icontains=query)
            )
        program = self.request.GET.get("program", "")
        if program.isdigit():
            queryset = queryset.filter(program_id=program)
        branch = self.request.GET.get("branch", "")
        if branch.isdigit():
            queryset = queryset.filter(branch_id=branch)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["program_choices"] = Program.objects.all().order_by("name")
        context["branch_choices"] = Branch.objects.all().order_by("name")
        context["current_filters"] = {
            "q": self.request.GET.get("q", ""),
            "program": self.request.GET.get("program", ""),
            "branch": self.request.GET.get("branch", ""),
        }
        return context


class ExaminationTemplateCreateView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS
    template_name = "examinations/exam_template_form.html"

    def get(self, request):
        return render(
            request, self.template_name, {"form": ExaminationTemplateForm()}
        )

    def post(self, request):
        form = ExaminationTemplateForm(request.POST)
        if form.is_valid():
            template = form.save(commit=False)
            template.clean()
            template.save()
            log_audit(
                action="EXAM_TEMPLATE_CREATED",
                request=request,
                user=request.user,
                entity=template,
                description=(
                    f"Examination template '{template.title}' created "
                    f"({'Active' if template.is_active else 'Inactive'})."
                ),
            )
            messages.success(request, "Examination template created.")
            return redirect("examinations:template_list")
        return render(request, self.template_name, {"form": form})


class ExaminationTemplateUpdateView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS
    template_name = "examinations/exam_template_form.html"

    def get_object(self):
        return get_object_or_404(ExaminationTemplate, pk=self.kwargs["pk"])

    def get(self, request, pk):
        template = self.get_object()
        return render(
            request,
            self.template_name,
            {"form": ExaminationTemplateForm(instance=template), "template": template},
        )

    def post(self, request, pk):
        template_obj = self.get_object()
        form = ExaminationTemplateForm(request.POST, instance=template_obj)
        if form.is_valid():
            template_obj = form.save(commit=False)
            template_obj.clean()
            template_obj.save()
            log_audit(
                action="EXAM_TEMPLATE_UPDATED",
                request=request,
                user=request.user,
                entity=template_obj,
                description=f"Examination template '{template_obj.title}' updated.",
            )
            messages.success(request, "Examination template updated.")
            return redirect("examinations:template_list")
        return render(
            request,
            self.template_name,
            {"form": form, "template": template_obj},
        )


# --- Coverage report ----------------------------------------------------------


class ContentCoverageView(RoleRequiredMixin, TemplateView):
    allowed_roles = CONTENT_MANAGERS
    template_name = "examinations/coverage.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["coverage_rows"] = content_coverage_rows()
        context["active_template_count"] = examination_template_count()
        context["qualification_choices"] = Qualification.CHOICES
        return context


# --- Administrator assignment + monitoring (REVIEWER_ROLES) ------------------


def _suggestion_map(enrollments):
    return {
        enrollment.pk: suggest_exam_difficulty(enrollment.student)
        for enrollment in enrollments
    }


class AssignmentListView(RoleRequiredMixin, ListView):
    allowed_roles = REVIEWER_ROLES
    model = ExaminationAssignment
    template_name = "examinations/assignment_list.html"
    context_object_name = "assignments"
    paginate_by = 25

    def get_queryset(self):
        queryset = ExaminationAssignment.objects.select_related(
            "enrollment__student__user",
            "enrollment__batch__program",
            "template",
            "assigned_by",
        )
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(enrollment__student__full_name__icontains=query)
                | Q(enrollment__student__user__username__icontains=query)
                | Q(enrollment__enrollment_number__icontains=query)
                | Q(template__title__icontains=query)
            )
        status = self.request.GET.get("status", "")
        if status in dict(ExaminationAssignment.Status.choices):
            queryset = queryset.filter(status=status)
        difficulty = self.request.GET.get("difficulty", "")
        if difficulty in Difficulty.CODES:
            queryset = queryset.filter(selected_difficulty=difficulty)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_choices"] = ExaminationAssignment.Status.choices
        context["difficulty_choices"] = Difficulty.CHOICES
        context["current_filters"] = {
            "q": self.request.GET.get("q", ""),
            "status": self.request.GET.get("status", ""),
            "difficulty": self.request.GET.get("difficulty", ""),
        }
        return context


class AssignmentCreateView(RoleRequiredMixin, View):
    allowed_roles = REVIEWER_ROLES
    template_name = "examinations/assignment_form.html"

    def _form_context(self, form):
        import json

        enrollments = list(form.fields["enrollment"].queryset[:500])
        return {
            "form": form,
            "suggestion_map_json": json.dumps(_suggestion_map(enrollments)),
        }

    def get(self, request):
        return render(
            request,
            self.template_name,
            self._form_context(ExaminationAssignmentForm()),
        )

    def post(self, request):
        form = ExaminationAssignmentForm(request.POST)
        if form.is_valid():
            enrollment = form.cleaned_data["enrollment"]
            template = form.cleaned_data["template"]
            try:
                assignment = create_examination_assignment(
                    enrollment,
                    template,
                    difficulty=form.cleaned_data["difficulty"],
                    assigned_by=request.user,
                    request=request,
                )
            except ValueError as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(
                    request,
                    f"Examination '{template.title}' assigned to "
                    f"{enrollment.enrollment_number} "
                    f"({assignment.question_count} questions).",
                )
                return redirect("examinations:assignment_detail", pk=assignment.pk)
        return render(request, self.template_name, self._form_context(form))


class AssignmentDetailView(RoleRequiredMixin, DetailView):
    allowed_roles = REVIEWER_ROLES
    model = ExaminationAssignment
    template_name = "examinations/assignment_detail.html"
    context_object_name = "assignment"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["attempts"] = self.object.attempts.order_by("attempt_number")
        context["remaining"] = remaining_attempts(self.object)
        context["status_choices"] = ExaminationAssignment.Status.choices
        return context


# --- Student examination flow -------------------------------------------------


def _own_exam_or_404(request, pk):
    from students.models import StudentProfile

    profile = get_object_or_404(StudentProfile, user=request.user)
    return get_object_or_404(
        ExaminationAssignment, pk=pk, enrollment__student=profile
    )


class MyExamsView(RoleRequiredMixin, ListView):
    allowed_roles = STUDENT_ROLE
    template_name = "examinations/my_exams.html"
    context_object_name = "assignments"
    paginate_by = 20

    def get_queryset(self):
        profile = getattr(self.request.user, "student_profile", None)
        if profile is None:
            return ExaminationAssignment.objects.none()
        return (
            ExaminationAssignment.objects.filter(enrollment__student=profile)
            .select_related("template", "enrollment__batch__program")
            .order_by("-assigned_at")
        )


class MyExamDetailView(RoleRequiredMixin, View):
    allowed_roles = STUDENT_ROLE
    template_name = "examinations/my_exam_detail.html"

    def get(self, request, pk):
        assignment = _own_exam_or_404(request, pk)
        context = {
            "assignment": assignment,
            "template": assignment.template,
            "attempts": assignment.attempts.order_by("attempt_number"),
            "remaining": remaining_attempts(assignment),
            "can_start": assignment.status
            in (
                ExaminationAssignment.Status.ASSIGNED,
                ExaminationAssignment.Status.IN_PROGRESS,
            )
            and remaining_attempts(assignment) > 0,
        }
        return render(request, self.template_name, context)

    def post(self, request, pk):
        assignment = _own_exam_or_404(request, pk)
        try:
            attempt = start_exam_attempt(
                assignment, actor=request.user, request=request
            )
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("examinations:my_exam_detail", pk=pk)
        return redirect("examinations:attempt", pk=attempt.pk)


class ExamAttemptView(RoleRequiredMixin, View):
    """Render the timed attempt; POST saves answers + submits/grades."""

    allowed_roles = STUDENT_ROLE
    template_name = "examinations/attempt.html"

    def get_attempt(self):
        from students.models import StudentProfile

        profile = get_object_or_404(StudentProfile, user=self.request.user)
        return get_object_or_404(
            ExamAttempt.objects.select_related(
                "assignment__template", "assignment__enrollment__student"
            ),
            pk=self.kwargs["pk"],
            assignment__enrollment__student=profile,
        )

    def get(self, request, pk):
        attempt = self.get_attempt()
        if attempt.status != ExamAttempt.Status.IN_PROGRESS:
            return redirect("examinations:attempt_result", pk=attempt.pk)
        form = ExamAnswerForm(attempt=attempt)
        seconds_left = max(
            0, int((attempt.expires_at - timezone.now()).total_seconds())
        )
        return render(
            request,
            self.template_name,
            {
                "attempt": attempt,
                "assignment": attempt.assignment,
                "template": attempt.assignment.template,
                "form": form,
                "seconds_left": seconds_left,
            },
        )

    def post(self, request, pk):
        attempt = self.get_attempt()
        if attempt.status != ExamAttempt.Status.IN_PROGRESS:
            messages.error(request, "This attempt is no longer accepting answers.")
            return redirect("examinations:attempt_result", pk=attempt.pk)
        form = ExamAnswerForm(request.POST, attempt=attempt)
        if form.is_valid():
            for question_pk, option_pk in getattr(form, "answers", {}).items():
                try:
                    save_answer(attempt, question_pk, option_pk)
                except ValueError:
                    continue  # e.g. timer raced past expiry on one field
            try:
                submit_attempt(attempt, actor=request.user, request=request)
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect("examinations:attempt", pk=attempt.pk)
            return redirect("examinations:attempt_result", pk=attempt.pk)
        seconds_left = max(
            0, int((attempt.expires_at - timezone.now()).total_seconds())
        )
        return render(
            request,
            self.template_name,
            {
                "attempt": attempt,
                "assignment": attempt.assignment,
                "template": attempt.assignment.template,
                "form": form,
                "seconds_left": seconds_left,
            },
        )


class ExamAttemptResultView(RoleRequiredMixin, View):
    """Graded result - the only student surface that reveals answers."""

    allowed_roles = STUDENT_ROLE
    template_name = "examinations/attempt_result.html"

    def get(self, request, pk):
        from students.models import StudentProfile

        profile = get_object_or_404(StudentProfile, user=request.user)
        attempt = get_object_or_404(
            ExamAttempt.objects.select_related(
                "assignment__template", "assignment__enrollment__student"
            ),
            pk=pk,
            assignment__enrollment__student=profile,
        )
        context = {"attempt": attempt, "assignment": attempt.assignment}
        if attempt.status in (
            ExamAttempt.Status.GRADED,
            ExamAttempt.Status.EXPIRED,
        ):
            context["rows"] = attempt_result_context(attempt)
        return render(request, self.template_name, context)
