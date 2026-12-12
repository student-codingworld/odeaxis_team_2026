"""Price lookup, versioned price changes, offer eligibility and
price calculation (spec section 9).

Rules enforced here:
- no active offer -> configured (original/base) pricing is used
- future offers do not apply, expired offers do not apply
- inactive offers do not apply
- final price can never be negative
- percentage discount can never exceed 100%
- total usage limit is enforced
- historical price versions stay queryable (snapshots in time)
"""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from audit.services import log_audit

from .models import BatchPrice, InternshipOffer

TWO_PLACES = Decimal("0.01")


class PriceNotConfigured(Exception):
    """Raised when a batch has no price in force."""


@dataclass(frozen=True)
class PriceQuote:
    """Result of a price calculation for one batch at one point in time."""

    currency: str
    original_price: Decimal
    base_price: Decimal
    discount_amount: Decimal
    final_price: Decimal
    is_free: bool
    offer: InternshipOffer | None = None

    @property
    def offer_name(self) -> str:
        return self.offer.name if self.offer else ""

    @property
    def offer_code(self) -> str:
        return self.offer.offer_code if self.offer else ""


def _money(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def get_active_price(
    batch, at: datetime | None = None, *, current_only: bool = False
) -> BatchPrice | None:
    """Return the price version that was in force at ``at`` (default now).

    A version is in force from its creation until ``effective_until``. The
    latest matching version wins. ``current_only`` additionally requires the
    version to be flagged ``is_active`` (the open version).
    """
    at = at or timezone.now()
    qs = (
        BatchPrice.objects.filter(batch=batch, created_at__lte=at)
        .filter(Q(effective_until__isnull=True) | Q(effective_until__gt=at))
        .order_by("-created_at")
    )
    if current_only:
        qs = qs.filter(is_active=True)
    return qs.first()


@transaction.atomic
def set_batch_price(
    batch,
    *,
    currency: str,
    original_price: Decimal,
    base_price: Decimal,
    is_free: bool,
    actor=None,
    request=None,
) -> BatchPrice:
    """Create a new price version and close the previous one, preserving
    price history (audit: price changes)."""
    candidate = BatchPrice(
        batch=batch,
        currency=currency,
        original_price=original_price,
        base_price=base_price,
        is_free=is_free,
    )
    candidate.full_clean()

    previous = get_active_price(batch, current_only=True)
    old_value = None
    if previous:
        old_value = {
            "original_price": str(previous.original_price),
            "base_price": str(previous.base_price),
            "currency": previous.currency,
            "is_free": previous.is_free,
        }
        previous.is_active = False
        previous.effective_until = timezone.now()
        previous.save(update_fields=["is_active", "effective_until", "updated_at"])

    candidate.save()

    log_audit(
        action="PRICE_CHANGED" if previous else "PRICE_CREATED",
        request=request,
        user=actor,
        entity=candidate,
        description=(
            f"Price for batch '{batch.name}' set to "
            f"{base_price} {currency} (original {original_price})."
        ),
        old_value=old_value,
        new_value={
            "original_price": str(original_price),
            "base_price": str(base_price),
            "currency": currency,
            "is_free": is_free,
        },
    )
    return candidate


def is_offer_eligible(
    offer: InternshipOffer,
    *,
    at: datetime | None = None,
    batch=None,
    student=None,
) -> tuple[bool, str]:
    """Check a single offer against the spec rules. Returns (eligible, code)."""
    at = at or timezone.now()
    if not offer.is_active:
        return False, "INACTIVE"
    if at < offer.start_datetime:
        return False, "NOT_STARTED"
    if at > offer.end_datetime:
        return False, "EXPIRED"
    if offer.total_usage_limit is not None and offer.usage_count >= offer.total_usage_limit:
        return False, "USAGE_LIMIT_REACHED"
    if batch is not None:
        scoped_to_batch = offer.batch_id == batch.pk
        scoped_to_campaign = (
            offer.batch_id is None
            and offer.campaign_id is not None
            and offer.campaign_id == batch.campaign_id
        )
        if not (scoped_to_batch or scoped_to_campaign):
            return False, "OUT_OF_SCOPE"
    if student is not None and offer.per_student_limit is not None:
        used = _per_student_usage(offer, student)
        if used >= offer.per_student_limit:
            return False, "PER_STUDENT_LIMIT_REACHED"
    return True, "ELIGIBLE"


def _per_student_usage(offer: InternshipOffer, student) -> int:
    """Per-student usage counter, counted from confirmed enrollments that
    used this offer (the ``Enrollment.offer`` link added in Phase 5)."""
    from django.apps import apps

    try:
        Enrollment = apps.get_model("enrollments", "Enrollment")
    except LookupError:
        return 0
    return Enrollment.objects.filter(offer=offer, student=student).count()


def find_eligible_offers(
    batch,
    *,
    at: datetime | None = None,
    student=None,
    auto_apply: bool = True,
) -> list[InternshipOffer]:
    """Eligible offers in scope for a batch, best priority first."""
    at = at or timezone.now()
    campaign = batch.campaign
    scope = Q(batch=batch) | Q(batch__isnull=True, campaign=campaign)
    offers = (
        InternshipOffer.objects.filter(scope)
        .select_related("campaign", "batch")
        .order_by("-priority", "start_datetime", "name")
    )
    if auto_apply:
        offers = offers.filter(auto_apply=True)
    return [offer for offer in offers if is_offer_eligible(offer, at=at, batch=batch, student=student)[0]]


def get_offer_by_code(
    code: str, batch, *, at: datetime | None = None, student=None
) -> InternshipOffer:
    """Manually applied (coupon) lookup. Raises ValueError when the code is
    unknown, out of scope or not currently eligible."""
    at = at or timezone.now()
    code = (code or "").strip().upper()
    try:
        offer = InternshipOffer.objects.get(offer_code=code)
    except InternshipOffer.DoesNotExist:
        raise ValueError("That offer code does not exist.")
    eligible, reason = is_offer_eligible(offer, at=at, batch=batch, student=student)
    if not eligible:
        raise ValueError(f"That offer code cannot be used ({reason.lower()}).")
    return offer


def _discount_for(offer: InternshipOffer, base_price: Decimal) -> Decimal:
    """Discount amount for an offer against ``base_price`` (never negative)."""
    if base_price <= 0:
        return Decimal("0.00")
    if offer.discount_type == InternshipOffer.DiscountType.FLAT:
        discount = offer.discount_value
    elif offer.discount_type == InternshipOffer.DiscountType.PERCENTAGE:
        percent = offer.discount_value
        if percent > 100:
            percent = Decimal("100")
        discount = _money(base_price * percent / Decimal("100"))
        if offer.maximum_discount is not None and discount > offer.maximum_discount:
            discount = offer.maximum_discount
    else:  # FIXED_PRICE: the learner pays exactly discount_value
        discount = base_price - offer.discount_value
    if discount < 0:
        discount = Decimal("0.00")
    if discount > base_price:
        discount = base_price
    return _money(discount)


def calculate_price(
    batch,
    *,
    at: datetime | None = None,
    student=None,
    offer: InternshipOffer | None = None,
    offer_code: str | None = None,
) -> PriceQuote:
    """Calculate the final price for a batch at ``at``.

    Offer selection order: explicit ``offer_code`` (manual coupon), then an
    explicitly passed ``offer``, then the highest-priority eligible
    auto-apply offer. With no eligible offer the configured price is used
    unchanged (original-price fallback). Raises ``PriceNotConfigured`` when
    the batch has no price in force.
    """
    at = at or timezone.now()
    price = get_active_price(batch, at=at)
    if price is None:
        raise PriceNotConfigured(
            f"No price has been configured for batch '{batch.name}'."
        )

    original = _money(price.original_price)
    base = _money(price.base_price)
    currency = price.currency

    if price.is_free:
        return PriceQuote(
            currency=currency,
            original_price=Decimal("0.00"),
            base_price=Decimal("0.00"),
            discount_amount=Decimal("0.00"),
            final_price=Decimal("0.00"),
            is_free=True,
        )

    selected: InternshipOffer | None = None
    if offer_code:
        selected = get_offer_by_code(offer_code, batch, at=at, student=student)
    elif offer is not None:
        eligible, _reason = is_offer_eligible(
            offer, at=at, batch=batch, student=student
        )
        selected = offer if eligible else None
    else:
        for candidate in find_eligible_offers(batch, at=at, student=student):
            selected = candidate
            break

    discount = Decimal("0.00")
    if selected is not None:
        if base >= selected.minimum_amount:
            discount = _discount_for(selected, base)
        # else: minimum not met -> configured price (original fallback)

    final = _money(base - discount)
    if final < 0:
        final = Decimal("0.00")

    return PriceQuote(
        currency=currency,
        original_price=original,
        base_price=base,
        discount_amount=discount,
        final_price=final,
        is_free=False,
        offer=selected if discount > 0 else None,
    )
