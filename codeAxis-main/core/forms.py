"""Forms for the public site."""
from django import forms

from .models import ContactMessage


class ContactForm(forms.ModelForm):
    """Contact form with human-friendly widgets and error messages."""

    class Meta:
        model = ContactMessage
        fields = ("name", "email", "subject", "message")
        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Your name",
                    "autocomplete": "name",
                }
            ),
            "email": forms.EmailInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "you@example.com",
                    "autocomplete": "email",
                }
            ),
            "subject": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Subject"}
            ),
            "message": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 5,
                    "placeholder": "How can we help?",
                }
            ),
        }
        error_messages = {
            "name": {"required": "Please tell us your name."},
            "email": {"required": "Please provide an email so we can reply."},
            "subject": {"required": "Please add a short subject."},
            "message": {"required": "Please write your message."},
        }


class ContactReplyForm(forms.Form):
    """Administrator's plain-text response to a submitted contact query."""

    reply = forms.CharField(
        label="Reply",
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 8,
                "placeholder": "Write your reply",
            }
        ),
    )
