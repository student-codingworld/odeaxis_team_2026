"""Student registration and profile forms."""
from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth import get_user_model

from programs.models import Branch

from .models import StudentProfile

User = get_user_model()

MAX_PHOTO_SIZE = 2 * 1024 * 1024  # 2 MB
ALLOWED_PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}


class StudentRegistrationForm(UserCreationForm):
    """Public student registration: account + profile in one step."""

    username = forms.CharField(
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "username"})
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"class": "form-control", "autocomplete": "email"})
    )
    full_name = forms.CharField(
        max_length=120,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    phone_number = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    current_course_or_qualification = forms.ChoiceField(
        choices=StudentProfile.CourseQualification.choices,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    other_course_name = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "Your course name"}
        ),
    )
    college_name = forms.CharField(
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    college_address = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )
    academic_year = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": 'e.g. "2025-26"'}),
    )
    semester = forms.CharField(
        max_length=10,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    branch = forms.ModelChoiceField(
        queryset=Branch.objects.filter(is_active=True),
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    referral_code = forms.CharField(
        max_length=32,
        required=False,
        help_text="Optional. Enter a CodeAxis Ambassador referral code if you have one.",
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "e.g. CA-AMB-XXXXXXXX",
                "autocomplete": "off",
            }
        ),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].widget.attrs.update({"class": "form-control"})
        self.fields["password2"].widget.attrs.update({"class": "form-control"})

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "An account with this email address already exists."
            )
        return email

    def clean_referral_code(self):
        code = (self.cleaned_data.get("referral_code") or "").strip()
        if not code:
            return ""
        from ambassadors.models import AmbassadorProfile, AmbassadorStatus
        from ambassadors.services import program_is_active

        if not program_is_active():
            raise forms.ValidationError(
                "The Ambassador Program is currently paused; referral codes are not accepted."
            )
        if not AmbassadorProfile.objects.filter(
            referral_code__iexact=code, status=AmbassadorStatus.ACTIVE
        ).exists():
            raise forms.ValidationError("That referral code is not valid or the ambassador is inactive.")
        return code

    def clean(self):
        cleaned = super().clean()
        qualification = cleaned.get("current_course_or_qualification")
        other_name = (cleaned.get("other_course_name") or "").strip()
        if qualification == StudentProfile.CourseQualification.OTHER and not other_name:
            self.add_error(
                "other_course_name",
                "Please enter your course name when 'Other' is selected.",
            )
        if qualification and qualification != StudentProfile.CourseQualification.OTHER:
            cleaned["other_course_name"] = ""
        return cleaned


class StudentProfileEditForm(forms.ModelForm):
    """Student-facing profile editor (permitted fields only).

    Qualification details are locked once the profile is no longer PENDING.
    """

    class Meta:
        model = StudentProfile
        fields = (
            "full_name",
            "phone_number",
            "current_course_or_qualification",
            "other_course_name",
            "college_name",
            "college_address",
            "academic_year",
            "semester",
            "branch",
            "profile_photo",
        )
        widgets = {
            "full_name": forms.TextInput(attrs={"class": "form-control"}),
            "phone_number": forms.TextInput(attrs={"class": "form-control"}),
            "current_course_or_qualification": forms.Select(attrs={"class": "form-select"}),
            "other_course_name": forms.TextInput(attrs={"class": "form-control"}),
            "college_name": forms.TextInput(attrs={"class": "form-control"}),
            "college_address": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "academic_year": forms.TextInput(attrs={"class": "form-control"}),
            "semester": forms.TextInput(attrs={"class": "form-control"}),
            "branch": forms.Select(attrs={"class": "form-select"}),
            "profile_photo": forms.ClearableFileInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].queryset = Branch.objects.filter(is_active=True)
        self.fields["branch"].required = False
        self.fields["branch"].empty_label = "---------"
        self.fields["current_course_or_qualification"].choices = (
            StudentProfile.CourseQualification.choices
        )
        if self.instance.pk and self.instance.status != StudentProfile.Status.PENDING:
            for field in (
                "current_course_or_qualification",
                "other_course_name",
            ):
                self.fields.pop(field, None)

    def clean_other_course_name(self):
        other = (self.cleaned_data.get("other_course_name") or "").strip()
        qualification = self.data.get(
            "current_course_or_qualification",
            getattr(self.instance, "current_course_or_qualification", ""),
        )
        if (
            qualification == StudentProfile.CourseQualification.OTHER
            and not other
            and "current_course_or_qualification" in self.fields
        ):
            raise forms.ValidationError(
                "Please enter your course name when 'Other' is selected."
            )
        return other

    def clean_profile_photo(self):
        photo = self.cleaned_data.get("profile_photo")
        if photo and hasattr(photo, "size"):
            if photo.size > MAX_PHOTO_SIZE:
                raise forms.ValidationError("Photo must be 2 MB or smaller.")
            content_type = getattr(photo, "content_type", "")
            if content_type and content_type not in ALLOWED_PHOTO_TYPES:
                raise forms.ValidationError(
                    "Only JPEG, PNG or WebP images are allowed."
                )
        return photo
