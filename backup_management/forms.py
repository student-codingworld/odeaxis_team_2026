"""Forms for Backup & Recovery Management (super administrator only)."""
from __future__ import annotations

from django import forms

from .models import BackupDestination, BackupRecord, BackupRetentionPolicy


class BootstrapModelForm(forms.ModelForm):
    """Adds Bootstrap 5 widget classes to every field."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", "form-check-input")
            elif isinstance(widget, forms.Select):
                widget.attrs.setdefault("class", "form-select")
            else:
                widget.attrs.setdefault("class", "form-control")


class DestinationForm(BootstrapModelForm):
    class Meta:
        model = BackupDestination
        fields = ("name", "destination_type", "is_enabled", "config")
        widgets = {
            "name": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "e.g. Ubuntu DR device",
                "maxlength": 120,
            }),
            "config": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 4,
                "placeholder": '{"path": "/var/backups/offsite"}  or  {"remote_path": "/srv/backup-pull", "host": "dr.example.internal"}',
            }),
        }
        help_texts = {
            "config": (
                "Non-secret JSON configuration only. Never place passwords, "
                "tokens or private keys here."
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Google Drive is managed exclusively through its dedicated section
        # (OAuth connection flow), never through the generic registration form.
        self.fields["destination_type"].choices = [
            choice
            for choice in BackupDestination.DestinationType.choices
            if choice[0] != BackupDestination.DestinationType.GOOGLE_DRIVE
        ]

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        if not name:
            raise forms.ValidationError("Destination name is required.")
        qs = BackupDestination.objects.filter(name__iexact=name)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("A destination with this name already exists.")
        return name

    def clean_config(self):
        import json

        raw = self.cleaned_data.get("config")
        if isinstance(raw, dict):
            data = raw
        else:
            try:
                data = json.loads(raw or "{}")
            except (TypeError, ValueError) as exc:
                raise forms.ValidationError("Config must be valid JSON.") from exc
        if not isinstance(data, dict):
            raise forms.ValidationError("Config must be a JSON object.")
        forbidden = {"password", "secret", "token", "private_key", "passphrase"}
        for key in data:
            if str(key).lower() in forbidden:
                raise forms.ValidationError(
                    f"Config key '{key}' looks like a secret - secrets are "
                    "never stored in destination configuration."
                )
        return data


class RetentionForm(BootstrapModelForm):
    class Meta:
        model = BackupRetentionPolicy
        fields = (
            "daily_retention_days",
            "weekly_retention_weeks",
            "monthly_retention_months",
            "execution_schedule_time",
            "is_enabled",
        )
        widgets = {
            "daily_retention_days": forms.NumberInput(attrs={
                "class": "form-control", "min": 1, "max": 3650,
            }),
            "weekly_retention_weeks": forms.NumberInput(attrs={
                "class": "form-control", "min": 1, "max": 520,
            }),
            "monthly_retention_months": forms.NumberInput(attrs={
                "class": "form-control", "min": 1, "max": 240,
            }),
            "execution_schedule_time": forms.TextInput(attrs={
                "class": "form-control", "placeholder": "03:00", "maxlength": 5,
            }),
            "is_enabled": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def clean_execution_schedule_time(self):
        value = self.cleaned_data.get("execution_schedule_time") or ""
        try:
            hour, minute = value.split(":", 1)
            hour_i, minute_i = int(hour), int(minute)
        except (ValueError, AttributeError) as exc:
            raise forms.ValidationError("Use 24-hour HH:MM format.") from exc
        if not (0 <= hour_i <= 23 and 0 <= minute_i <= 59):
            raise forms.ValidationError("Time must be a valid 24-hour time.")
        return f"{hour_i:02d}:{minute_i:02d}"


class ProtectBackupForm(forms.Form):
    reason = forms.CharField(
        label="Protection reason",
        max_length=500,
        widget=forms.Textarea(attrs={
            "class": "form-control", "rows": 3,
            "placeholder": "Why must this recovery point be preserved?",
        }),
    )

    def clean_reason(self):
        reason = (self.cleaned_data.get("reason") or "").strip()
        if len(reason) < 3:
            raise forms.ValidationError("Provide a short reason.")
        return reason


class RestoreRequestForm(BootstrapModelForm):
    """Step 1: select backup + target (no execution yet)."""

    class Meta:
        model = BackupRecord
        fields = ()

    target_mode = forms.ChoiceField(
        label="Restore target",
        choices=[
            ("RECOVERY_DB", "Separate recovery database (recommended)"),
            ("PRODUCTION", "Production database (explicit extra confirmation)"),
        ],
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    target_database = forms.CharField(
        label="Target database name",
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "codeaxis_recovery_20261122 (blank = auto for recovery DB)",
        }),
        help_text=(
            "Recovery database: leave blank to auto-generate a name. "
            "Production: must match the production database name exactly."
        ),
    )


class RestoreConfirmForm(forms.Form):
    """Step 2: password re-authentication + typed confirmation."""

    password = forms.CharField(
        label="Confirm your password",
        strip=False,
        widget=forms.PasswordInput(attrs={
            "class": "form-control", "autocomplete": "current-password",
        }),
    )
    confirmation = forms.CharField(
        label="Type the backup ID to confirm",
        max_length=60,
        widget=forms.TextInput(attrs={
            "class": "form-control", "autocomplete": "off",
            "placeholder": "BKP-...",
        }),
        help_text="Restoration modifies database contents. This cannot be undone.",
    )
    acknowledge_pre_backup = forms.BooleanField(
        label="I understand a pre-restoration backup will be created and verified first.",
        required=True,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def __init__(self, *args, expected_backup_id: str = "", **kwargs):
        self.expected_backup_id = expected_backup_id
        super().__init__(*args, **kwargs)

    def clean_confirmation(self):
        value = (self.cleaned_data.get("confirmation") or "").strip()
        if self.expected_backup_id and value != self.expected_backup_id:
            raise forms.ValidationError(
                f"Type exactly '{self.expected_backup_id}' to confirm."
            )
        return value

    def clean_password(self):
        # Validation against the actual user happens in the view (needs request.user).
        return self.cleaned_data.get("password") or ""


class DeviceEnrollForm(forms.Form):
    """Agent-side enrollment payload (JSON API)."""

    public_key = forms.CharField(widget=forms.HiddenInput, required=False)
    device_identity = forms.CharField(max_length=200, required=False)
    agent_version = forms.CharField(max_length=40, required=False)


class ReceiptForm(forms.Form):
    checksum = forms.CharField(max_length=64, min_length=64)
    size_bytes = forms.IntegerField(min_value=0)
    nonce = forms.CharField(max_length=64, min_length=16)
    received_at = forms.CharField(max_length=40, required=False)


class HeartbeatForm(forms.Form):
    agent_version = forms.CharField(max_length=40, required=False)
    device_identity = forms.CharField(max_length=200, required=False)
    pending_count = forms.IntegerField(required=False, min_value=0)
