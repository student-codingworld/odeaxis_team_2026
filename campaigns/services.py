"""Campaign lifecycle, capacity and enrollment-eligibility services.

All functions are timezone-aware and accept ``at`` so they can be tested
for any point in time without freezing the clock.
"""
from dataclasses import dataclass
from datetime import datetime

from django.apps import apps
from django.db import transaction
from django.utils import timezone

from audit.services import log_audit

from .models import InternshipBatch, InternshipCampaign


def calculate_campaign_status(
    campaign: InternshipCampaign, at: datetime | None = None
) -> str:
    """Derive the lifecycle status from flags and dates (spec section 8)."""
    at = at or timezone.now()
    if campaign.is_cancelled:
        return InternshipCampaign.Status.CANCELLED
    if not campaign.is_published:
        return InternshipCampaign.Status.DRAFT
    if at < campaign.display_start:
        return InternshipCampaign.Status.SCHEDULED
    if at > campaign.display_end:
        return InternshipCampaign.Status.COMPLETED
    if at <= campaign.registration_end:
        if at >= campaign.registration_start:
            return InternshipCampaign.Status.REGISTRATION_OPEN
        return InternshipCampaign.Status.SCHEDULED
    # Display window open, registration window over.
    started = campaign.batches.filter(start_date__lte=at).exists()
    return (
        InternshipCampaign.Status.IN_PROGRESS
        if started
        else InternshipCampaign.Status.REGISTRATION_CLOSED
    )


def refresh_campaign_status(campaign: InternshipCampaign) -> str:
    """Persist the derived status if it changed. Returns the status."""
    status = calculate_campaign_status(campaign)
    if campaign.status != status:
        InternshipCampaign.objects.filter(pk=campaign.pk).update(status=status)
        campaign.status = status
    return status


def refresh_all_campaign_statuses() -> None:
    """Recompute stored statuses for every campaign (used by list views)."""
    for campaign in InternshipCampaign.objects.all():
        refresh_campaign_status(campaign)


def set_campaign_published(
    campaign: InternshipCampaign, published: bool, *, actor=None, request=None
) -> InternshipCampaign:
    """Publish or unpublish a campaign (audit: campaign publication)."""
    if campaign.is_published == published:
        raise ValueError(
            "Campaign is already published." if published else "Campaign is not published."
        )
    if published:
        if campaign.is_cancelled:
            raise ValueError("A cancelled campaign cannot be published.")
        now = timezone.now()
        if campaign.display_end < now:
            raise ValueError("The display window has already ended.")
    old_value = {"is_published": campaign.is_published}
    campaign.is_published = published
    if not published:
        campaign.registration_paused = False
    campaign.save()

    log_audit(
        action="CAMPAIGN_PUBLISHED" if published else "CAMPAIGN_UNPUBLISHED",
        request=request,
        user=actor,
        entity=campaign,
        description=(
            f"Campaign '{campaign.name}' "
            f"{'published' if published else 'unpublished'}."
        ),
        old_value=old_value,
        new_value={"is_published": published, "status": campaign.status},
    )
    return campaign


def set_registration_paused(
    campaign: InternshipCampaign, paused: bool, *, actor=None, request=None
) -> InternshipCampaign:
    """Pause or resume registration for a campaign."""
    if campaign.registration_paused == paused:
        raise ValueError(
            "Registration is already paused." if paused else "Registration is not paused."
        )
    if paused and not campaign.is_published:
        raise ValueError("Only published campaigns can pause registration.")
    old_value = {"registration_paused": campaign.registration_paused}
    campaign.registration_paused = paused
    campaign.save()

    log_audit(
        action="CAMPAIGN_REGISTRATION_PAUSED" if paused else "CAMPAIGN_REGISTRATION_RESUMED",
        request=request,
        user=actor,
        entity=campaign,
        description=(
            f"Registration {'paused' if paused else 'resumed'} "
            f"for campaign '{campaign.name}'."
        ),
        old_value=old_value,
        new_value={"registration_paused": paused},
    )
    return campaign


def duplicate_campaign(
    campaign: InternshipCampaign, *, actor=None, request=None
) -> InternshipCampaign:
    """Duplicate a campaign as an unpublished draft, including its batches
    and their current prices. Offers are not copied (they are commercial
    one-offs)."""
    with transaction.atomic():
        base_code = campaign.campaign_code[:20]
        code = f"{base_code}-COPY"
        suffix = 2
        while InternshipCampaign.objects.filter(campaign_code=code).exists():
            code = f"{base_code}-COPY-{suffix}"
            suffix += 1

        copy = InternshipCampaign.objects.create(
            name=f"{campaign.name} (Copy)",
            campaign_code=code,
            campaign_type=campaign.campaign_type,
            short_description=campaign.short_description,
            full_description=campaign.full_description,
            display_start=campaign.display_start,
            display_end=campaign.display_end,
            registration_start=campaign.registration_start,
            registration_end=campaign.registration_end,
            is_featured=False,
            is_published=False,
            registration_paused=False,
            is_cancelled=False,
            cancellation_reason="",
            created_by=actor,
        )

        for batch in campaign.batches.all():
            batch_base = batch.batch_code[:20]
            batch_code = f"{batch_base}-COPY"
            suffix = 2
            while InternshipBatch.objects.filter(batch_code=batch_code).exists():
                batch_code = f"{batch_base}-COPY-{suffix}"
                suffix += 1
            batch_copy = InternshipBatch.objects.create(
                campaign=copy,
                program=batch.program,
                batch_code=batch_code,
                name=batch.name,
                description=batch.description,
                start_date=batch.start_date,
                end_date=batch.end_date,
                registration_start=batch.registration_start,
                registration_end=batch.registration_end,
                maximum_students=batch.maximum_students,
                allow_waitlist=batch.allow_waitlist,
                status=batch.status,
                is_active=batch.is_active,
            )
            current_price = batch.prices.filter(is_active=True).first()
            if current_price:
                from pricing.models import BatchPrice

                BatchPrice.objects.create(
                    batch=batch_copy,
                    currency=current_price.currency,
                    original_price=current_price.original_price,
                    base_price=current_price.base_price,
                    is_free=current_price.is_free,
                )

    log_audit(
        action="CAMPAIGN_DUPLICATED",
        request=request,
        user=actor,
        entity=copy,
        description=f"Campaign '{campaign.name}' duplicated as '{copy.name}'.",
        old_value={"campaign_code": campaign.campaign_code},
        new_value={"campaign_code": copy.campaign_code},
    )
    return copy


def enrolled_count(batch: InternshipBatch) -> int:
    """Seat-holding enrollment count for capacity checks.

    Only ACTIVE/COMPLETED enrollments hold a seat (withdrawn and cancelled
    ones release it). Uses the enrollments app once it exists (Phase 5);
    until then a batch simply has no enrollments.
    """
    try:
        Enrollment = apps.get_model("enrollments", "Enrollment")
    except LookupError:
        return 0
    from enrollments.models import SEAT_HOLDING_STATUSES

    return Enrollment.objects.filter(
        batch=batch, status__in=SEAT_HOLDING_STATUSES
    ).count()


def remaining_capacity(batch: InternshipBatch) -> int:
    return max(batch.maximum_students - enrolled_count(batch), 0)


@dataclass(frozen=True)
class EligibilityResult:
    """Why a (batch) enrollment is allowed or blocked."""

    allowed: bool
    code: str
    reason: str
    waitlist_available: bool = False


def batch_enrollment_eligibility(
    batch: InternshipBatch,
    at: datetime | None = None,
    *,
    enforce_registration_window: bool = True,
) -> EligibilityResult:
    """Spec section 8: block enrollment when registration has not opened,
    registration has closed, the batch is full, the batch/program is
    inactive, or the campaign is unpublished/paused/cancelled.

    ``enforce_registration_window=False`` lets administrators confirm an
    enrollment for an already-submitted application after the registration
    window has closed (capacity and active-state checks still apply).
    """
    at = at or timezone.now()
    campaign = batch.campaign
    program = batch.program

    if not batch.is_active:
        return EligibilityResult(False, "BATCH_INACTIVE", "This batch is not active.")
    if batch.status == InternshipBatch.Status.CANCELLED:
        return EligibilityResult(False, "BATCH_CANCELLED", "This batch is cancelled.")
    if not program.is_active:
        return EligibilityResult(
            False, "PROGRAM_INACTIVE", "The program for this batch is inactive."
        )
    if campaign.is_cancelled:
        return EligibilityResult(
            False, "CAMPAIGN_CANCELLED", "This campaign has been cancelled."
        )
    if not campaign.is_published:
        return EligibilityResult(
            False, "CAMPAIGN_UNPUBLISHED", "This campaign is not published."
        )
    if campaign.registration_paused:
        return EligibilityResult(
            False, "REGISTRATION_PAUSED", "Registration is currently paused."
        )

    if enforce_registration_window:
        registration_start = batch.registration_start or campaign.registration_start
        registration_end = batch.registration_end or campaign.registration_end
        if at < registration_start:
            return EligibilityResult(
                False, "REGISTRATION_NOT_OPEN", "Registration has not opened yet."
            )
        if at > registration_end:
            return EligibilityResult(
                False, "REGISTRATION_CLOSED", "Registration has closed."
            )

    if remaining_capacity(batch) <= 0:
        if batch.allow_waitlist:
            return EligibilityResult(
                False,
                "BATCH_FULL",
                "This batch is full. Waitlist entries are available.",
                waitlist_available=True,
            )
        return EligibilityResult(False, "BATCH_FULL", "This batch is full.")

    return EligibilityResult(True, "ELIGIBLE", "Registration is open.")
