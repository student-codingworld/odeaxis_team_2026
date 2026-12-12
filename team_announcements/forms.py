"""Team announcement management forms (Super Administrator)."""
from django import forms
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import TeamAnnouncement
from .services import validate_announcement_image
from .utils import ALLOWED_IMAGE_EXTENSIONS

_ACCEPT = ",".join(sorted(ext.lstrip(".") for ext in ALLOWED_IMAGE_EXTENSIONS))
_DATETIME_LOCAL_FORMAT = "%Y-%m-%dT%H:%M"


class _LocalDateTimeInput(forms.DateTimeInput):
    input_type = "datetime-local"

    def format_value(self, value):
        if value in (None, ""):
            return ""
        if hasattr(value, "strftime"):
            try:
                return timezone.localtime(value).strftime(_DATETIME_LOCAL_FORMAT)
            except (ValueError, TypeError):
                return value.strftime(_DATETIME_LOCAL_FORMAT)
        parsed = parse_datetime(str(value))
        if parsed is not None:
            if timezone.is_naive(parsed):
                parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
            return timezone.localtime(parsed).strftime(_DATETIME_LOCAL_FORMAT)
        return str(value)


class TeamAnnouncementForm(forms.ModelForm):
    """Create/edit form with server-side image validation."""

    # JSON list of role keys — explicit multi-select so choices stay dynamic.
    target_roles = forms.MultipleChoiceField(
        required=False,
        choices=(),
        widget=forms.SelectMultiple(attrs={"class": "form-select", "size": "6"}),
        help_text="Hold Ctrl/Cmd to select multiple roles.",
    )

    class Meta:
        model = TeamAnnouncement
        fields = (
            "title",
            "message",
            "occasion",
            "subtitle",
            "cta_text",
            "cta_url",
            "image",
            "display_style",
            "targeting_mode",
            "target_roles",
            "target_users",
            "start_at",
            "expires_at",
            "priority",
            "is_dismissible",
            "internal_notes",
        )
        widgets = {
            "title": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Announcement title"}
            ),
            "message": forms.Textarea(
                attrs={"class": "form-control", "rows": 6, "placeholder": "Message content"}
            ),
            "occasion": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "list": "occasion-suggestions",
                    "placeholder": "e.g. Diwali, Birthday, Custom occasion",
                }
            ),
            "subtitle": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Optional short subtitle"}
            ),
            "cta_text": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Optional button text"}
            ),
            "cta_url": forms.URLInput(
                attrs={"class": "form-control", "placeholder": "https://…"}
            ),
            "image": forms.ClearableFileInput(
                attrs={
                    "class": "form-control",
                    "accept": _ACCEPT,
                }
            ),
            "display_style": forms.Select(attrs={"class": "form-select"}),
            "targeting_mode": forms.Select(attrs={"class": "form-select"}),
            "target_users": forms.SelectMultiple(
                attrs={"class": "form-select", "size": "8"}
            ),
            "start_at": _LocalDateTimeInput(
                attrs={"class": "form-control"}
            ),
            "expires_at": _LocalDateTimeInput(
                attrs={"class": "form-control"}
            ),
            "priority": forms.NumberInput(
                attrs={"class": "form-control", "min": "0", "max": "100"}
            ),
            "is_dismissible": forms.CheckboxInput(
                attrs={"class": "form-check-input"}
            ),
            "internal_notes": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Internal only — never shown to recipients",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Roles offered for targeting: every registered authority role except
        # STUDENT (and AMBASSADOR), read dynamically from the User model.
        from .services import eligible_authorities, eligible_role_choices

        self.fields["target_roles"].choices = eligible_role_choices()
        self.fields["target_users"].required = False
        # Individuals must be currently eligible authorities (active team
        # accounts only). Invalid PKs posted by hand are rejected here.
        self.fields["target_users"].queryset = eligible_authorities().order_by(
            "username"
        )
        # Occasion is free text — never choices.
        self.fields["occasion"].widget.attrs["list"] = "occasion-suggestions"
        for name in ("subtitle", "cta_text", "cta_url", "internal_notes"):
            self.fields[name].required = False
        self.fields["priority"].required = False
        self.fields["image"].required = False

    def clean_image(self):
        return validate_announcement_image(self.cleaned_data.get("image"))

    def clean_message(self):
        message = (self.cleaned_data.get("message") or "").strip()
        if not message:
            raise forms.ValidationError("Message content is required.")
        return message

    def clean_title(self):
        title = (self.cleaned_data.get("title") or "").strip()
        if not title:
            raise forms.ValidationError("Announcement title is required.")
        return title

    def clean_occasion(self):
        occasion = (self.cleaned_data.get("occasion") or "").strip()
        if not occasion:
            raise forms.ValidationError(
                "Occasion/category is required (free text is allowed)."
            )
        return occasion

    def clean(self):
        cleaned = super().clean()
        if not cleaned:
            return cleaned
        # MultipleChoiceField returns a list; model stores a JSON list.
        if "target_roles" in cleaned and cleaned["target_roles"] is not None:
            cleaned["target_roles"] = list(cleaned["target_roles"])
        start_at = cleaned.get("start_at")
        expires_at = cleaned.get("expires_at")
        if start_at and expires_at and start_at > expires_at:
            self.add_error(
                "expires_at",
                "Expiry must not be before publication start.",
            )
        mode = cleaned.get("targeting_mode")
        roles = cleaned.get("target_roles") or []
        users = cleaned.get("target_users") or []
        if mode == TeamAnnouncement.TargetingMode.ROLES and not roles:
            self.add_error("target_roles", "Select at least one role.")
        if mode == TeamAnnouncement.TargetingMode.INDIVIDUALS and not users:
            self.add_error("target_users", "Select at least one individual.")
        if mode == TeamAnnouncement.TargetingMode.ROLES_AND_INDIVIDUALS:
            if not roles and not users:
                self.add_error(
                    "targeting_mode",
                    "Select at least one role or individual.",
                )
        if mode == TeamAnnouncement.TargetingMode.ALL:
            cleaned["target_roles"] = []
            cleaned["target_users"] = []
        return cleaned
