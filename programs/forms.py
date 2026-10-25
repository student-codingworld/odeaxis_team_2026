"""Program and branch management forms."""
from django import forms

from .models import Branch, Program


class BranchForm(forms.ModelForm):
    class Meta:
        model = Branch
        fields = ("code", "name", "description", "is_active")
        widgets = {
            "code": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. CSE"}),
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class ProgramForm(forms.ModelForm):
    class Meta:
        model = Program
        fields = (
            "name",
            "program_code",
            "branch",
            "difficulty",
            "short_description",
            "full_description",
            "duration_text",
            "duration_weeks",
            "eligibility",
            "prerequisites",
            "learning_outcomes",
            "thumbnail",
            "banner",
            "is_featured",
            "is_active",
        )
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "program_code": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. PY-BASIC"}),
            "branch": forms.Select(attrs={"class": "form-select"}),
            "difficulty": forms.Select(attrs={"class": "form-select"}),
            "short_description": forms.TextInput(attrs={"class": "form-control"}),
            "full_description": forms.Textarea(attrs={"class": "form-control", "rows": 5}),
            "duration_text": forms.TextInput(attrs={"class": "form-control", "placeholder": 'e.g. "8 weeks"'}),
            "duration_weeks": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "eligibility": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "prerequisites": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "learning_outcomes": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "thumbnail": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "banner": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "is_featured": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].queryset = Branch.objects.filter(is_active=True)
        self.fields["full_description"].required = False
        self.fields["eligibility"].required = False
        self.fields["prerequisites"].required = False
        self.fields["learning_outcomes"].required = False

    def clean_program_code(self):
        code = self.cleaned_data["program_code"].strip().upper()
        qs = Program.objects.filter(program_code__iexact=code)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("This program code is already in use.")
        return code

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Program name is required.")
        return name
