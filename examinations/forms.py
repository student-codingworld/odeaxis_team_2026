"""Question, option, category, examination template and CSV import forms."""
from django import forms
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet, inlineformset_factory

from programs.models import Branch, Program
from programs.qualifications import (
    Difficulty,
    Qualification,
    resolve_difficulty,
    validate_qualifications,
)

from .models import ExaminationTemplate, QuestionBank, QuestionCategory, QuestionOption


class QuestionCategoryForm(forms.ModelForm):
    class Meta:
        model = QuestionCategory
        fields = ("name", "description", "is_active")
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(
                attrs={"class": "form-control", "rows": 2}
            ),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class QuestionForm(forms.ModelForm):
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
        model = QuestionBank
        fields = (
            "program",
            "branch",
            "category",
            "applicable_qualifications",
            "difficulty",
            "question_text",
            "explanation",
            "marks",
            "negative_marks",
        )
        widgets = {
            "program": forms.Select(attrs={"class": "form-select"}),
            "branch": forms.Select(attrs={"class": "form-select"}),
            "category": forms.Select(attrs={"class": "form-select"}),
            "question_text": forms.Textarea(
                attrs={"class": "form-control", "rows": 3}
            ),
            "explanation": forms.Textarea(
                attrs={"class": "form-control", "rows": 2}
            ),
            "marks": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "negative_marks": forms.NumberInput(
                attrs={"class": "form-control", "min": 0, "step": "0.25"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["program"].queryset = Program.objects.all().order_by("name")
        self.fields["branch"].queryset = Branch.objects.all().order_by("name")
        self.fields["branch"].required = True
        self.fields["category"].queryset = QuestionCategory.objects.filter(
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


class QuestionOptionForm(forms.ModelForm):
    class Meta:
        model = QuestionOption
        fields = ("option_text", "is_correct")
        widgets = {
            "option_text": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Option text"}
            ),
            "is_correct": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class BaseQuestionOptionFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        correct_count = 0
        remaining = 0
        for form in self.forms:
            if not hasattr(form, "cleaned_data"):
                continue
            if form.cleaned_data.get("DELETE"):
                continue
            if not (form.cleaned_data.get("option_text") or "").strip():
                continue
            remaining += 1
            if form.cleaned_data.get("is_correct"):
                correct_count += 1
        if remaining < 2:
            raise ValidationError("Provide at least two options.")
        if correct_count != 1:
            raise ValidationError(
                "Exactly one option must be marked as correct."
            )


QuestionOptionFormSet = inlineformset_factory(
    QuestionBank,
    QuestionOption,
    form=QuestionOptionForm,
    formset=BaseQuestionOptionFormSet,
    extra=4,
    can_delete=True,
)


class ExaminationTemplateForm(forms.ModelForm):
    class Meta:
        model = ExaminationTemplate
        fields = (
            "title",
            "program",
            "branch",
            "question_category",
            "instructions",
            "time_limit_minutes",
            "passing_percentage",
            "maximum_attempts",
            "randomize_questions",
            "randomize_options",
            "is_active",
        )
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "program": forms.Select(attrs={"class": "form-select"}),
            "branch": forms.Select(attrs={"class": "form-select"}),
            "question_category": forms.Select(attrs={"class": "form-select"}),
            "instructions": forms.Textarea(
                attrs={"class": "form-control", "rows": 3}
            ),
            "time_limit_minutes": forms.NumberInput(
                attrs={"class": "form-control", "min": 1}
            ),
            "passing_percentage": forms.NumberInput(
                attrs={"class": "form-control", "min": 1, "max": 100}
            ),
            "maximum_attempts": forms.NumberInput(
                attrs={"class": "form-control", "min": 1}
            ),
            "randomize_questions": forms.CheckboxInput(
                attrs={"class": "form-check-input"}
            ),
            "randomize_options": forms.CheckboxInput(
                attrs={"class": "form-check-input"}
            ),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["program"].queryset = Program.objects.all().order_by("name")
        self.fields["branch"].queryset = Branch.objects.all().order_by("name")
        self.fields["branch"].required = True
        self.fields["question_category"].queryset = QuestionCategory.objects.filter(
            is_active=True
        ).order_by("name")


class QuestionCSVImportForm(forms.Form):
    file = forms.FileField(
        label="CSV file",
        widget=forms.ClearableFileInput(
            attrs={"class": "form-control", "accept": ".csv"}
        ),
    )

    def clean_file(self):
        upload = self.cleaned_data["file"]
        name = getattr(upload, "name", "") or ""
        if not name.lower().endswith(".csv"):
            raise forms.ValidationError("Upload a .csv file.")
        if getattr(upload, "size", 0) > 2 * 1024 * 1024:
            raise forms.ValidationError("CSV file must be 2 MB or smaller.")
        return upload


class ExaminationAssignmentForm(forms.Form):
    """Administrator assigns an exam; difficulty is required.

    ``enrollment`` is limited to eligible enrollments (active, approved
    project, no open assignment); ``template`` to active templates. A
    per-enrollment difficulty suggestion is rendered client-side.
    """

    enrollment = forms.ModelChoiceField(
        queryset=None,
        widget=forms.Select(
            attrs={"class": "form-select", "data-suggested-difficulty-source": "1"}
        ),
        label="Enrollment",
        help_text=(
            "Active enrollments with an approved project and no open exam."
        ),
    )
    template = forms.ModelChoiceField(
        queryset=None,
        widget=forms.Select(attrs={"class": "form-select"}),
        label="Examination template",
        help_text="Active templates only.",
    )
    difficulty = forms.ChoiceField(
        choices=(("", "---------"),) + Difficulty.CHOICES,
        widget=forms.Select(attrs={"class": "form-select", "id": "id_difficulty"}),
        label="Difficulty",
        help_text="Required. Suggested from the student's qualification.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .services import eligible_enrollments_for_assignment

        self.fields["enrollment"].queryset = (
            eligible_enrollments_for_assignment()
        )
        self.fields["template"].queryset = ExaminationTemplate.objects.filter(
            is_active=True
        ).order_by("title")

    def clean(self):
        cleaned = super().clean()
        enrollment = cleaned.get("enrollment")
        template = cleaned.get("template")
        if enrollment and template:
            if enrollment.batch.program_id != template.program_id:
                self.add_error(
                    "template",
                    "The template's program does not match the student's "
                    "batch program.",
                )
        return cleaned


class ExamAnswerForm(forms.Form):
    """Dynamic per-question radio form built from an attempt's questions.

    Only option IDs are submitted; correctness stays server-side.
    """

    def __init__(self, *args, attempt=None, **kwargs):
        self.attempt = attempt
        super().__init__(*args, **kwargs)
        if attempt is None:
            return
        for attempt_question in attempt.attempt_questions.select_related(
            "question"
        ):
            question = attempt_question.question
            choices = [
                (option.pk, option.option_text)
                for option in question.options.all()
            ]
            self.fields[f"question_{question.pk}"] = forms.TypedChoiceField(
                choices=choices,
                coerce=int,
                required=False,
                widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
                label=question.question_text,
            )

    def clean(self):
        cleaned = super().clean()
        if self.attempt is None:
            return cleaned
        mapping = {}
        for attempt_question in self.attempt.attempt_questions.all():
            mapping[f"question_{attempt_question.question_id}"] = (
                attempt_question.question_id
            )
        self.answers = {}
        for field_name, question_pk in mapping.items():
            option_pk = cleaned.get(field_name)
            if option_pk:
                self.answers[question_pk] = option_pk
        return cleaned
