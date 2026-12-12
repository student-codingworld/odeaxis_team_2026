"""Campaign and batch management forms."""
from django import forms

from programs.models import Program

from .models import InternshipBatch, InternshipCampaign


class CampaignForm(forms.ModelForm):
    class Meta:
        model = InternshipCampaign
        fields = (
            "name",
            "campaign_code",
            "campaign_type",
            "short_description",
            "full_description",
            "banner_image",
            "mobile_banner_image",
            "display_start",
            "display_end",
            "registration_start",
            "registration_end",
            "is_featured",
        )
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "campaign_code": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "e.g. SUMMER-2026"}
            ),
            "campaign_type": forms.Select(attrs={"class": "form-select"}),
            "short_description": forms.TextInput(attrs={"class": "form-control"}),
            "full_description": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
            "banner_image": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "mobile_banner_image": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "display_start": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "display_end": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "registration_start": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "registration_end": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "is_featured": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def clean_campaign_code(self):
        code = self.cleaned_data["campaign_code"].strip().upper()
        if not code:
            raise forms.ValidationError("Campaign code is required.")
        return code

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Campaign name is required.")
        return name


class BatchForm(forms.ModelForm):
    class Meta:
        model = InternshipBatch
        fields = (
            "program",
            "batch_code",
            "name",
            "description",
            "start_date",
            "end_date",
            "registration_start",
            "registration_end",
            "maximum_students",
            "allow_waitlist",
            "status",
            "is_active",
        )
        widgets = {
            "program": forms.Select(attrs={"class": "form-select"}),
            "batch_code": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "e.g. SUM-CSE-01"}
            ),
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "start_date": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "end_date": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "registration_start": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "registration_end": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "maximum_students": forms.NumberInput(
                attrs={"class": "form-control", "min": 1}
            ),
            "allow_waitlist": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "status": forms.Select(attrs={"class": "form-select"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["program"].queryset = Program.objects.all().order_by("name")
        self.fields["program"].empty_label = "---------"

    def clean_batch_code(self):
        code = self.cleaned_data["batch_code"].strip().upper()
        if not code:
            raise forms.ValidationError("Batch code is required.")
        return code
