"""Payment forms: proof submission and administrator rejection."""
from django import forms

from .models import Payment
from .services import PROOF_MAX_SIZE_MB


class PaymentProofForm(forms.Form):
    """Student proof upload. The server decides the amount due; the student
    may overpay but never underpay."""

    transaction_id = forms.CharField(
        max_length=100,
        label="Transaction reference",
        help_text="The transaction/reference ID from your payment.",
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "e.g. UPI123456789"}
        ),
    )
    payment_method = forms.ChoiceField(
        choices=Payment.Method.choices,
        label="Payment method",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    payment_reference = forms.CharField(
        max_length=100,
        required=False,
        label="Additional reference (optional)",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    payment_proof = forms.FileField(
        label="Payment proof",
        help_text=f"Screenshot or receipt (PDF/JPG/PNG, max {PROOF_MAX_SIZE_MB} MB).",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )
    amount_paid = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        min_value=0,
        label="Amount paid",
        help_text="Leave blank to pay the exact amount due.",
        widget=forms.NumberInput(
            attrs={"class": "form-control", "min": 0, "step": "0.01"}
        ),
    )


class PaymentRejectForm(forms.Form):
    rejection_reason = forms.CharField(
        label="Rejection reason",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        help_text="Explain what is wrong with the proof; the student can correct it.",
    )
