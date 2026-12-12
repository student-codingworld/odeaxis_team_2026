"""Single authoritative Ambassador reward policy configuration.

All reward amounts and tier boundaries live here. Views, templates and
services must import from this module rather than hard-coding amounts.
"""
from decimal import Decimal

from .models import AmbassadorCategory

# Student Ambassador (no qualifying certificate)
STUDENT_MILESTONE_BONUS = Decimal("500.00")
STUDENT_MILESTONE_REFERRAL_COUNT = 5
STUDENT_CERTIFICATE_REFERRAL_COUNT = 6
STUDENT_TIER1_RATE = Decimal("0.00")  # referrals 1-5: milestone bonus instead
STUDENT_TIER2_RATE = Decimal("30.00")  # referrals 6-20
STUDENT_TIER3_RATE = Decimal("50.00")  # referrals 21+
STUDENT_TIER2_RANGE = (6, 20)
STUDENT_TIER3_START = 21

# Other Ambassador (verified qualifying certificate)
OTHER_TIER1_RATE = Decimal("50.00")  # referrals 1-20
OTHER_TIER2_RATE = Decimal("80.00")  # referrals 21+
OTHER_TIER1_RANGE = (1, 20)
OTHER_TIER2_START = 21

MINIMUM_WITHDRAWAL = Decimal("200.00")


def referral_reward_rate(category: str, successful_count_before: int) -> Decimal:
    """Per-referral reward for the *next* successful referral.

    ``successful_count_before`` is the number of already-credited successful
    referrals *before* this new one, so the new referral lands at position
    ``successful_count_before + 1``.
    """
    position = successful_count_before + 1
    if category == AmbassadorCategory.STUDENT:
        if position <= STUDENT_MILESTONE_REFERRAL_COUNT:
            return STUDENT_TIER1_RATE
        if position <= STUDENT_TIER2_RANGE[1]:
            return STUDENT_TIER2_RATE
        return STUDENT_TIER3_RATE
    if category == AmbassadorCategory.OTHER:
        if position <= OTHER_TIER1_RANGE[1]:
            return OTHER_TIER1_RATE
        return OTHER_TIER2_RATE
    return Decimal("0.00")


def reward_tier_label(category: str, successful_count_before: int) -> str:
    position = successful_count_before + 1
    if category == AmbassadorCategory.STUDENT:
        if position <= STUDENT_MILESTONE_REFERRAL_COUNT:
            return "Milestone tier (1-5)"
        if position <= STUDENT_TIER2_RANGE[1]:
            return "Standard tier (6-20)"
        return "Accelerated tier (21+)"
    if category == AmbassadorCategory.OTHER:
        if position <= OTHER_TIER1_RANGE[1]:
            return "Standard tier (1-20)"
        return "Accelerated tier (21+)"
    return "Unassigned"


def milestone_bonus_due(category: str, successful_count_after: int) -> bool:
    """True when this successful-referral count triggers the ₹500 bonus."""
    return (
        category == AmbassadorCategory.STUDENT
        and successful_count_after == STUDENT_MILESTONE_REFERRAL_COUNT
    )


def next_milestone(category: str, successful_count: int) -> dict:
    """Human-readable progress target for dashboards."""
    if category == AmbassadorCategory.STUDENT:
        if successful_count < STUDENT_MILESTONE_REFERRAL_COUNT:
            target = STUDENT_MILESTONE_REFERRAL_COUNT
            label = f"Earn ₹{STUDENT_MILESTONE_BONUS} milestone bonus at {target} successful referrals"
        elif successful_count < STUDENT_CERTIFICATE_REFERRAL_COUNT:
            target = STUDENT_CERTIFICATE_REFERRAL_COUNT
            label = f"Become eligible for an Ambassador Certificate at {target} successful referrals"
        elif successful_count < STUDENT_TIER3_START:
            target = STUDENT_TIER3_START
            label = f"Unlock ₹{STUDENT_TIER3_RATE}/referral at {target} successful referrals"
        else:
            return {
                "target": None,
                "label": f"Top tier reached (₹{STUDENT_TIER3_RATE}/referral)",
                "remaining": 0,
            }
        return {
            "target": target,
            "label": label,
            "remaining": max(target - successful_count, 0),
        }
    if category == AmbassadorCategory.OTHER:
        if successful_count < OTHER_TIER2_START:
            target = OTHER_TIER2_START
            label = f"Unlock ₹{OTHER_TIER2_RATE}/referral at {target} successful referrals"
            return {
                "target": target,
                "label": label,
                "remaining": max(target - successful_count, 0),
            }
        return {
            "target": None,
            "label": f"Top tier reached (₹{OTHER_TIER2_RATE}/referral)",
            "remaining": 0,
        }
    return {"target": None, "label": "Category not yet assigned", "remaining": 0}


def public_reward_summary() -> dict:
    """Structured reward tables for the public information page and dashboard."""
    return {
        "student": {
            "milestone_bonus": STUDENT_MILESTONE_BONUS,
            "milestone_count": STUDENT_MILESTONE_REFERRAL_COUNT,
            "certificate_count": STUDENT_CERTIFICATE_REFERRAL_COUNT,
            "tiers": [
                {"range": "1-5", "rate": STUDENT_TIER1_RATE, "note": f"One-time ₹{STUDENT_MILESTONE_BONUS} bonus at 5"},
                {"range": "6-20", "rate": STUDENT_TIER2_RATE, "note": "Per successful referral"},
                {"range": "21+", "rate": STUDENT_TIER3_RATE, "note": "Per successful referral"},
            ],
        },
        "other": {
            "tiers": [
                {"range": "1-20", "rate": OTHER_TIER1_RATE, "note": "Per successful referral"},
                {"range": "21+", "rate": OTHER_TIER2_RATE, "note": "Per successful referral"},
            ],
        },
        "minimum_withdrawal": MINIMUM_WITHDRAWAL,
    }
