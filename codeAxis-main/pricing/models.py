"""Pricing and offers (spec section 9).

All monetary values are DecimalField. Price history is versioned: closing a
price sets ``effective_until`` and ``is_active=False`` so historical
calculations keep returning the price that was in force at that time.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q


class BatchPrice(models.Model):
    batch = models.ForeignKey(
        "campaigns.InternshipBatch",
        on_delete=models.CASCADE,
        related_name="prices",
    )
    currency = models.CharField(max_length=10, default="INR")
    original_price = models.DecimalField(max_digits=10, decimal_places=2)
    base_price = models.DecimalField(max_digits=10, decimal_places=2)
    is_free = models.BooleanField(default=False)
    effective_until = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "batch price"
        verbose_name_plural = "batch prices"
        constraints = [
            models.CheckConstraint(
                condition=Q(original_price__gte=0) & Q(base_price__gte=0),
                name="price_amounts_non_negative",
            ),
        ]

    def __str__(self):
        state = "active" if self.is_active else "closed"
        return f"{self.batch_id} {self.base_price} {self.currency} ({state})"

    def clean(self):
        super().clean()
        errors = {}
        if (
            self.original_price is not None
            and self.base_price is not None
            and self.base_price > self.original_price
        ):
            errors["base_price"] = "Base price cannot exceed the original price."
        if self.is_free and (
            (self.original_price or 0) != 0 or (self.base_price or 0) != 0
        ):
            errors["is_free"] = "A free batch must have zero prices."
        if errors:
            raise ValidationError(errors)


class InternshipOffer(models.Model):
    class OfferType(models.TextChoices):
        EARLY_BIRD = "EARLY_BIRD", "Early bird"
        PROMOTIONAL = "PROMOTIONAL", "Promotional"
        FESTIVAL = "FESTIVAL", "Festival"
        SPECIAL = "SPECIAL", "Special"
        COUPON = "COUPON", "Coupon"

    class DiscountType(models.TextChoices):
        FLAT = "FLAT", "Flat amount"
        PERCENTAGE = "PERCENTAGE", "Percentage"
        FIXED_PRICE = "FIXED_PRICE", "Fixed price"

    name = models.CharField(max_length=150)
    offer_code = models.CharField(max_length=30, unique=True)
    campaign = models.ForeignKey(
        "campaigns.InternshipCampaign",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="offers",
    )
    batch = models.ForeignKey(
        "campaigns.InternshipBatch",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="offers",
    )
    offer_type = models.CharField(
        max_length=20, choices=OfferType.choices, default=OfferType.PROMOTIONAL
    )
    discount_type = models.CharField(max_length=20, choices=DiscountType.choices)
    discount_value = models.DecimalField(max_digits=10, decimal_places=2)
    minimum_amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=0
    )
    maximum_discount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    start_datetime = models.DateTimeField()
    end_datetime = models.DateTimeField()
    total_usage_limit = models.PositiveIntegerField(null=True, blank=True)
    per_student_limit = models.PositiveIntegerField(null=True, blank=True)
    usage_count = models.PositiveIntegerField(default=0)
    auto_apply = models.BooleanField(default=False)
    priority = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-priority", "start_datetime", "name"]
        verbose_name = "internship offer"
        verbose_name_plural = "internship offers"
        constraints = [
            models.CheckConstraint(
                condition=Q(start_datetime__lt=F("end_datetime")),
                name="offer_datetime_window_ordered",
            ),
            models.CheckConstraint(
                condition=Q(discount_value__gt=0),
                name="offer_discount_value_positive",
            ),
            models.CheckConstraint(
                condition=Q(minimum_amount__gte=0),
                name="offer_minimum_amount_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(maximum_discount__isnull=True) | Q(maximum_discount__gte=0),
                name="offer_maximum_discount_non_negative",
            ),
        ]

    def __str__(self):
        return f"{self.offer_code} - {self.name}"

    def save(self, *args, **kwargs):
        self.offer_code = self.offer_code.strip().upper()
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        errors = {}
        if not self.campaign_id and not self.batch_id:
            errors["campaign"] = (
                "An offer must target a campaign or a batch."
            )
        if self.batch_id and self.campaign_id:
            batch_campaign_id = getattr(self.batch, "campaign_id", None)
            if batch_campaign_id != self.campaign_id:
                errors["campaign"] = (
                    "The selected campaign does not match the batch's campaign."
                )
        if (
            self.discount_type == self.DiscountType.PERCENTAGE
            and self.discount_value is not None
            and self.discount_value > 100
        ):
            errors["discount_value"] = "Percentage discount cannot exceed 100%."
        if (
            self.discount_value is not None
            and self.discount_value <= 0
        ):
            errors["discount_value"] = "Discount value must be greater than zero."
        if (
            self.start_datetime
            and self.end_datetime
            and self.start_datetime >= self.end_datetime
        ):
            errors["end_datetime"] = "End must be after the start."
        if errors:
            raise ValidationError(errors)
