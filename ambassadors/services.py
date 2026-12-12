"""Ambassador Program services.

Reusable business rules: registration, category verification, referral
attribution, successful-referral calculation, idempotent reward processing,
ledger balance, withdrawal claims, program control and ambassador
certificates. Keep views thin; call these from views and from integration
hooks in payments/projects/examinations.
"""
import logging
import secrets
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from audit.services import log_audit
from notifications.services import WorkflowEvent, emit_workflow_event

from . import policy
from .models import (
    AmbassadorCertificate,
    AmbassadorCategory,
    AmbassadorProgramConfig,
    AmbassadorProfile,
    AmbassadorStatus,
    PaymentMethod,
    Referral,
    RewardTransaction,
    RewardTransactionType,
    WithdrawalClaim,
    WithdrawalStatus,
    generate_referral_code,
)

logger = logging.getLogger(__name__)

AMBASSADOR_ROLES = ("AMBASSADOR",)
AMBASSADOR_MANAGER_ROLES = ("SUPER_ADMINISTRATOR", "AMBASSADOR_MANAGER")


# ---------------------------------------------------------------------------
# Program status
# ---------------------------------------------------------------------------

def program_is_active() -> bool:
    return AmbassadorProgramConfig.get_solo().is_active


def set_program_status(*, is_active: bool, reason: str = "", actor=None, request=None) -> AmbassadorProgramConfig:
    config = AmbassadorProgramConfig.get_solo()
    old = config.is_active
    config.is_active = is_active
    config.paused_reason = reason if not is_active else ""
    config.changed_by = actor
    config.changed_at = timezone.now()
    config.save(update_fields=["is_active", "paused_reason", "changed_by", "changed_at", "updated_at"])
    log_audit(
        action="AMBASSADOR_PROGRAM_ACTIVATED" if is_active else "AMBASSADOR_PROGRAM_PAUSED",
        request=request,
        user=actor,
        entity=config,
        description=(
            f"Ambassador program {'activated' if is_active else 'paused'}."
            + (f" Reason: {reason}" if reason else "")
        ),
        old_value={"is_active": old},
        new_value={"is_active": is_active},
    )
    return config


# ---------------------------------------------------------------------------
# Registration and category verification
# ---------------------------------------------------------------------------

def _verify_qualifying_certificate(*, certificate_number: str, email: str):
    """Return (certificate, error_message).

    Ownership is matched on the certificate's student email; revocation is
    treated as a failure. Inconclusive results are surfaced for manual review.
    """
    from certificates.models import Certificate

    certificate_number = (certificate_number or "").strip()
    if not certificate_number:
        return None, "A certificate number is required to verify the Other Ambassador category."
    try:
        certificate = Certificate.objects.select_related("enrollment__student__user").get(
            certificate_number__iexact=certificate_number
        )
    except Certificate.DoesNotExist:
        return None, "No CodeAxis certificate matches that certificate number."
    if certificate.status != Certificate.Status.VALID:
        return None, "That certificate is not currently valid."
    cert_email = (certificate.enrollment.student.user.email or "").strip().lower()
    if cert_email != (email or "").strip().lower():
        return None, "That certificate does not belong to this email address."
    return certificate, None


def register_ambassador(
    *,
    full_name: str,
    phone_number: str,
    email: str,
    username: str,
    password: str,
    payment_method: str,
    upi_id: str = "",
    bank_name: str = "",
    account_holder_name: str = "",
    account_number: str = "",
    bank_ifsc: str = "",
    has_qualifying_certificate: bool = False,
    claimed_certificate_number: str = "",
    request=None,
):
    """Create a STUDENT-role user plus a PENDING AmbassadorProfile.

    Category is assigned server-side from the applicant's answer: "Yes" ->
    Student Ambassador and "No" -> Other Ambassador. Certificate verification
    remains server-side and inconclusive results require manual review.
    """
    from django.contrib.auth import get_user_model

    from students.services import register_student  # noqa: F401  (import cycle guard)

    User = get_user_model()

    if not program_is_active():
        raise ValueError("The Ambassador Program is currently not accepting new applications.")

    email = (email or "").strip().lower()
    if User.objects.filter(username__iexact=username).exists():
        raise ValueError("An account with this username already exists.")
    existing_user = User.objects.filter(email__iexact=email).first()

    if payment_method == PaymentMethod.UPI and not (upi_id or "").strip():
        raise ValueError("A UPI ID is required when UPI is selected as the payment method.")
    if payment_method == PaymentMethod.BANK:
        for label, value in (
            ("bank name", bank_name),
            ("account holder name", account_holder_name),
            ("account number", account_number),
            ("IFSC code", bank_ifsc),
        ):
            if not (value or "").strip():
                raise ValueError(f"A {label} is required when Bank Account is selected.")

    verified_certificate = None
    category = (
        AmbassadorCategory.STUDENT
        if has_qualifying_certificate
        else AmbassadorCategory.OTHER
    )
    needs_manual_review = False
    if has_qualifying_certificate:
        verified_certificate, error = _verify_qualifying_certificate(
            certificate_number=claimed_certificate_number,
            email=email,
        )
        if verified_certificate is None:
            needs_manual_review = True

    with transaction.atomic():
        if existing_user is not None:
            # Other Ambassador who already has a student/staff account:
            # reuse it rather than creating a duplicate.
            if AmbassadorProfile.objects.filter(user=existing_user).exists():
                raise ValueError("An Ambassador profile already exists for this email.")
            existing_user.role = User.Role.AMBASSADOR
            existing_user.first_name = full_name.split(" ", 1)[0] if full_name else ""
            existing_user.last_name = (
                full_name.split(" ", 1)[1] if full_name and " " in full_name else ""
            )
            existing_user.save(update_fields=["role", "first_name", "last_name"])
            user = existing_user
        else:
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                role=User.Role.AMBASSADOR,
                first_name=full_name.split(" ", 1)[0] if full_name else "",
                last_name=full_name.split(" ", 1)[1] if full_name and " " in full_name else "",
            )
        profile = AmbassadorProfile.objects.create(
            user=user,
            full_name=full_name.strip(),
            phone_number=phone_number.strip(),
            category=category,
            status=AmbassadorStatus.PENDING,
            payment_method=payment_method,
            upi_id=(upi_id or "").strip(),
            bank_name=(bank_name or "").strip(),
            account_holder_name=(account_holder_name or "").strip(),
            account_number=(account_number or "").strip(),
            bank_ifsc=(bank_ifsc or "").strip(),
            has_qualifying_certificate=has_qualifying_certificate,
            claimed_certificate_number=(claimed_certificate_number or "").strip(),
            verified_certificate=verified_certificate,
            needs_manual_review=needs_manual_review,
        )
        profile.full_clean()
        profile.save()

        log_audit(
            action="AMBASSADOR_REGISTERED",
            request=request,
            user=user,
            entity=profile,
            description=(
                f"Ambassador application received for {profile.full_name}"
                + (" (manual review required)." if needs_manual_review else ".")
            ),
            new_value={
                "category": category or "UNASSIGNED",
                "payment_method": payment_method,
                "needs_manual_review": needs_manual_review,
            },
        )

        emit_workflow_event(
            "AMBASSADOR_APPLICATION_RECEIVED",
            recipient=email,
            subject="CodeAxis Ambassador application received",
            message=(
                f"Hello {full_name},\n\n"
                f"We have received your CodeAxis Ambassador application. "
                f"Our team will review it shortly.\n\n- The CodeAxis team"
            ),
            context={"ambassador_name": full_name},
            notification_recipient=user,
            notification_link=reverse("ambassadors:dashboard"),
            request=request,
        )

    return user, profile


# ---------------------------------------------------------------------------
# Account lifecycle
# ---------------------------------------------------------------------------

def _assign_referral_code(profile: AmbassadorProfile) -> str:
    for _ in range(20):
        code = generate_referral_code()
        if not AmbassadorProfile.objects.filter(referral_code=code).exists():
            return code
    return generate_referral_code() + secrets.token_hex(1).upper()


def activate_ambassador(profile: AmbassadorProfile, *, actor=None, request=None) -> AmbassadorProfile:
    if profile.status == AmbassadorStatus.ACTIVE:
        return profile
    if profile.status == AmbassadorStatus.REJECTED:
        raise ValueError("Rejected applications must be restored before activation.")
    profile.status = AmbassadorStatus.ACTIVE
    profile.status_reason = ""
    profile.activated_by = actor
    profile.activated_at = timezone.now()
    if not profile.referral_code:
        profile.referral_code = _assign_referral_code(profile)
    profile.save(
        update_fields=[
            "status", "status_reason", "activated_by", "activated_at",
            "referral_code", "updated_at",
        ]
    )
    log_audit(
        action="AMBASSADOR_ACTIVATED",
        request=request,
        user=actor,
        entity=profile,
        description=f"Ambassador {profile.full_name} activated; referral code {profile.referral_code}.",
        old_value={"status": AmbassadorStatus.PENDING},
        new_value={"status": AmbassadorStatus.ACTIVE, "referral_code": profile.referral_code},
    )
    emit_workflow_event(
        "AMBASSADOR_APPLICATION_ACTIVATED",
        recipient=profile.user.email,
        subject="Your CodeAxis Ambassador account is active",
        message=(
            f"Hello {profile.full_name},\n\n"
            f"Your Ambassador account is now active. Your referral code is "
            f"{profile.referral_code}. Share it to start tracking referrals.\n\n"
            f"- The CodeAxis team"
        ),
        context={
            "ambassador_name": profile.full_name,
            "referral_code": profile.referral_code,
        },
        notification_recipient=profile.user,
        notification_link=reverse("ambassadors:dashboard"),
        request=request,
    )
    return profile


def _status_change(
    profile: AmbassadorProfile,
    *,
    new_status: str,
    reason: str,
    actor=None,
    request=None,
    action: str,
) -> AmbassadorProfile:
    old = profile.status
    profile.status = new_status
    profile.status_reason = reason or ""
    profile.save(update_fields=["status", "status_reason", "updated_at"])
    log_audit(
        action=action,
        request=request,
        user=actor,
        entity=profile,
        description=f"Ambassador {profile.full_name} status {old} -> {new_status}. {reason}".strip(),
        old_value={"status": old},
        new_value={"status": new_status, "reason": reason},
    )
    emit_workflow_event(
        "AMBASSADOR_STATUS_CHANGED",
        recipient=profile.user.email,
        subject=f"Your Ambassador account status changed to {profile.get_status_display()}",
        message=(
            f"Hello {profile.full_name},\n\n"
            f"Your Ambassador account status is now {profile.get_status_display()}."
            + (f"\nReason: {reason}" if reason else "")
            + "\n\n- The CodeAxis team"
        ),
        context={
            "ambassador_name": profile.full_name,
            "status": profile.get_status_display(),
            "reason": reason,
        },
        notification_recipient=profile.user,
        notification_link=reverse("ambassadors:dashboard"),
        request=request,
    )
    return profile


def suspend_ambassador(profile, *, reason: str, actor=None, request=None):
    if not reason.strip():
        raise ValueError("A reason is required to suspend an ambassador.")
    return _status_change(
        profile,
        new_status=AmbassadorStatus.SUSPENDED,
        reason=reason,
        actor=actor,
        request=request,
        action="AMBASSADOR_SUSPENDED",
    )


def deactivate_ambassador(profile, *, reason: str, actor=None, request=None):
    if not reason.strip():
        raise ValueError("A reason is required to deactivate an ambassador.")
    return _status_change(
        profile,
        new_status=AmbassadorStatus.DEACTIVATED,
        reason=reason,
        actor=actor,
        request=request,
        action="AMBASSADOR_DEACTIVATED",
    )


def restore_ambassador(profile, *, actor=None, request=None):
    if profile.status not in (
        AmbassadorStatus.SUSPENDED,
        AmbassadorStatus.DEACTIVATED,
        AmbassadorStatus.REJECTED,
    ):
        raise ValueError("Only suspended, deactivated or rejected ambassadors can be restored.")
    if not profile.referral_code:
        profile.referral_code = _assign_referral_code(profile)
        profile.save(update_fields=["referral_code", "updated_at"])
    return _status_change(
        profile,
        new_status=AmbassadorStatus.ACTIVE,
        reason="",
        actor=actor,
        request=request,
        action="AMBASSADOR_RESTORED",
    )


def reject_ambassador(profile, *, reason: str, actor=None, request=None):
    if not reason.strip():
        raise ValueError("A reason is required to reject an application.")
    return _status_change(
        profile,
        new_status=AmbassadorStatus.REJECTED,
        reason=reason,
        actor=actor,
        request=request,
        action="AMBASSADOR_REJECTED",
    )


def assign_category(
    profile,
    *,
    category: str,
    actor=None,
    request=None,
) -> AmbassadorProfile:
    """Manager-driven category assignment (used when auto-verification was inconclusive)."""
    if category not in AmbassadorCategory.values:
        raise ValueError("Unknown ambassador category.")
    old = profile.category
    profile.category = category
    profile.needs_manual_review = False
    profile.save(update_fields=["category", "needs_manual_review", "updated_at"])
    log_audit(
        action="AMBASSADOR_CATEGORY_ASSIGNED",
        request=request,
        user=actor,
        entity=profile,
        description=f"Ambassador {profile.full_name} category set to {category}.",
        old_value={"category": old or "UNASSIGNED"},
        new_value={"category": category},
    )
    return profile


# ---------------------------------------------------------------------------
# Referral attribution
# ---------------------------------------------------------------------------

def record_referral(
    *,
    referral_code: str,
    student_profile,
    request=None,
) -> Referral:
    """Attribute a student to an ambassador. Idempotent per student.

    Raises ValueError for invalid/ineligible codes. Never changes an existing
    attribution.
    """
    code = (referral_code or "").strip()
    if not code:
        raise ValueError("A referral code is required.")

    existing = Referral.objects.filter(student=student_profile).first()
    if existing is not None:
        return existing

    if not program_is_active():
        raise ValueError("The Ambassador Program is currently paused; referral codes are not accepted.")

    try:
        ambassador = AmbassadorProfile.objects.select_related("user").get(
            referral_code__iexact=code
        )
    except AmbassadorProfile.DoesNotExist:
        raise ValueError("That referral code is not valid.")

    if not ambassador.is_eligible_for_new_referrals:
        raise ValueError("That ambassador is not currently eligible for new referrals.")

    if ambassador.user_id == student_profile.user_id:
        raise ValueError("You cannot use your own referral code.")

    try:
        referral = Referral.objects.create(
            ambassador=ambassador,
            student=student_profile,
            ambassador_category=ambassador.category,
            status=Referral.Status.APPROVAL_PENDING,
        )
    except IntegrityError:
        # Race: another request already attributed this student.
        return Referral.objects.get(student=student_profile)

    log_audit(
        action="REFERRAL_RECORDED",
        request=request,
        user=student_profile.user,
        entity=referral,
        description=(
            f"Student {student_profile.full_name} attributed to ambassador "
            f"{ambassador.referral_code}."
        ),
        new_value={
            "ambassador": ambassador.referral_code,
            "category": ambassador.category,
        },
    )
    emit_workflow_event(
        "AMBASSADOR_REFERRAL_RECORDED",
        recipient=ambassador.user.email,
        subject="New referral recorded",
        message=(
            f"Hello {ambassador.full_name},\n\n"
            f"A new student used your referral code {ambassador.referral_code}. "
            f"Rewards are credited once the student completes the required "
            f"milestones and their payment is verified.\n\n- The CodeAxis team"
        ),
        context={
            "ambassador_name": ambassador.full_name,
            "student_name": student_profile.full_name,
            "referral_code": ambassador.referral_code,
        },
        notification_recipient=ambassador.user,
        notification_link=reverse("ambassadors:dashboard"),
        request=request,
    )
    return referral


def refresh_referral_status(referral: Referral) -> Referral:
    """Recompute a referral's lifecycle status from existing CodeAxis records."""
    student = referral.student
    enrollment = (
        student.enrollments.filter(status__in=("ACTIVE", "COMPLETED"))
        .select_related("batch", "batch__campaign")
        .order_by("-enrollment_date")
        .first()
    )

    if student.status == "PENDING":
        new_status = Referral.Status.APPROVAL_PENDING
    elif student.status != "ACTIVE":
        new_status = Referral.Status.INELIGIBLE
    elif enrollment is None:
        new_status = Referral.Status.ACTIVATED
    else:
        payment_status = enrollment.payment_status
        project_status = (enrollment.project_status or "").upper()
        exam_status = (enrollment.examination_status or "").upper()
        cert_status = (enrollment.certificate_status or "").upper()

        if cert_status == "ISSUED":
            new_status = Referral.Status.CERTIFICATE_ISSUED
        elif exam_status == "COMPLETED":
            new_status = Referral.Status.EXAM_COMPLETED
        elif project_status == "APPROVED":
            new_status = Referral.Status.EXAM_PENDING
        elif project_status in ("IN_PROGRESS", "SUBMITTED", "UNDER_REVIEW"):
            new_status = Referral.Status.PROJECT_PENDING
        elif payment_status == "VERIFIED":
            new_status = Referral.Status.PROJECT_PENDING
        elif payment_status in ("SUBMITTED", "UNDER_REVIEW"):
            new_status = Referral.Status.PAYMENT_PENDING
        elif payment_status == "REJECTED":
            new_status = Referral.Status.PAYMENT_PENDING
        else:
            new_status = Referral.Status.ENROLLED

    if referral.reward_credited_at is not None and new_status not in (
        Referral.Status.REWARD_CREDITED,
        Referral.Status.INELIGIBLE,
    ):
        new_status = Referral.Status.REWARD_CREDITED

    if referral.status != new_status:
        referral.status = new_status
        referral.save(update_fields=["status", "updated_at"] if hasattr(referral, "updated_at") else ["status"])
    return referral


# ---------------------------------------------------------------------------
# Successful-referral calculation (single authoritative service)
# ---------------------------------------------------------------------------

def _milestones_complete(enrollment) -> bool:
    """Payment verified + project approved + exam passed for one enrollment."""
    if enrollment is None:
        return False
    if enrollment.payment_status != enrollment.PaymentStatus.VERIFIED:
        return False
    from examinations.models import ExamAttempt
    from projects.models import ProjectAllocation

    project_ok = ProjectAllocation.objects.filter(
        enrollment=enrollment,
        status="APPROVED",
    ).exists()
    exam_ok = ExamAttempt.objects.filter(
        assignment__enrollment=enrollment,
        passed=True,
        status="GRADED",
    ).exists()
    return project_ok and exam_ok


def _qualifying_enrollment_for_referral(referral: Referral):
    """First seat-holding enrollment of the referred student that qualifies.

    A qualifying enrollment is ACTIVE/COMPLETED with completed milestones.
    Rewards apply once per referred student, on their first qualifying
    enrollment.
    """
    enrollments = (
        referral.student.enrollments.filter(status__in=("ACTIVE", "COMPLETED"))
        .order_by("enrollment_date")
    )
    for enrollment in enrollments:
        if _milestones_complete(enrollment):
            return enrollment
    return None


def _has_referral_reward(ambassador: AmbassadorProfile, referral: Referral) -> bool:
    return RewardTransaction.objects.filter(
        ambassador=ambassador,
        referral=referral,
        transaction_type=RewardTransactionType.REFERRAL_REWARD,
    ).exists()


def _has_milestone_bonus(ambassador: AmbassadorProfile) -> bool:
    return RewardTransaction.objects.filter(
        ambassador=ambassador,
        transaction_type=RewardTransactionType.MILESTONE_BONUS,
    ).exists()


def qualifying_referral_count(ambassador: AmbassadorProfile, *, exclude_referral=None) -> int:
    """Number of referrals already marked successful (reward processed).

    Student Ambassador referrals 1-5 earn ₹0 individually but still count
    toward the ₹500 milestone and the certificate; therefore success is
    tracked on the referral row (`reward_credited_at`), not by counting
    rupee transactions alone.
    """
    qs = Referral.objects.filter(
        ambassador=ambassador,
        reward_credited_at__isnull=False,
    )
    if exclude_referral is not None:
        qs = qs.exclude(pk=exclude_referral.pk)
    return qs.count()


def available_balance(ambassador: AmbassadorProfile) -> Decimal:
    """Ledger-derived available balance (credits - debits - open-claim reserves)."""
    credits = (
        RewardTransaction.objects.filter(
            ambassador=ambassador,
            transaction_type__in=(
                RewardTransactionType.REFERRAL_REWARD,
                RewardTransactionType.MILESTONE_BONUS,
                RewardTransactionType.MANUAL_CREDIT,
                RewardTransactionType.REVERSAL,
            ),
        ).aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )
    debits = (
        RewardTransaction.objects.filter(
            ambassador=ambassador,
            transaction_type__in=(
                RewardTransactionType.MANUAL_DEBIT,
                RewardTransactionType.WITHDRAWAL_DEBIT,
            ),
        ).aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )
    reserved = (
        WithdrawalClaim.objects.filter(
            ambassador=ambassador,
            status__in=(
                WithdrawalStatus.REQUESTED,
                WithdrawalStatus.UNDER_REVIEW,
                WithdrawalStatus.APPROVED,
            ),
        ).aggregate(total=Sum("reserved_amount"))["total"]
        or Decimal("0.00")
    )
    return credits - debits - reserved


def _new_reference(prefix: str) -> str:
    return f"{prefix}-{timezone.now():%Y%m%d%H%M%S}-{secrets.token_hex(4).upper()}"


def _post_ledger(
    *,
    ambassador: AmbassadorProfile,
    amount: Decimal,
    transaction_type: str,
    reason: str,
    reward_tier: str = "",
    referral=None,
    enrollment=None,
    payment=None,
    created_by=None,
    request=None,
) -> RewardTransaction:
    if amount <= 0:
        raise ValueError("Ledger amounts must be positive.")
    return RewardTransaction.objects.create(
        ambassador=ambassador,
        amount=amount,
        transaction_type=transaction_type,
        reason=reason,
        reward_tier=reward_tier,
        referral=referral,
        enrollment=enrollment,
        payment=payment,
        reference=_new_reference("RWD" if transaction_type != RewardTransactionType.MANUAL_CREDIT else "ADJ"),
        created_by=created_by,
    )


def process_referral_rewards(enrollment, *, actor=None, request=None) -> dict:
    """Idempotent reward processing for one enrollment's referral.

    Called from payment verification, project approval and examination
    completion. Safe to invoke repeatedly; never duplicates credits.
    Returns {"credited": bool, "reason": str, ...}.
    """
    try:
        with transaction.atomic():
            return _process_referral_rewards_inner(enrollment, actor=actor, request=request)
    except Exception:
        logger.exception(
            "Ambassador reward processing failed for enrollment %s",
            getattr(enrollment, "pk", None),
        )
        log_audit(
            action="AMBASSADOR_REWARD_PROCESSING_FAILED",
            request=request,
            user=actor,
            entity=enrollment,
            description=(
                f"Ambassador reward processing failed for enrollment "
                f"{getattr(enrollment, 'enrollment_number', '?')}."
            ),
            result_status="FAILURE",
        )
        return {"credited": False, "reason": "processing_failed"}


def _process_referral_rewards_inner(enrollment, *, actor=None, request=None) -> dict:
    from certificates.models import Certificate  # noqa: F401  (milestone context)

    student = enrollment.student
    referral = (
        Referral.objects.select_for_update()
        .select_related("ambassador", "ambassador__user")
        .filter(student=student)
        .first()
    )
    if referral is None:
        return {"credited": False, "reason": "no_referral"}

    ambassador = referral.ambassador
    if ambassador.status != AmbassadorStatus.ACTIVE:
        return {"credited": False, "reason": "ambassador_inactive"}

    if not _milestones_complete(enrollment):
        refresh_referral_status(referral)
        return {"credited": False, "reason": "milestones_incomplete"}

    # One reward per referred student, on their first qualifying enrollment.
    first_qualifying = _qualifying_enrollment_for_referral(referral)
    if first_qualifying is None or first_qualifying.pk != enrollment.pk:
        return {"credited": False, "reason": "not_first_qualifying_enrollment"}

    if referral.reward_credited_at is not None:
        # Already processed as a successful referral; idempotent no-op.
        return {"credited": False, "reason": "already_credited"}

    if _has_referral_reward(ambassador, referral):
        refresh_referral_status(referral)
        return {"credited": False, "reason": "already_credited"}

    # Successful referrals *before* this one (exclude the current referral).
    count_before = qualifying_referral_count(ambassador, exclude_referral=referral)
    category = referral.ambassador_category or ambassador.category
    rate = policy.referral_reward_rate(category, count_before)
    tier = policy.reward_tier_label(category, count_before)

    payment = getattr(enrollment, "payment", None)
    if payment is None:
        from payments.models import Payment

        payment = Payment.objects.filter(enrollment=enrollment).first()

    created = []
    if rate > 0:
        tx = _post_ledger(
            ambassador=ambassador,
            amount=rate,
            transaction_type=RewardTransactionType.REFERRAL_REWARD,
            reason=(
                f"Referral reward for {student.full_name} "
                f"(enrollment {enrollment.enrollment_number}), "
                f"referral #{count_before + 1}."
            ),
            reward_tier=tier,
            referral=referral,
            enrollment=enrollment,
            payment=payment,
            created_by=actor,
            request=request,
        )
        created.append(tx)
        log_audit(
            action="AMBASSADOR_REWARD_CREDITED",
            request=request,
            user=actor,
            entity=tx,
            description=(
                f"Credited ₹{rate} to {ambassador.referral_code} for referral "
                f"#{count_before + 1} ({category}, {tier})."
            ),
            new_value={"amount": str(rate), "tier": tier, "category": category},
        )
        emit_workflow_event(
            "AMBASSADOR_REWARD_CREDITED",
            recipient=ambassador.user.email,
            subject="Referral reward credited",
            message=(
                f"Hello {ambassador.full_name},\n\n"
                f"We credited ₹{rate} to your Ambassador balance for a "
                f"successful referral.\n\n- The CodeAxis team"
            ),
            context={
                "ambassador_name": ambassador.full_name,
                "amount": str(rate),
                "tier": tier,
            },
            notification_recipient=ambassador.user,
            notification_link=reverse("ambassadors:dashboard"),
            request=request,
        )

    # Mark this referral successful *before* evaluating the milestone so
    # count_after includes it (Student referrals 1-5 earn ₹0 but count).
    referral.reward_credited_at = timezone.now()
    referral.status = Referral.Status.REWARD_CREDITED
    referral.save(update_fields=["reward_credited_at", "status"])
    count_after = count_before + 1

    bonus_due = policy.milestone_bonus_due(category, count_after)
    if bonus_due and not _has_milestone_bonus(ambassador):
        bonus_tx = _post_ledger(
            ambassador=ambassador,
            amount=policy.STUDENT_MILESTONE_BONUS,
            transaction_type=RewardTransactionType.MILESTONE_BONUS,
            reason=(
                f"One-time Student Ambassador milestone bonus at "
                f"{count_after} successful referrals."
            ),
            reward_tier="Milestone bonus",
            referral=referral,
            enrollment=enrollment,
            payment=payment,
            created_by=actor,
            request=request,
        )
        created.append(bonus_tx)
        log_audit(
            action="AMBASSADOR_MILESTONE_BONUS_CREDITED",
            request=request,
            user=actor,
            entity=bonus_tx,
            description=(
                f"Credited ₹{policy.STUDENT_MILESTONE_BONUS} milestone bonus "
                f"to {ambassador.referral_code}."
            ),
            new_value={"amount": str(policy.STUDENT_MILESTONE_BONUS)},
        )
        emit_workflow_event(
            "AMBASSADOR_MILESTONE_BONUS_CREDITED",
            recipient=ambassador.user.email,
            subject="Milestone bonus credited",
            message=(
                f"Hello {ambassador.full_name},\n\n"
                f"Congratulations! We credited your one-time "
                f"₹{policy.STUDENT_MILESTONE_BONUS} Student Ambassador "
                f"milestone bonus.\n\n- The CodeAxis team"
            ),
            context={
                "ambassador_name": ambassador.full_name,
                "amount": str(policy.STUDENT_MILESTONE_BONUS),
            },
            notification_recipient=ambassador.user,
            notification_link=reverse("ambassadors:dashboard"),
            request=request,
        )

    evaluate_ambassador_certificate(ambassador, actor=actor, request=request)

    if created:
        return {
            "credited": True,
            "reason": "credited",
            "transactions": created,
            "successful_referrals": count_after,
        }
    # Referral 1-5 for Student Ambassadors: no ₹0 transaction but the
    # referral was still processed successfully.
    return {
        "credited": True,
        "reason": "counted_no_cash",
        "transactions": [],
        "successful_referrals": count_after,
    }


# ---------------------------------------------------------------------------
# Manual adjustments
# ---------------------------------------------------------------------------

def apply_manual_adjustment(
    ambassador: AmbassadorProfile,
    *,
    adjustment_type: str,
    amount: Decimal,
    reason: str,
    actor=None,
    request=None,
) -> RewardTransaction:
    if adjustment_type not in (
        RewardTransactionType.MANUAL_CREDIT,
        RewardTransactionType.MANUAL_DEBIT,
    ):
        raise ValueError("Adjustment type must be a manual credit or debit.")
    if amount is None or amount <= 0:
        raise ValueError("Adjustment amount must be greater than zero.")
    if not (reason or "").strip():
        raise ValueError("A mandatory reason is required for manual adjustments.")

    if adjustment_type == RewardTransactionType.MANUAL_DEBIT:
        balance = available_balance(ambassador)
        if amount > balance:
            raise ValueError(
                f"Debit would create a negative balance "
                f"(available ₹{balance}, requested ₹{amount})."
            )

    tx = _post_ledger(
        ambassador=ambassador,
        amount=amount,
        transaction_type=adjustment_type,
        reason=reason.strip(),
        reward_tier="Manual adjustment",
        created_by=actor,
        request=request,
    )
    log_audit(
        action="AMBASSADOR_MANUAL_ADJUSTMENT",
        request=request,
        user=actor,
        entity=tx,
        description=(
            f"Manual {adjustment_type} of ₹{amount} for {ambassador.referral_code}. "
            f"Reason: {reason.strip()}"
        ),
        new_value={"amount": str(amount), "type": adjustment_type},
    )
    emit_workflow_event(
        "AMBASSADOR_MANUAL_ADJUSTMENT",
        recipient=ambassador.user.email,
        subject="Ambassador balance adjusted",
        message=(
            f"Hello {ambassador.full_name},\n\n"
            f"Your Ambassador balance was adjusted by ₹{amount} "
            f"({adjustment_type.replace('_', ' ').lower()}).\n"
            f"Reason: {reason.strip()}\n\n- The CodeAxis team"
        ),
        context={
            "ambassador_name": ambassador.full_name,
            "amount": str(amount),
            "type": adjustment_type,
        },
        notification_recipient=ambassador.user,
        notification_link=reverse("ambassadors:dashboard"),
        request=request,
    )
    return tx


# ---------------------------------------------------------------------------
# Withdrawal claims
# ---------------------------------------------------------------------------

def create_withdrawal_claim(
    ambassador: AmbassadorProfile,
    *,
    amount: Decimal,
    contact_email: str = "",
    request=None,
) -> WithdrawalClaim:
    if amount < policy.MINIMUM_WITHDRAWAL:
        raise ValueError(f"Minimum withdrawal claim is ₹{policy.MINIMUM_WITHDRAWAL}.")
    balance = available_balance(ambassador)
    if amount > balance:
        raise ValueError(
            f"Requested amount (₹{amount}) exceeds your available balance (₹{balance})."
        )
    open_claims = WithdrawalClaim.objects.filter(
        ambassador=ambassador,
        status__in=(
            WithdrawalStatus.REQUESTED,
            WithdrawalStatus.UNDER_REVIEW,
            WithdrawalStatus.APPROVED,
        ),
    ).exists()
    if open_claims:
        raise ValueError("You already have an open withdrawal claim.")

    claim = WithdrawalClaim.objects.create(
        ambassador=ambassador,
        amount=amount,
        reserved_amount=amount,
        contact_email=contact_email or ambassador.user.email,
        status=WithdrawalStatus.REQUESTED,
    )
    log_audit(
        action="AMBASSADOR_WITHDRAWAL_REQUESTED",
        request=request,
        user=ambassador.user,
        entity=claim,
        description=f"Withdrawal claim of ₹{amount} requested by {ambassador.referral_code}.",
        new_value={"amount": str(amount)},
    )
    return claim


def review_withdrawal_claim(
    claim: WithdrawalClaim,
    *,
    new_status: str,
    reason: str = "",
    payment_reference: str = "",
    actor=None,
    request=None,
) -> WithdrawalClaim:
    allowed = {
        WithdrawalStatus.UNDER_REVIEW,
        WithdrawalStatus.APPROVED,
        WithdrawalStatus.PAID,
        WithdrawalStatus.REJECTED,
        WithdrawalStatus.CANCELLED,
    }
    if new_status not in allowed:
        raise ValueError("Invalid withdrawal claim status.")

    if new_status == WithdrawalStatus.PAID:
        if claim.status not in (WithdrawalStatus.APPROVED, WithdrawalStatus.UNDER_REVIEW, WithdrawalStatus.REQUESTED):
            raise ValueError("Only approved claims can be marked paid.")
        if claim.ledger_transaction_id:
            raise ValueError("This claim has already been paid.")
        balance = available_balance(claim.ambassador)
        if claim.amount > balance + claim.reserved_amount:
            raise ValueError("Insufficient balance to settle this claim.")
        with transaction.atomic():
            tx = _post_ledger(
                ambassador=claim.ambassador,
                amount=claim.amount,
                transaction_type=RewardTransactionType.WITHDRAWAL_DEBIT,
                reason=(
                    f"Withdrawal payout {claim.pk}."
                    + (f" Reference: {payment_reference}" if payment_reference else "")
                ),
                reward_tier="Withdrawal",
                created_by=actor,
                request=request,
            )
            claim.status = WithdrawalStatus.PAID
            claim.reserved_amount = Decimal("0.00")
            claim.payment_reference = payment_reference
            claim.reviewer = actor
            claim.review_reason = reason
            claim.reviewed_at = timezone.now()
            claim.paid_at = timezone.now()
            claim.ledger_transaction = tx
            claim.save()
        log_audit(
            action="AMBASSADOR_WITHDRAWAL_PAID",
            request=request,
            user=actor,
            entity=claim,
            description=f"Withdrawal claim {claim.pk} marked paid (₹{claim.amount}).",
            old_value={"status": claim.get_status_display()},
            new_value={"status": WithdrawalStatus.PAID, "reference": payment_reference},
        )
        return claim

    if new_status in (WithdrawalStatus.REJECTED, WithdrawalStatus.CANCELLED):
        if not (reason or "").strip():
            raise ValueError("A reason is required to reject or cancel a claim.")
        claim.reserved_amount = Decimal("0.00")

    if new_status == WithdrawalStatus.APPROVED and claim.status not in (
        WithdrawalStatus.REQUESTED,
        WithdrawalStatus.UNDER_REVIEW,
    ):
        raise ValueError("Only requested or under-review claims can be approved.")

    old = claim.status
    claim.status = new_status
    claim.reviewer = actor
    claim.review_reason = reason or claim.review_reason
    claim.reviewed_at = timezone.now()
    claim.save()
    log_audit(
        action="AMBASSADOR_WITHDRAWAL_STATUS_CHANGED",
        request=request,
        user=actor,
        entity=claim,
        description=f"Withdrawal claim {claim.pk} status {old} -> {new_status}.",
        old_value={"status": old},
        new_value={"status": new_status, "reason": reason},
    )
    return claim


# ---------------------------------------------------------------------------
# Ambassador certificates
# ---------------------------------------------------------------------------

def _next_ambassador_certificate_number() -> str:
    from certificates.services import next_certificate_number

    # Reuse the CA-{YEAR}-AMB-{NNNNN} shape via the existing counter helper
    # with a dedicated program code so numbers never collide with intern certs.
    return next_certificate_number("AMB")


def _default_ambassador_verification_code() -> str:
    import secrets as _secrets

    return _secrets.token_urlsafe(16)


def evaluate_ambassador_certificate(ambassador: AmbassadorProfile, *, actor=None, request=None):
    """Issue the Ambassador Certificate once, at the 6-referral milestone."""
    if ambassador.category != AmbassadorCategory.STUDENT:
        return None
    count = qualifying_referral_count(ambassador)
    if count < policy.STUDENT_CERTIFICATE_REFERRAL_COUNT:
        return None
    if AmbassadorCertificate.objects.filter(
        ambassador=ambassador, status=AmbassadorCertificate.Status.VALID
    ).exists():
        return None
    return issue_ambassador_certificate(ambassador, actor=actor, request=request)


def issue_ambassador_certificate(ambassador: AmbassadorProfile, *, actor=None, request=None):
    from .rendering import render_ambassador_certificate_files

    count = qualifying_referral_count(ambassador)
    with transaction.atomic():
        cert = AmbassadorCertificate.objects.create(
            ambassador=ambassador,
            certificate_number=_next_ambassador_certificate_number(),
            verification_code=_default_ambassador_verification_code(),
            milestone_count=policy.STUDENT_CERTIFICATE_REFERRAL_COUNT,
            ambassador_name_snapshot=ambassador.full_name,
            category_snapshot=ambassador.category,
            successful_referrals_snapshot=count,
            issue_date=timezone.localdate(),
            issued_by=actor,
        )
        try:
            pdf_bytes, jpg_bytes, qr_bytes = render_ambassador_certificate_files(cert)
            import io

            cert.pdf_file.save(f"{cert.certificate_number}.pdf", io.BytesIO(pdf_bytes), save=False)
            cert.jpg_file.save(f"{cert.certificate_number}.jpg", io.BytesIO(jpg_bytes), save=False)
            cert.qr_code.save(f"{cert.certificate_number}-qr.png", io.BytesIO(qr_bytes), save=False)
            cert.save(update_fields=["pdf_file", "jpg_file", "qr_code", "updated_at"])
        except Exception:
            logger.exception("Failed rendering ambassador certificate files for %s", cert.certificate_number)

        log_audit(
            action="AMBASSADOR_CERTIFICATE_ISSUED",
            request=request,
            user=actor,
            entity=cert,
            description=(
                f"Ambassador Certificate {cert.certificate_number} issued to "
                f"{ambassador.full_name} at {count} successful referrals."
            ),
            new_value={"certificate_number": cert.certificate_number, "milestone": count},
        )
        emit_workflow_event(
            "AMBASSADOR_CERTIFICATE_ISSUED",
            recipient=ambassador.user.email,
            subject="Your Ambassador Certificate is ready",
            message=(
                f"Hello {ambassador.full_name},\n\n"
                f"Congratulations! You have reached "
                f"{policy.STUDENT_CERTIFICATE_REFERRAL_COUNT} successful "
                f"referrals and your Ambassador Certificate "
                f"{cert.certificate_number} has been issued.\n\n"
                f"- The CodeAxis team"
            ),
            context={
                "ambassador_name": ambassador.full_name,
                "certificate_number": cert.certificate_number,
                "successful_referrals": str(count),
            },
            notification_recipient=ambassador.user,
            notification_link=reverse("ambassadors:dashboard"),
            request=request,
        )
        return cert


def find_ambassador_certificate_by_verification(value: str):
    from django.db.models import Q

    value = (value or "").strip()
    if not value:
        return None
    return (
        AmbassadorCertificate.objects.filter(
            Q(certificate_number__iexact=value) | Q(verification_code=value)
        )
        .first()
    )
