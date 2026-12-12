"""Certificate template, issuance and revocation forms."""
from copy import deepcopy

from django import forms

from enrollments.models import Enrollment

from .layouts import FIELD_TOKENS, IMAGE_NAMES, TEXT_ALIGNMENTS, default_pdf_layout
from .models import CertificateTemplate
from .services import eligible_enrollments_queryset


class CertificateTemplateForm(forms.ModelForm):
    remove_pdf_template = forms.BooleanField(
        label="Remove the uploaded PDF background",
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    POSITION_LABELS = {
        "student_name": "Student name",
        "program_name": "Program name",
        "campaign_name": "Campaign name",
        "batch_name": "Batch name",
        "duration": "Duration",
        "issue_date": "Issue date",
        "certificate_number": "Certificate number",
        "logo": "Logo",
        "signature": "Signature",
        "qr": "QR code",
    }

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
            "pdf_template",
            "pdf_font_family",
            "pdf_font_style",
            "pdf_font_size",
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
            "pdf_template": forms.FileInput(attrs={"class": "form-control"}),
            "pdf_font_family": forms.Select(attrs={"class": "form-select"}),
            "pdf_font_style": forms.Select(attrs={"class": "form-select"}),
            "pdf_font_size": forms.NumberInput(
                attrs={"class": "form-control", "min": 6, "max": 96}
            ),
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
        self.fields["pdf_font_family"].required = False
        self.fields["pdf_font_style"].required = False
        self.fields["pdf_font_size"].required = False
        if not self.instance.pk or not self.instance.pdf_template:
            self.fields.pop("remove_pdf_template")
        current_layout = deepcopy(self.instance.pdf_layout or default_pdf_layout())
        default_layout = default_pdf_layout()

        for token in FIELD_TOKENS:
            position = current_layout.get("fields", {}).get(
                token, default_layout["fields"][token]
            )
            for coordinate in ("x", "y", "font_size"):
                name = f"layout_{token}_{coordinate}"
                self.fields[name] = forms.FloatField(
                    label=(
                        f"{self.POSITION_LABELS[token]} - font size (pt)"
                        if coordinate == "font_size"
                        else f"{self.POSITION_LABELS[token]} - {coordinate.upper()} (%)"
                    ),
                    required=False,
                    min_value=6 if coordinate == "font_size" else 0,
                    max_value=96 if coordinate == "font_size" else 100,
                    initial=position.get(coordinate),
                    widget=forms.NumberInput(
                        attrs={
                            "class": "form-control",
                            "min": 6 if coordinate == "font_size" else 0,
                            "max": 96 if coordinate == "font_size" else 100,
                            "step": "any",
                        }
                    ),
                    help_text=(
                        "Font size in points."
                        if coordinate == "font_size"
                        else "Position measured from the page's top-left corner."
                    ),
                )
            align_name = f"layout_{token}_alignment"
            self.fields[align_name] = forms.ChoiceField(
                label=f"{self.POSITION_LABELS[token]} - alignment",
                choices=[(value, value.title()) for value in sorted(TEXT_ALIGNMENTS)],
                required=False,
                initial=position.get("alignment", "center"),
                widget=forms.Select(attrs={"class": "form-select"}),
            )

        for image_name in IMAGE_NAMES:
            position = current_layout.get("images", {}).get(
                image_name, default_layout["images"][image_name]
            )
            for coordinate in ("x", "y", "width", "height"):
                name = f"layout_{image_name}_{coordinate}"
                self.fields[name] = forms.FloatField(
                    label=f"{self.POSITION_LABELS[image_name]} - {coordinate} (%)",
                    required=False,
                    min_value=0,
                    max_value=100,
                    initial=position.get(coordinate),
                    widget=forms.NumberInput(
                        attrs={
                            "class": "form-control",
                            "min": 0,
                            "max": 100,
                            "step": "any",
                        }
                    ),
                    help_text="Size and position are percentages of the page.",
                )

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

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("remove_pdf_template"):
            cleaned_data["pdf_template"] = False
            self.instance.pdf_template = False
        default_layout = default_pdf_layout()
        layout = deepcopy(self.instance.pdf_layout or default_layout)

        for field_name in ("pdf_font_family", "pdf_font_style", "pdf_font_size"):
            if not cleaned_data.get(field_name):
                cleaned_data[field_name] = self.instance._meta.get_field(
                    field_name
                ).get_default()

        for token in FIELD_TOKENS:
            position = layout["fields"].setdefault(
                token, deepcopy(default_layout["fields"][token])
            )
            for coordinate in ("x", "y", "font_size"):
                key = f"layout_{token}_{coordinate}"
                value = cleaned_data.get(key)
                if value is not None:
                    position[coordinate] = value
            alignment = cleaned_data.get(f"layout_{token}_alignment")
            if alignment:
                position["alignment"] = alignment

        for image_name in IMAGE_NAMES:
            position = layout["images"].setdefault(
                image_name, deepcopy(default_layout["images"][image_name])
            )
            for coordinate in ("x", "y", "width", "height"):
                value = cleaned_data.get(f"layout_{image_name}_{coordinate}")
                if value is not None:
                    position[coordinate] = value

        self.instance.pdf_layout = layout
        return cleaned_data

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

    def clean_pdf_template(self):
        uploaded_file = self.cleaned_data.get("pdf_template")
        if uploaded_file:
            from .validators import validate_certificate_template_pdf

            validate_certificate_template_pdf(uploaded_file)
        return uploaded_file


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
