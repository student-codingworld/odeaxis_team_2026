"""Project template, category, allocation and submission forms."""
from django import forms
from django.core.exceptions import ValidationError

from programs.models import Branch, Program
from programs.qualifications import (
    Difficulty,
    Qualification,
    resolve_difficulty,
    validate_qualifications,
)

from .models import (
    OPEN_ALLOCATION_STATUSES,
    ProjectAllocation,
    ProjectCategory,
    ProjectSubmission,
    ProjectTemplate,
)

DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


class ProjectCategoryForm(forms.ModelForm):
    class Meta:
        model = ProjectCategory
        fields = ("name", "description", "is_active")
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(
                attrs={"class": "form-control", "rows": 2}
            ),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class ProjectTemplateForm(forms.ModelForm):
    applicable_qualifications = forms.MultipleChoiceField(
        choices=Qualification.CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=True,
        label="Applicable qualifications",
        help_text="Pick one or more, or choose all four.",
    )
    all_qualifications = forms.BooleanField(
        required=False,
        label="All qualifications",
        help_text="Applies to Diploma, BCA, B.Tech and Other.",
    )
    difficulty = forms.ChoiceField(
        choices=Difficulty.CHOICES,
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
        help_text=(
            "Auto-suggested for a single qualification; required when "
            "several apply."
        ),
    )

    class Meta:
        model = ProjectTemplate
        fields = (
            "title",
            "project_code",
            "program",
            "branch",
            "category",
            "applicable_qualifications",
            "difficulty",
            "description",
            "objectives",
            "requirements",
            "expected_output",
            "submission_instructions",
            "suggested_duration_days",
            "allowed_file_types",
            "maximum_file_size",
            "maximum_marks",
            "passing_marks",
            "supporting_file",
        )
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "project_code": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "e.g. WEB-01"}
            ),
            "program": forms.Select(attrs={"class": "form-select"}),
            "branch": forms.Select(attrs={"class": "form-select"}),
            "category": forms.Select(attrs={"class": "form-select"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
            "objectives": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "requirements": forms.Textarea(
                attrs={"class": "form-control", "rows": 3}
            ),
            "expected_output": forms.Textarea(
                attrs={"class": "form-control", "rows": 3}
            ),
            "submission_instructions": forms.Textarea(
                attrs={"class": "form-control", "rows": 3}
            ),
            "suggested_duration_days": forms.NumberInput(
                attrs={"class": "form-control", "min": 1}
            ),
            "allowed_file_types": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "pdf,zip"}
            ),
            "maximum_file_size": forms.NumberInput(
                attrs={"class": "form-control", "min": 1}
            ),
            "maximum_marks": forms.NumberInput(
                attrs={"class": "form-control", "min": 1}
            ),
            "passing_marks": forms.NumberInput(
                attrs={"class": "form-control", "min": 0}
            ),
            "supporting_file": forms.ClearableFileInput(
                attrs={"class": "form-control"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["program"].queryset = Program.objects.all().order_by("name")
        self.fields["branch"].queryset = Branch.objects.all().order_by("name")
        self.fields["branch"].required = True
        self.fields["category"].queryset = ProjectCategory.objects.filter(
            is_active=True
        ).order_by("name")
        if self.instance.pk:
            self.fields["all_qualifications"].initial = len(
                self.instance.applicable_qualifications or []
            ) == len(Qualification.CHOICES)

    def clean(self):
        cleaned = super().clean()
        qualifications = list(cleaned.get("applicable_qualifications") or [])
        if cleaned.get("all_qualifications"):
            qualifications = [code for code, _label in Qualification.CHOICES]
        difficulty = cleaned.get("difficulty")
        try:
            codes = validate_qualifications(qualifications)
            resolved = resolve_difficulty(codes, difficulty)
        except ValidationError as exc:
            raise forms.ValidationError(exc.messages)
        cleaned["applicable_qualifications"] = codes
        cleaned["difficulty"] = resolved
        return cleaned


class ProjectAllocationForm(forms.Form):
    """Administrator allocates a project to an active enrollment.

    The difficulty is required; the service randomly picks a matching
    template. A per-enrollment suggestion is rendered client-side from
    ``data-suggested-difficulty`` on the enrollment <option> elements.
    """

    enrollment = forms.ModelChoiceField(
        queryset=None,
        widget=forms.Select(
            attrs={
                "class": "form-select",
                "data-suggested-difficulty-source": "1",
            }
        ),
        label="Enrollment",
        help_text="Active enrollments without an open project allocation.",
    )
    difficulty = forms.ChoiceField(
        choices=(("", "---------"),) + Difficulty.CHOICES,
        widget=forms.Select(attrs={"class": "form-select", "id": "id_difficulty"}),
        label="Difficulty",
        help_text="Required. Suggested from the student's qualification.",
    )
    start_date = forms.DateTimeField(
        required=False,
        input_formats=[DATETIME_FORMAT],
        widget=forms.DateTimeInput(
            attrs={"class": "form-control", "type": "datetime-local"},
            format=DATETIME_FORMAT,
        ),
        label="Start date",
        help_text="Defaults to now when left blank.",
    )
    due_date = forms.DateTimeField(
        required=False,
        input_formats=[DATETIME_FORMAT],
        widget=forms.DateTimeInput(
            attrs={"class": "form-control", "type": "datetime-local"},
            format=DATETIME_FORMAT,
        ),
        label="Due date",
        help_text=(
            "Defaults to start date + the template's suggested duration."
        ),
    )
    special_instructions = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={"class": "form-control", "rows": 3}
        ),
        label="Special instructions",
        help_text="Optional notes shown to the student with the project.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from enrollments.models import Enrollment
        from enrollments.models import SEAT_HOLDING_STATUSES

        self.fields["enrollment"].queryset = (
            Enrollment.objects.filter(status__in=SEAT_HOLDING_STATUSES)
            .select_related("student__user", "student__branch", "batch__program")
            .order_by("student__full_name")
        )
        # Exclude enrollments that already have an open allocation.
        self.fields["enrollment"].queryset = self.fields[
            "enrollment"
        ].queryset.exclude(project_allocations__status__in=OPEN_ALLOCATION_STATUSES)

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        due = cleaned.get("due_date")
        if start and due and due < start:
            self.add_error("due_date", "The due date cannot be before the start date.")
        return cleaned


class ProjectSubmissionForm(forms.Form):
    """Student submission form; file rules come from the allocation's
    template (validated in the service and mirrored in the view for UX)."""

    submission_file = forms.FileField(
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
        label="Submission file",
    )
    source_code_link = forms.URLField(
        required=False,
        widget=forms.URLInput(
            attrs={
                "class": "form-control",
                "placeholder": "https://github.com/...",
            }
        ),
        label="Source code link",
    )
    live_project_link = forms.URLField(
        required=False,
        widget=forms.URLInput(
            attrs={
                "class": "form-control",
                "placeholder": "https://my-site.example.com",
            }
        ),
        label="Live project link",
    )
    student_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={"class": "form-control", "rows": 3}
        ),
        label="Notes for the reviewer",
    )


class SubmissionReviewForm(forms.Form):
    """Approve a submission with optional marks and feedback."""

    marks_awarded = forms.IntegerField(
        required=False,
        min_value=0,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": 0}),
        label="Marks awarded",
    )
    reviewer_feedback = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={"class": "form-control", "rows": 3}
        ),
        label="Feedback (optional)",
    )

    def __init__(self, *args, maximum_marks=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.maximum_marks = maximum_marks
        if maximum_marks is not None:
            field = self.fields["marks_awarded"]
            field.max_value = maximum_marks
            field.widget.attrs["max"] = maximum_marks

    def clean_marks_awarded(self):
        marks = self.cleaned_data.get("marks_awarded")
        if marks is not None and self.maximum_marks is not None:
            if marks > self.maximum_marks:
                raise ValidationError(
                    f"Marks cannot exceed {self.maximum_marks}."
                )
        return marks


class RevisionRequestForm(forms.Form):
    feedback = forms.CharField(
        widget=forms.Textarea(
            attrs={"class": "form-control", "rows": 3}
        ),
        label="Revision feedback",
        help_text="What should the student change? Shared with the student.",
    )
    revision_deadline = forms.DateTimeField(
        input_formats=[DATETIME_FORMAT],
        widget=forms.DateTimeInput(
            attrs={"class": "form-control", "type": "datetime-local"},
            format=DATETIME_FORMAT,
        ),
        label="Revision deadline",
    )

    def clean_revision_deadline(self):
        deadline = self.cleaned_data.get("revision_deadline")
        if deadline is not None:
            from django.utils import timezone

            if deadline < timezone.now():
                raise ValidationError("The revision deadline must be in the future.")
        return deadline


class SubmissionRejectForm(forms.Form):
    feedback = forms.CharField(
        widget=forms.Textarea(
            attrs={"class": "form-control", "rows": 3}
        ),
        label="Rejection reason",
        help_text="Shared with the student.",
    )
