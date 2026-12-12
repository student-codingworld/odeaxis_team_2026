"""Accounts forms."""
from django import forms
from django.contrib.auth import get_user_model

User = get_user_model()

TEAM_ROLE_CHOICES = [
    (role.value, role.label)
    for role in User.Role
    if role.value not in (User.Role.STUDENT, User.Role.AMBASSADOR)
]


class TeamAccountCreateForm(forms.ModelForm):
    """Create a team account (temporary password is generated server-side)."""

    class Meta:
        model = User
        fields = ("username", "email", "first_name", "last_name", "role")
        widgets = {
            "username": forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
            "email": forms.EmailInput(attrs={"class": "form-control", "autocomplete": "off"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "role": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].choices = TEAM_ROLE_CHOICES
        self.fields["role"].label = "Role"
        for name in ("username", "email", "first_name", "last_name"):
            self.fields[name].required = name in ("username", "email")

    def clean_role(self):
        role = self.cleaned_data["role"]
        if role == User.Role.STUDENT:
            raise forms.ValidationError(
                "Student accounts are created through student registration, "
                "not team management."
            )
        if role == User.Role.AMBASSADOR:
            raise forms.ValidationError(
                "Ambassador accounts are created through the public Ambassador "
                "Program registration, not team management."
            )
        return role


class TeamAccountUpdateForm(forms.ModelForm):
    """Edit profile fields and role of an existing team account."""

    class Meta:
        model = User
        fields = ("email", "first_name", "last_name", "role")
        widgets = {
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "role": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].choices = TEAM_ROLE_CHOICES

    def clean_role(self):
        role = self.cleaned_data["role"]
        if role == User.Role.STUDENT:
            raise forms.ValidationError(
                "Team accounts cannot hold the Student role."
            )
        if role == User.Role.AMBASSADOR:
            raise forms.ValidationError(
                "Team accounts cannot hold the Ambassador role."
            )
        return role


class TeamEmailVerificationForm(forms.Form):
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"class": "form-control", "autocomplete": "email"})
    )
    code = forms.RegexField(
        regex=r"^\d{6}$",
        error_messages={"invalid": "Enter the six-digit verification code."},
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "inputmode": "numeric",
                "autocomplete": "one-time-code",
                "maxlength": "6",
            }
        ),
    )


class TeamEmailOTPResendForm(forms.Form):
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"class": "form-control", "autocomplete": "email"})
    )
