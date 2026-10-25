"""Certificate template, issuance and revocation forms."""
from django import forms

from enrollments.models import Enrollment

from .models import CertificateTemplate
from .services import eligible_enrollments_queryset


class CertificateTemplateForm(forms.ModelForm):
    class Meta:
        model = CertificateTemplate
        fields = (
            "name",
            "template_code",
            "certificate_type",
            "title",
            "subtitle",
            "body_text",
            "footer_text",
            "background_image",
            "logo",
            "signature_image",
            "primary_color",
            "secondary_color",
            "text_color",
            "signatory_name",
            "signatory_designation",
            "organization_name",
            "show_program",
            "show_campaign",
            "show_batch",
            "show_duration",
            "show_score",
            "show_issue_date",
            "show_certificate_id",
            "show_qr",
            "page_orientation",
        )
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "template_code": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "e.g. INTERNSHIP-A4"}
            ),
            "certificate_type": forms.Select(attrs={"class": "form-select"}),
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "subtitle": forms.TextInput(attrs={"class": "form-control"}),
            "body_text": forms.Textarea(
                attrs={"class": "form-control", "rows": 4}
            ),
            "footer_text": forms.TextInput(attrs={"class": "form-control"}),
            "background_image": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "logo": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "signature_image": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "primary_color": forms.TextInput(attrs={"class": "form-control"}),
            "secondary_color": forms.TextInput(attrs={"class": "form-control"}),
            "text_color": forms.TextInput(attrs={"class": "form-control"}),
            "signatory_name": forms.TextInput(attrs={"class": "form-control"}),
            "signatory_designation": forms.TextInput(attrs={"class": "form-control"}),
            "organization_name": forms.TextInput(attrs={"class": "form-control"}),
            "show_program": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "show_campaign": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "show_batch": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "show_duration": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "show_score": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "show_issue_date": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "show_certificate_id": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "show_qr": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "page_orientation": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, **kwargs):
        supplied_initial = kwargs.get("initial", {})
        super().__init__(*args, **kwargs)
        if not self.instance.pk and not self.is_bound:
            defaults = {
                "title": "CERTIFICATE OF TRAINING",
                "body_text": (
                    "has successfully undergone training in {{program_name}} "
                    "at CodeAxis for {{duration_days}} days, from {{start_date}} "
                    "to {{end_date}}. During the "
                    "training period, the student received structured "
                    "instruction and practical exposure to relevant concepts, "
                    "tools, and technologies associated with the training "
                    "program. This certificate is issued in recognition of the "
                    "student's participation in and successful completion of "
                    "the stated training program."
                ),
                "footer_text": (
                    "We wish the student success in their future academic and "
                    "professional endeavors."
                ),
                "signatory_designation": "Authorized Signatory",
                "show_program": False,
                "show_campaign": False,
                "show_batch": False,
                "show_duration": False,
                "show_score": False,
            }
            for field_name, value in defaults.items():
                if field_name not in supplied_initial:
                    self.initial[field_name] = value

    def clean_template_code(self):
        code = self.cleaned_data["template_code"].strip().upper()
        if not code:
            raise forms.ValidationError("Template code is required.")
        qs = CertificateTemplate.objects.filter(template_code__iexact=code)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("This template code already exists.")
        return code


class CertificateIssueForm(forms.Form):
    enrollment = forms.ModelChoiceField(
        queryset=Enrollment.objects.none(),
        label="Eligible enrollment",
        help_text="Only enrollments that pass every eligibility check appear here.",
    )
    template = forms.ModelChoiceField(
        queryset=CertificateTemplate.objects.filter(content_status="ACTIVE"),
        label="Certificate template",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["enrollment"].queryset = eligible_enrollments_queryset()
        self.fields["enrollment"].widget.attrs["class"] = "form-select"
        self.fields["template"].widget.attrs["class"] = "form-select"


class CertificateRevokeForm(forms.Form):
    revocation_reason = forms.CharField(
        label="Revocation reason",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        help_text="Explain why this certificate is being revoked.",
    )
