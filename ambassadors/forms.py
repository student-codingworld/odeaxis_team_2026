"""Ambassador Program forms."""
from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model

from .models import AmbassadorProfile, PaymentMethod, WithdrawalClaim

User = get_user_model()


class AmbassadorRegistrationForm(forms.Form):
    """Public ambassador registration (separate from student registration)."""

    full_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "name"}),
    )
    phone_number = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "tel"}),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"class": "form-control", "autocomplete": "email"}),
    )
    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "username"}),
    )
    password1 = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Confirm password",
        strip=False,
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}),
    )
    payment_method = forms.ChoiceField(
        choices=PaymentMethod.choices,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    upi_id = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "yourname@upi"}
        ),
    )
    bank_name = forms.CharField(
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    account_holder_name = forms.CharField(
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    account_number = forms.CharField(
        max_length=34,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
    )
    bank_ifsc = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
    )
    has_qualifying_certificate = forms.ChoiceField(
        choices=(("no", "No"), ("yes", "Yes")),
        label="Do you already have a qualifying CodeAxis certificate?",
        widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
        initial="no",
    )
    claimed_certificate_number = forms.CharField(
        max_length=64,
        required=False,
        label="Qualifying certificate number",
        help_text="Enter the certificate number exactly as shown on your CodeAxis certificate.",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "An account with this email address already exists."
            )
        return email

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("An account with this username already exists.")
        return username

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("password1") and cleaned.get("password2"):
            if cleaned["password1"] != cleaned["password2"]:
                self.add_error("password2", "The two password fields did not match.")

        method = cleaned.get("payment_method")
        if method == PaymentMethod.UPI:
            if not (cleaned.get("upi_id") or "").strip():
                self.add_error("upi_id", "A UPI ID is required when UPI is selected.")
            cleaned["bank_name"] = ""
            cleaned["account_holder_name"] = ""
            cleaned["account_number"] = ""
            cleaned["bank_ifsc"] = ""
        elif method == PaymentMethod.BANK:
            cleaned["upi_id"] = ""
            for field, label in (
                ("bank_name", "Bank name"),
                ("account_holder_name", "Account holder name"),
                ("account_number", "Account number"),
                ("bank_ifsc", "IFSC code"),
            ):
                if not (cleaned.get(field) or "").strip():
                    self.add_error(field, f"{label} is required when Bank Account is selected.")

        if cleaned.get("has_qualifying_certificate") == "yes":
            if not (cleaned.get("claimed_certificate_number") or "").strip():
                self.add_error(
                    "claimed_certificate_number",
                    "Please enter your certificate number so we can verify the Other Ambassador category.",
                )
        return cleaned


class WithdrawalClaimForm(forms.ModelForm):
    class Meta:
        model = WithdrawalClaim
        fields = ("amount", "contact_email")
        widgets = {
            "amount": forms.NumberInput(
                attrs={"class": "form-control", "min": "200", "step": "0.01"}
            ),
            "contact_email": forms.EmailInput(attrs={"class": "form-control"}),
        }

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount is not None and amount < Decimal("200"):
            raise forms.ValidationError("Minimum withdrawal claim is ₹200.")
        return amount


class ManualAdjustmentForm(forms.Form):
    ambassador = forms.ModelChoiceField(
        queryset=AmbassadorProfile.objects.filter(status="ACTIVE").order_by("full_name"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    adjustment_type = forms.ChoiceField(
        choices=(
            ("MANUAL_CREDIT", "Credit (increase balance)"),
            ("MANUAL_DEBIT", "Debit (decrease balance)"),
        ),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    amount = forms.DecimalField(
        min_value=Decimal("0.01"),
        max_digits=10,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "0.01", "step": "0.01"}),
    )
    reason = forms.CharField(
        max_length=500,
        widget=forms.TextInput(attrs={"class": "form-control"}),
        help_text="Mandatory reason recorded in the audit trail.",
    )


class ProgramStatusForm(forms.Form):
    action = forms.ChoiceField(
        choices=(("activate", "Start / resume program"), ("pause", "Pause program")),
        widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
    )
    reason = forms.CharField(
        max_length=500,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
        help_text="Optional when starting; required when pausing.",
    )

    def clean(self):
        cleaned = super().clean()
        action = cleaned.get("action")
        reason = (cleaned.get("reason") or "").strip()
        if action == "pause" and not reason:
            self.add_error("reason", "A reason is required when pausing the program.")
        return cleaned


class CategoryAssignForm(forms.Form):
    category = forms.ChoiceField(
        choices=AmbassadorProfile._meta.get_field("category").choices,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
