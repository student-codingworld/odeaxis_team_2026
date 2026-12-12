"""Internship application forms."""
from django import forms

from .models import InternshipApplication

MAX_DOC_SIZE = 5 * 1024 * 1024  # 5 MB
ALLOWED_EXTENSIONS = {"pdf", "doc", "docx", "odt", "jpg", "jpeg", "png"}
ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "image/jpeg",
    "image/png",
}


class ApplicationForm(forms.ModelForm):
    class Meta:
        model = InternshipApplication
        fields = ("statement", "supporting_document")
        widgets = {
            "statement": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 6,
                    "placeholder": "Why do you want to join this internship?",
                }
            ),
            "supporting_document": forms.ClearableFileInput(
                attrs={"class": "form-control", "accept": ".pdf,.doc,.docx,.odt,.jpg,.jpeg,.png"}
            ),
        }

    def clean_statement(self):
        statement = (self.cleaned_data.get("statement") or "").strip()
        if not statement:
            raise forms.ValidationError("A statement is required.")
        return statement

    def clean_supporting_document(self):
        document = self.cleaned_data.get("supporting_document")
        if not document:
            return document
        if getattr(document, "size", 0) > MAX_DOC_SIZE:
            raise forms.ValidationError("Document must be 5 MB or smaller.")
        name = getattr(document, "name", "") or ""
        extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if extension not in ALLOWED_EXTENSIONS:
            raise forms.ValidationError(
                "Allowed file types: PDF, DOC, DOCX, ODT, JPG, PNG."
            )
        content_type = getattr(document, "content_type", "")
        if content_type and content_type not in ALLOWED_CONTENT_TYPES:
            raise forms.ValidationError("File content type is not allowed.")
        return document


class ApplicationRejectForm(forms.Form):
    reason = forms.CharField(
        widget=forms.Textarea(
            attrs={"class": "form-control", "rows": 2, "placeholder": "Reason (shared with the student)"}
        )
    )


class ApplicationWaitlistForm(forms.Form):
    reason = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={"class": "form-control", "rows": 2, "placeholder": "Optional reason"}
        ),
    )
