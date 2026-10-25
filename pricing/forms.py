"""Batch price and offer management forms."""
from django import forms

from campaigns.models import InternshipBatch, InternshipCampaign

from .models import BatchPrice, InternshipOffer


class BatchPriceForm(forms.ModelForm):
    """Create/update form; versioning is handled by set_batch_price."""

    class Meta:
        model = BatchPrice
        fields = ("currency", "original_price", "base_price", "is_free")
        widgets = {
            "currency": forms.TextInput(attrs={"class": "form-control", "maxlength": 10}),
            "original_price": forms.NumberInput(
                attrs={"class": "form-control", "min": 0, "step": "0.01"}
            ),
            "base_price": forms.NumberInput(
                attrs={"class": "form-control", "min": 0, "step": "0.01"}
            ),
            "is_free": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def clean_currency(self):
        currency = (self.cleaned_data.get("currency") or "").strip().upper()
        if not currency:
            raise forms.ValidationError("Currency is required.")
        return currency


class OfferForm(forms.ModelForm):
    class Meta:
        model = InternshipOffer
        fields = (
            "name",
            "offer_code",
            "campaign",
            "batch",
            "offer_type",
            "discount_type",
            "discount_value",
            "minimum_amount",
            "maximum_discount",
            "start_datetime",
            "end_datetime",
            "total_usage_limit",
            "per_student_limit",
            "auto_apply",
            "priority",
            "is_active",
        )
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "offer_code": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "e.g. EARLY500"}
            ),
            "campaign": forms.Select(attrs={"class": "form-select"}),
            "batch": forms.Select(attrs={"class": "form-select"}),
            "offer_type": forms.Select(attrs={"class": "form-select"}),
            "discount_type": forms.Select(attrs={"class": "form-select"}),
            "discount_value": forms.NumberInput(
                attrs={"class": "form-control", "min": 0, "step": "0.01"}
            ),
            "minimum_amount": forms.NumberInput(
                attrs={"class": "form-control", "min": 0, "step": "0.01"}
            ),
            "maximum_discount": forms.NumberInput(
                attrs={"class": "form-control", "min": 0, "step": "0.01"}
            ),
            "start_datetime": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "end_datetime": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "total_usage_limit": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "per_student_limit": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "auto_apply": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "priority": forms.NumberInput(attrs={"class": "form-control"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["campaign"].queryset = InternshipCampaign.objects.all().order_by(
            "display_start", "name"
        )
        self.fields["campaign"].required = False
        self.fields["campaign"].empty_label = "---------"
        self.fields["batch"].queryset = InternshipBatch.objects.all().order_by(
            "start_date", "name"
        )
        self.fields["batch"].required = False
        self.fields["batch"].empty_label = "---------"
        self.fields["maximum_discount"].required = False
        self.fields["total_usage_limit"].required = False
        self.fields["per_student_limit"].required = False

    def clean_offer_code(self):
        code = self.cleaned_data["offer_code"].strip().upper()
        if not code:
            raise forms.ValidationError("Offer code is required.")
        return code

    def clean(self):
        cleaned = super().clean()
        campaign = cleaned.get("campaign")
        batch = cleaned.get("batch")
        if not campaign and not batch:
            self.add_error(
                "campaign", "An offer must target a campaign or a batch."
            )
        if campaign and batch and batch.campaign_id != campaign.pk:
            self.add_error(
                "campaign", "The selected campaign does not match the batch's campaign."
            )
        return cleaned
