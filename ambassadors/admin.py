"""Ambassador Program admin registrations."""
from django.contrib import admin

from .models import (
    AmbassadorCertificate,
    AmbassadorProgramConfig,
    AmbassadorProfile,
    Referral,
    RewardTransaction,
    WithdrawalClaim,
)


@admin.register(AmbassadorProfile)
class AmbassadorProfileAdmin(admin.ModelAdmin):
    list_display = (
        "full_name",
        "user",
        "category",
        "status",
        "referral_code",
        "payment_method",
        "created_at",
    )
    list_filter = ("status", "category", "payment_method")
    search_fields = ("full_name", "user__email", "referral_code", "phone_number")
    readonly_fields = ("referral_code", "created_at", "updated_at")


@admin.register(AmbassadorProgramConfig)
class AmbassadorProgramConfigAdmin(admin.ModelAdmin):
    list_display = ("is_active", "changed_at", "changed_by")
    readonly_fields = ("changed_at", "changed_by", "created_at", "updated_at")


@admin.register(Referral)
class ReferralAdmin(admin.ModelAdmin):
    list_display = ("ambassador", "student", "status", "ambassador_category", "referred_at")
    list_filter = ("status", "ambassador_category")
    search_fields = ("student__full_name", "ambassador__referral_code")


@admin.register(RewardTransaction)
class RewardTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "ambassador",
        "transaction_type",
        "amount",
        "reward_tier",
        "reference",
        "created_at",
    )
    list_filter = ("transaction_type",)
    search_fields = ("reference", "ambassador__referral_code", "reason")
    readonly_fields = ("reference", "created_at")


@admin.register(WithdrawalClaim)
class WithdrawalClaimAdmin(admin.ModelAdmin):
    list_display = ("ambassador", "amount", "status", "requested_at", "paid_at")
    list_filter = ("status",)
    search_fields = ("ambassador__referral_code", "payment_reference")


@admin.register(AmbassadorCertificate)
class AmbassadorCertificateAdmin(admin.ModelAdmin):
    list_display = (
        "ambassador_name_snapshot",
        "certificate_number",
        "successful_referrals_snapshot",
        "status",
        "issue_date",
    )
    list_filter = ("status",)
    search_fields = ("certificate_number", "ambassador_name_snapshot")
    readonly_fields = ("certificate_number", "verification_code", "issue_date")
