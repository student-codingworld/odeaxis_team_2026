"""Ambassador Program models.

Minimum new schema for ambassador profiles, program status, referral
attribution, the reward ledger, withdrawal claims and ambassador
certificates. Existing student/enrollment/payment/certificate systems are
reused; no duplicate domain models are created here.
"""
import secrets
import string

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


def generate_referral_code() -> str:
    """Return a short, human-shareable, unique-enough referral code seed."""
    alphabet = string.ascii_uppercase + string.digits
    return "CA-AMB-" + "".join(secrets.choice(alphabet) for _ in range(8))


class AmbassadorCategory(models.TextChoices):
    STUDENT = "STUDENT_AMBASSADOR", "Student Ambassador"
    OTHER = "OTHER_AMBASSADOR", "Other Ambassador"


class AmbassadorStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    ACTIVE = "ACTIVE", "Active"
    SUSPENDED = "SUSPENDED", "Suspended"
    DEACTIVATED = "DEACTIVATED", "Deactivated"
    REJECTED = "REJECTED", "Rejected"


class PaymentMethod(models.TextChoices):
    UPI = "UPI", "UPI ID"
    BANK = "BANK", "Bank Account"


class RewardTransactionType(models.TextChoices):
    REFERRAL_REWARD = "REFERRAL_REWARD", "Referral reward"
    MILESTONE_BONUS = "MILESTONE_BONUS", "Milestone bonus"
    MANUAL_CREDIT = "MANUAL_CREDIT", "Manual credit"
    MANUAL_DEBIT = "MANUAL_DEBIT", "Manual debit"
    WITHDRAWAL_DEBIT = "WITHDRAWAL_DEBIT", "Withdrawal debit"
    REVERSAL = "REVERSAL", "Reversal"


class WithdrawalStatus(models.TextChoices):
    REQUESTED = "REQUESTED", "Requested"
    UNDER_REVIEW = "UNDER_REVIEW", "Under review"
    APPROVED = "APPROVED", "Approved for manual payment"
    PAID = "PAID", "Paid"
    REJECTED = "REJECTED", "Rejected"
    CANCELLED = "CANCELLED", "Cancelled"


class AmbassadorProfile(models.Model):
    """Public ambassador application linked to the existing User model."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ambassador_profile",
    )
    full_name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=20)
    category = models.CharField(
        max_length=30,
        choices=AmbassadorCategory.choices,
        blank=True,
        default="",
        help_text="Assigned server-side after verification; blank until then.",
    )
    status = models.CharField(
        max_length=20,
        choices=AmbassadorStatus.choices,
        default=AmbassadorStatus.PENDING,
    )
    status_reason = models.TextField(blank=True)
    payment_method = models.CharField(
        max_length=10,
        choices=PaymentMethod.choices,
    )
    upi_id = models.CharField(max_length=100, blank=True)
    bank_name = models.CharField(max_length=150, blank=True)
    account_holder_name = models.CharField(max_length=150, blank=True)
    account_number = models.CharField(max_length=34, blank=True)
    bank_ifsc = models.CharField(max_length=20, blank=True)
    has_qualifying_certificate = models.BooleanField(default=False)
    claimed_certificate_number = models.CharField(max_length=64, blank=True)
    verified_certificate = models.ForeignKey(
        "certificates.Certificate",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ambassador_applications",
    )
    needs_manual_review = models.BooleanField(default=False)
    referral_code = models.CharField(
        max_length=32,
        unique=True,
        null=True,
        blank=True,
        help_text="Permanent unique referral code, assigned on activation.",
    )
    activated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    activated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "ambassador profile"
        verbose_name_plural = "ambassador profiles"
        indexes = [
            models.Index(fields=["status", "category"]),
            models.Index(fields=["referral_code"]),
        ]

    def __str__(self):
        code = self.referral_code or "no code"
        return f"{self.full_name} ({code})"

    def clean(self):
        super().clean()
        if self.payment_method == PaymentMethod.UPI and not self.upi_id.strip():
            raise ValidationError({"upi_id": "A UPI ID is required when UPI is selected."})
        if self.payment_method == PaymentMethod.BANK:
            errors = {}
            for field in ("bank_name", "account_holder_name", "account_number", "bank_ifsc"):
                if not getattr(self, field, "").strip():
                    errors[field] = "This field is required for bank account payouts."
            if errors:
                raise ValidationError(errors)

    @property
    def is_eligible_for_new_referrals(self) -> bool:
        return (
            self.status == AmbassadorStatus.ACTIVE
            and bool(self.referral_code)
            and self.category in AmbassadorCategory.values
        )

    @property
    def display_category(self) -> str:
        return self.get_category_display() if self.category else "Unassigned"


class AmbassadorProgramConfig(models.Model):
    """Persistent program start/stop control (singleton row, pk=1)."""

    is_active = models.BooleanField(default=True)
    paused_reason = models.TextField(blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    changed_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "ambassador program configuration"
        verbose_name_plural = "ambassador program configuration"

    def __str__(self):
        state = "Active" if self.is_active else "Paused"
        return f"Ambassador Program ({state})"

    @classmethod
    def get_solo(cls) -> "AmbassadorProgramConfig":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Referral(models.Model):
    """Permanent attribution of a referred student to an ambassador."""

    class Status(models.TextChoices):
        REGISTERED = "REGISTERED", "Registered"
        APPROVAL_PENDING = "APPROVAL_PENDING", "Account approval pending"
        ACTIVATED = "ACTIVATED", "Student activated"
        ENROLLMENT_PENDING = "ENROLLMENT_PENDING", "Application or enrollment pending"
        ENROLLED = "ENROLLED", "Enrolled"
        PAYMENT_PENDING = "PAYMENT_PENDING", "Payment pending verification"
        PAYMENT_VERIFIED = "PAYMENT_VERIFIED", "Payment verified"
        PROJECT_PENDING = "PROJECT_PENDING", "Project pending"
        PROJECT_COMPLETED = "PROJECT_COMPLETED", "Project completed"
        EXAM_PENDING = "EXAM_PENDING", "Examination pending"
        EXAM_COMPLETED = "EXAM_COMPLETED", "Examination completed"
        CERTIFICATE_ISSUED = "CERTIFICATE_ISSUED", "Certificate issued"
        REWARD_PENDING = "REWARD_PENDING", "Reward pending"
        REWARD_CREDITED = "REWARD_CREDITED", "Reward credited"
        INELIGIBLE = "INELIGIBLE", "Ineligible or cancelled"

    ambassador = models.ForeignKey(
        AmbassadorProfile,
        on_delete=models.PROTECT,
        related_name="referrals",
    )
    student = models.OneToOneField(
        "students.StudentProfile",
        on_delete=models.PROTECT,
        related_name="ambassador_referral",
    )
    ambassador_category = models.CharField(
        max_length=30,
        choices=AmbassadorCategory.choices,
        help_text="Ambassador category snapshotted at attribution time.",
    )
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.REGISTERED,
    )
    referred_at = models.DateTimeField(default=timezone.now, db_index=True)
    reward_credited_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-referred_at"]
        verbose_name = "referral"
        verbose_name_plural = "referrals"
        indexes = [
            models.Index(fields=["ambassador", "status"]),
            models.Index(fields=["student"]),
        ]

    def __str__(self):
        return f"{self.ambassador.referral_code} -> {self.student.full_name}"


class RewardTransaction(models.Model):
    """Durable financial ledger row for ambassador rewards and adjustments."""

    ambassador = models.ForeignKey(
        AmbassadorProfile,
        on_delete=models.PROTECT,
        related_name="ledger_entries",
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
        help_text="Positive amount; direction is expressed by transaction_type.",
    )
    transaction_type = models.CharField(
        max_length=30,
        choices=RewardTransactionType.choices,
    )
    reason = models.TextField(blank=True)
    reward_tier = models.CharField(max_length=50, blank=True)
    referral = models.ForeignKey(
        Referral,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ledger_entries",
    )
    enrollment = models.ForeignKey(
        "enrollments.Enrollment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ambassador_ledger_entries",
    )
    payment = models.ForeignKey(
        "payments.Payment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ambassador_ledger_entries",
    )
    reference = models.CharField(max_length=64, unique=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "reward transaction"
        verbose_name_plural = "reward transactions"
        indexes = [
            models.Index(fields=["ambassador", "transaction_type"]),
            models.Index(fields=["referral", "transaction_type"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["referral", "transaction_type"],
                condition=models.Q(
                    transaction_type__in=("REFERRAL_REWARD", "MILESTONE_BONUS"),
                    referral__isnull=False,
                ),
                name="unique_referral_reward_per_type",
            ),
        ]

    def __str__(self):
        return f"{self.ambassador.referral_code} {self.transaction_type} {self.amount}"

    @property
    def is_credit(self) -> bool:
        return self.transaction_type in (
            RewardTransactionType.REFERRAL_REWARD,
            RewardTransactionType.MILESTONE_BONUS,
            RewardTransactionType.MANUAL_CREDIT,
            RewardTransactionType.REVERSAL,
        )

    @property
    def is_debit(self) -> bool:
        return self.transaction_type in (
            RewardTransactionType.MANUAL_DEBIT,
            RewardTransactionType.WITHDRAWAL_DEBIT,
        )


class WithdrawalClaim(models.Model):
    """Manual withdrawal claim tracking (email-initiated payouts)."""

    ambassador = models.ForeignKey(
        AmbassadorProfile,
        on_delete=models.PROTECT,
        related_name="withdrawal_claims",
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(200)],
    )
    status = models.CharField(
        max_length=20,
        choices=WithdrawalStatus.choices,
        default=WithdrawalStatus.REQUESTED,
    )
    reserved_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0.00,
        validators=[MinValueValidator(0)],
        help_text="Amount held against the balance while the claim is open.",
    )
    contact_email = models.EmailField(blank=True)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    review_reason = models.TextField(blank=True)
    payment_reference = models.CharField(max_length=120, blank=True)
    ledger_transaction = models.ForeignKey(
        RewardTransaction,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="withdrawal_claims",
    )
    requested_at = models.DateTimeField(default=timezone.now)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-requested_at"]
        verbose_name = "withdrawal claim"
        verbose_name_plural = "withdrawal claims"
        indexes = [
            models.Index(fields=["ambassador", "status"]),
            models.Index(fields=["status", "requested_at"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gte=200),
                name="withdrawal_claim_min_200",
            ),
        ]

    def __str__(self):
        return f"{self.ambassador.referral_code} ₹{self.amount} ({self.status})"


class AmbassadorCertificate(models.Model):
    """Ambassador milestone certificate (separate from intern certificates).

    The intern ``Certificate`` model requires a non-null enrollment FK, so
    ambassador certificates use this model while reusing the same
    ReportLab/Pillow/QR rendering stack and public-verification UX pattern.
    """

    class Status(models.TextChoices):
        VALID = "VALID", "Valid"
        REVOKED = "REVOKED", "Revoked"

    ambassador = models.ForeignKey(
        AmbassadorProfile,
        on_delete=models.PROTECT,
        related_name="certificates",
    )
    certificate_number = models.CharField(max_length=64, unique=True)
    verification_code = models.CharField(max_length=64, unique=True)
    milestone_count = models.PositiveIntegerField(
        default=6,
        help_text="Successful-referral milestone that triggered eligibility.",
    )
    ambassador_name_snapshot = models.CharField(max_length=150)
    category_snapshot = models.CharField(max_length=30)
    successful_referrals_snapshot = models.PositiveIntegerField(default=0)
    issue_date = models.DateField(default=timezone.localdate)
    pdf_file = models.FileField(
        upload_to="ambassador_certificates/pdf/",
        blank=True,
        null=True,
    )
    jpg_file = models.FileField(
        upload_to="ambassador_certificates/jpg/",
        blank=True,
        null=True,
    )
    qr_code = models.FileField(
        upload_to="ambassador_certificates/qr/",
        blank=True,
        null=True,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.VALID,
    )
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    issued_at = models.DateTimeField(default=timezone.now)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoke_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-issued_at"]
        verbose_name = "ambassador certificate"
        verbose_name_plural = "ambassador certificates"
        constraints = [
            models.UniqueConstraint(
                fields=["ambassador"],
                condition=models.Q(status="VALID"),
                name="unique_live_ambassador_certificate",
            ),
        ]

    def __str__(self):
        return f"{self.ambassador_name_snapshot} ({self.certificate_number})"

    @property
    def is_live(self) -> bool:
        return self.status == self.Status.VALID
