"""Forms for the AI Tools suite."""
from django import forms

from django.conf import settings

from .services.role_profiles import EXPERIENCE_LEVELS, ROLE_CHOICES


class ATSResumeUploadForm(forms.Form):
    """Guest resume upload for the ATS checker (PDF or DOCX only)."""

    resume = forms.FileField(
        label="Resume file",
        help_text="PDF or DOCX, up to 5 MB.",
        widget=forms.ClearableFileInput(
            attrs={
                "class": "form-control",
                "accept": ".pdf,.docx,application/pdf,"
                "application/vnd.openxmlformats-officedocument"
                ".wordprocessingml.document",
                "required": True,
            }
        ),
    )

    def clean_resume(self):
        upload = self.cleaned_data["resume"]
        max_bytes = settings.AI_TOOLS_UPLOAD_MAX_BYTES
        if upload.size > max_bytes:
            mb = max_bytes // (1024 * 1024)
            raise forms.ValidationError(
                f"File is too large. The limit is {mb} MB."
            )
        if upload.size == 0:
            raise forms.ValidationError("The uploaded file is empty.")
        name = (upload.name or "").lower()
        if not (name.endswith(".pdf") or name.endswith(".docx")):
            raise forms.ValidationError(
                "Unsupported file type. Please upload a PDF or DOCX resume."
            )
        return upload


class ResumeAnalyzerForm(ATSResumeUploadForm):
    """Resume + target role (+ optional JD and experience level)."""

    target_role = forms.ChoiceField(
        label="Target role",
        choices=ROLE_CHOICES,
        widget=forms.Select(attrs={"class": "form-select", "required": True}),
        error_messages={"required": "Please choose a target role."},
    )
    experience_level = forms.ChoiceField(
        label="Experience level",
        choices=EXPERIENCE_LEVELS,
        initial="entry",
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    job_description = forms.CharField(
        label="Job description (optional)",
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 4,
                "placeholder": (
                    "Paste a job description to compare keyword coverage "
                    "(optional)."
                ),
            }
        ),
        help_text=(
            "Used only for keyword coverage on this server. The text is "
            "not stored."
        ),
    )

    def clean_job_description(self):
        value = (self.cleaned_data.get("job_description") or "").strip()
        if len(value) > 8000:
            raise forms.ValidationError(
                "Job description is too long (8000 characters max)."
            )
        return value


class CareerRoadmapForm(forms.Form):
    """Inputs for the rules-based career roadmap generator."""

    LEVEL_CHOICES = [
        ("beginner", "Beginner"),
        ("intermediate", "Intermediate"),
        ("advanced", "Advanced"),
    ]

    from .services.roadmap_templates import list_roadmap_roles

    target_role = forms.ChoiceField(
        label="Target role",
        choices=list_roadmap_roles(),
        widget=forms.Select(attrs={"class": "form-select", "required": True}),
        error_messages={"required": "Please choose a target role."},
    )
    level = forms.ChoiceField(
        label="Current level",
        choices=LEVEL_CHOICES,
        initial="beginner",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    minutes_per_day = forms.IntegerField(
        label="Available study time per day (minutes)",
        min_value=15,
        max_value=600,
        initial=60,
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": 15,
                "max": 600,
                "step": 5,
            }
        ),
        help_text="Between 15 and 600 minutes (10 hours) per day.",
    )
    current_skills = forms.CharField(
        label="Current skills (optional)",
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 2,
                "placeholder": "e.g. Python, Git, basic SQL (comma separated)",
            }
        ),
    )
    target_completion_weeks = forms.IntegerField(
        label="Target completion period (weeks, optional)",
        required=False,
        min_value=1,
        max_value=104,
        widget=forms.NumberInput(
            attrs={"class": "form-control", "min": 1, "max": 104}
        ),
    )

    def clean_current_skills(self):
        raw = self.cleaned_data.get("current_skills") or ""
        skills = [s.strip() for s in raw.replace(";", ",").split(",") if s.strip()]
        if len(skills) > 40:
            raise forms.ValidationError("Please list at most 40 skills.")
        return skills


class CgpaToPercentageForm(forms.Form):
    """CGPA to percentage with an explicit institution conversion rule."""

    PRESET_CHOICES = [
        ("multiplier_9_5", "Percentage = CGPA x 9.5"),
        ("multiplier_10", "Percentage = CGPA x 10"),
        ("custom", "Custom multiplier"),
    ]

    cgpa = forms.DecimalField(
        label="CGPA",
        min_value=0,
        max_value=10,
        max_digits=4,
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "step": "0.01",
                "min": 0,
                "max": 10,
                "placeholder": "e.g. 8.50",
            }
        ),
    )
    conversion_rule = forms.ChoiceField(
        label="Institution conversion rule",
        choices=PRESET_CHOICES,
        initial="multiplier_9_5",
        widget=forms.Select(attrs={"class": "form-select"}),
        help_text="No universal formula exists - pick the rule your institution publishes.",
    )
    custom_multiplier = forms.DecimalField(
        label="Custom multiplier (percentage = CGPA x this)",
        required=False,
        min_value=0.01,
        max_value=100,
        max_digits=6,
        decimal_places=3,
        widget=forms.NumberInput(
            attrs={"class": "form-control", "step": "0.001", "placeholder": "e.g. 9.5"}
        ),
    )

    def clean(self):
        cleaned = super().clean()
        rule = cleaned.get("conversion_rule")
        custom = cleaned.get("custom_multiplier")
        if rule == "custom" and custom is None:
            self.add_error(
                "custom_multiplier",
                "Enter the multiplier published by your institution.",
            )
        return cleaned


class PercentageToCgpaForm(forms.Form):
    """Percentage to CGPA with an explicit institution conversion rule."""

    PRESET_CHOICES = [
        ("divisor_9_5", "CGPA = Percentage / 9.5"),
        ("divisor_10", "CGPA = Percentage / 10"),
        ("custom", "Custom divisor"),
    ]

    percentage = forms.DecimalField(
        label="Percentage",
        min_value=0,
        max_value=100,
        max_digits=6,
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "step": "0.01",
                "min": 0,
                "max": 100,
                "placeholder": "e.g. 85.00",
            }
        ),
    )
    conversion_rule = forms.ChoiceField(
        label="Institution conversion rule",
        choices=PRESET_CHOICES,
        initial="divisor_9_5",
        widget=forms.Select(attrs={"class": "form-select"}),
        help_text="Confirm the inverse formula used by your institution.",
    )
    custom_divisor = forms.DecimalField(
        label="Custom divisor (CGPA = Percentage / this)",
        required=False,
        min_value=0.01,
        max_value=100,
        max_digits=6,
        decimal_places=3,
        widget=forms.NumberInput(
            attrs={"class": "form-control", "step": "0.001", "placeholder": "e.g. 9.5"}
        ),
    )

    def clean(self):
        cleaned = super().clean()
        rule = cleaned.get("conversion_rule")
        custom = cleaned.get("custom_divisor")
        if rule == "custom" and custom is None:
            self.add_error(
                "custom_divisor",
                "Enter the divisor published by your institution.",
            )
        return cleaned


class SemesterGpaForm(forms.Form):
    """Credit-weighted semester GPA for up to 20 subjects."""

    subject_count = forms.IntegerField(
        label="Number of subjects",
        min_value=1,
        max_value=20,
        initial=5,
        widget=forms.NumberInput(
            attrs={"class": "form-control", "min": 1, "max": 20}
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for index in range(1, 21):
            self.fields[f"gp_{index}"] = forms.DecimalField(
                label=f"Subject {index} grade point (0-10)",
                required=False,
                min_value=0,
                max_value=10,
                max_digits=4,
                decimal_places=2,
                widget=forms.NumberInput(
                    attrs={
                        "class": "form-control",
                        "step": "0.01",
                        "min": 0,
                        "max": 10,
                    }
                ),
            )
            self.fields[f"credits_{index}"] = forms.DecimalField(
                label=f"Subject {index} credits",
                required=False,
                min_value=0.01,
                max_value=20,
                max_digits=4,
                decimal_places=2,
                widget=forms.NumberInput(
                    attrs={
                        "class": "form-control",
                        "step": "0.01",
                        "min": "0.01",
                        "max": 20,
                    }
                ),
            )

    def clean(self):
        cleaned = super().clean()
        count = cleaned.get("subject_count") or 0
        subjects = []
        for index in range(1, count + 1):
            gp = cleaned.get(f"gp_{index}")
            credits = cleaned.get(f"credits_{index}")
            if gp is None or credits is None:
                self.add_error(
                    None,
                    f"Subject {index} needs both grade point and credits.",
                )
                continue
            subjects.append({"grade_point": gp, "credits": credits})
        cleaned["subjects"] = subjects
        return cleaned


class OverallCgpaForm(forms.Form):
    """Cumulative CGPA across semesters (SGPA + semester credits)."""

    semester_count = forms.IntegerField(
        label="Number of semesters",
        min_value=1,
        max_value=16,
        initial=2,
        widget=forms.NumberInput(
            attrs={"class": "form-control", "min": 1, "max": 16}
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for index in range(1, 17):
            self.fields[f"sgpa_{index}"] = forms.DecimalField(
                label=f"Semester {index} SGPA (0-10)",
                required=False,
                min_value=0,
                max_value=10,
                max_digits=4,
                decimal_places=2,
                widget=forms.NumberInput(
                    attrs={
                        "class": "form-control",
                        "step": "0.01",
                        "min": 0,
                        "max": 10,
                    }
                ),
            )
            self.fields[f"credits_{index}"] = forms.DecimalField(
                label=f"Semester {index} total credits",
                required=False,
                min_value=0.01,
                max_value=40,
                max_digits=5,
                decimal_places=2,
                widget=forms.NumberInput(
                    attrs={
                        "class": "form-control",
                        "step": "0.01",
                        "min": 0.01,
                        "max": 40,
                    }
                ),
            )

    def clean(self):
        cleaned = super().clean()
        count = cleaned.get("semester_count") or 0
        semesters = []
        for index in range(1, count + 1):
            sgpa = cleaned.get(f"sgpa_{index}")
            credits = cleaned.get(f"credits_{index}")
            if sgpa is None or credits is None:
                self.add_error(
                    None,
                    f"Semester {index} needs both SGPA and total credits.",
                )
                continue
            semesters.append({"sgpa": sgpa, "credits": credits})
        cleaned["semesters"] = semesters
        return cleaned


class TargetCgpaForm(forms.Form):
    """Plan the average needed in remaining credits to hit a target CGPA."""

    current_cgpa = forms.DecimalField(
        label="Current cumulative CGPA",
        min_value=0,
        max_value=10,
        max_digits=4,
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "step": "0.01",
                "min": 0,
                "max": 10,
            }
        ),
    )
    credits_completed = forms.DecimalField(
        label="Credits completed so far",
        min_value=0,
        max_value=500,
        max_digits=6,
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={"class": "form-control", "step": "0.01", "min": 0}
        ),
    )
    target_cgpa_value = forms.DecimalField(
        label="Target cumulative CGPA",
        min_value=0,
        max_value=10,
        max_digits=4,
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "step": "0.01",
                "min": 0,
                "max": 10,
            }
        ),
    )
    credits_remaining = forms.DecimalField(
        label="Credits remaining",
        min_value=0.01,
        max_value=500,
        max_digits=6,
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={"class": "form-control", "step": "0.01", "min": 0.01}
        ),
    )

