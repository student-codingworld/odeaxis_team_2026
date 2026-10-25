"""Ordinary CGPA / percentage arithmetic - no AI required.

All calculations use ``decimal.Decimal`` with explicit rounding only for
presentation. No universal conversion formula is assumed: callers must
choose or define an institution rule. Semester GPA (SGPA) and cumulative
CGPA are clearly distinguished.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

ONE = Decimal("1")
HUNDRED = Decimal("100")
TEN = Decimal("10")
PRESENTATION_DP = 2

# Common conversion presets. Institutions vary - users may also supply a
# custom multiplier or divisor. These are formulas, not claims about any
# specific university's current policy.
CONVERSION_PRESETS = [
    {
        "key": "multiplier_9_5",
        "label": "Percentage = CGPA x 9.5",
        "cgpa_to_percentage_multiplier": Decimal("9.5"),
        "percentage_to_cgpa_divisor": Decimal("9.5"),
        "explanation": (
            "Many Indian universities publish CGPA x 9.5. Confirm your "
            "institution's official formula before relying on this value."
        ),
    },
    {
        "key": "multiplier_10",
        "label": "Percentage = CGPA x 10",
        "cgpa_to_percentage_multiplier": Decimal("10"),
        "percentage_to_cgpa_divisor": Decimal("10"),
        "explanation": (
            "Some institutions treat CGPA on a 10-point scale as a direct "
            "percentage divided by 10."
        ),
    },
    {
        "key": "custom",
        "label": "Custom multiplier / divisor",
        "cgpa_to_percentage_multiplier": None,
        "percentage_to_cgpa_divisor": None,
        "explanation": (
            "Enter the multiplier your institution publishes for "
            "CGPA-to-percentage conversion (percentage = CGPA x multiplier)."
        ),
    },
]

# Grade point scale options for semester GPA entry.
GRADE_SCALES = [
    {"key": "10", "label": "10-point CGPA scale (0.0 - 10.0)", "max": Decimal("10")},
    {"key": "4", "label": "4-point GPA scale (0.0 - 4.0)", "max": Decimal("4")},
]


class CGPAError(ValueError):
    """User-facing calculation error."""


def _to_decimal(value) -> Decimal:
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, AttributeError):
        raise CGPAError("Please enter a valid number.")


def _clamp_error(value: Decimal, low: Decimal, high: Decimal, label: str):
    if value < low or value > high:
        raise CGPAError(f"{label} must be between {low} and {high}.")
    return value


def _round2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class CGPAResult:
    value: Decimal
    formula: str
    explanation: str
    extra: dict = field(default_factory=dict)

    @property
    def value_rounded(self) -> float:
        return float(_round2(self.value))


def cgpa_to_percentage(cgpa, *, multiplier=None) -> CGPAResult:
    """Convert CGPA to percentage using an explicit multiplier."""
    cgpa_d = _to_decimal(cgpa)
    _clamp_error(cgpa_d, Decimal("0"), TEN, "CGPA")
    if multiplier is None:
        raise CGPAError("A conversion multiplier is required.")
    mult = _to_decimal(multiplier)
    if mult <= 0:
        raise CGPAError("The conversion multiplier must be positive.")
    percentage = cgpa_d * mult
    return CGPAResult(
        value=percentage,
        formula=f"Percentage = CGPA x {mult}",
        explanation=(
            "Uses the conversion factor you selected or entered. Always "
            "verify this matches your institution's official notification."
        ),
        extra={"cgpa": float(cgpa_d), "multiplier": float(mult)},
    )


def percentage_to_cgpa(percentage, *, divisor=None) -> CGPAResult:
    """Convert percentage to CGPA using an explicit divisor."""
    pct = _to_decimal(percentage)
    _clamp_error(pct, Decimal("0"), Decimal("100"), "Percentage")
    if divisor is None:
        raise CGPAError("A conversion divisor is required.")
    div = _to_decimal(divisor)
    if div <= 0:
        raise CGPAError("The conversion divisor must be positive.")
    cgpa = pct / div
    return CGPAResult(
        value=cgpa,
        formula=f"CGPA = Percentage / {div}",
        explanation=(
            "Inverse of percentage = CGPA x divisor. Confirm your "
            "institution uses this relationship."
        ),
        extra={"percentage": float(pct), "divisor": float(div)},
    )


def semester_gpa(subjects) -> CGPAResult:
    """Credit-weighted SGPA.

    ``subjects`` is a list of dicts with ``grade_point`` and ``credits``.
    SGPA = sum(grade_point * credits) / sum(credits).
    """
    if not subjects:
        raise CGPAError("Add at least one subject with credits.")
    total_credits = Decimal("0")
    weighted = Decimal("0")
    for index, subject in enumerate(subjects, start=1):
        try:
            gp = _to_decimal(subject["grade_point"])
            credits = _to_decimal(subject["credits"])
        except KeyError:
            raise CGPAError(f"Subject {index} needs both grade points and credits.")
        if credits <= 0:
            raise CGPAError(f"Subject {index} credits must be greater than zero.")
        _clamp_error(gp, Decimal("0"), TEN, f"Subject {index} grade point")
        total_credits += credits
        weighted += gp * credits
    if total_credits == 0:
        raise CGPAError("Total credits must be greater than zero.")
    sgpa = weighted / total_credits
    return CGPAResult(
        value=sgpa,
        formula="SGPA = sum(grade point x credits) / sum(credits)",
        explanation=(
            "Credit-weighted semester GPA. Courses with more credits "
            "influence the semester result more heavily."
        ),
        extra={
            "total_credits": float(total_credits),
            "weighted_points": float(weighted),
            "subject_count": len(subjects),
            "kind": "semester_gpa",
        },
    )


def overall_cgpa(semester_results) -> CGPAResult:
    """Cumulative CGPA across semesters.

    ``semester_results`` is a list of dicts with ``sgpa`` and ``credits``.
    CGPA = sum(sgpa x semester credits) / sum(semester credits).
    """
    if not semester_results:
        raise CGPAError("Add at least one semester.")
    total_credits = Decimal("0")
    weighted = Decimal("0")
    for index, semester in enumerate(semester_results, start=1):
        try:
            sgpa = _to_decimal(semester["sgpa"])
            credits = _to_decimal(semester["credits"])
        except KeyError:
            raise CGPAError(f"Semester {index} needs both SGPA and credits.")
        if credits <= 0:
            raise CGPAError(f"Semester {index} credits must be greater than zero.")
        _clamp_error(sgpa, Decimal("0"), TEN, f"Semester {index} SGPA")
        total_credits += credits
        weighted += sgpa * credits
    if total_credits == 0:
        raise CGPAError("Total credits must be greater than zero.")
    cgpa = weighted / total_credits
    return CGPAResult(
        value=cgpa,
        formula="CGPA = sum(SGPA x semester credits) / sum(semester credits)",
        explanation=(
            "This is the cumulative CGPA across semesters (not a single "
            "semester GPA). Semesters with more credits weigh more."
        ),
        extra={
            "total_credits": float(total_credits),
            "semester_count": len(semester_results),
            "kind": "cumulative_cgpa",
        },
    )


def target_cgpa(
    *,
    current_cgpa,
    credits_completed,
    target_cgpa_value,
    credits_remaining,
) -> CGPAResult:
    """SGPA needed in remaining credits to reach a target CGPA.

    required_sgpa = (target * (done + remaining) - current * done) / remaining
    """
    current = _to_decimal(current_cgpa)
    done = _to_decimal(credits_completed)
    target = _to_decimal(target_cgpa_value)
    remaining = _to_decimal(credits_remaining)
    _clamp_error(current, Decimal("0"), TEN, "Current CGPA")
    _clamp_error(target, Decimal("0"), TEN, "Target CGPA")
    if done < 0:
        raise CGPAError("Credits completed cannot be negative.")
    if remaining <= 0:
        raise CGPAError("Credits remaining must be greater than zero.")
    total = done + remaining
    required = (target * total - current * done) / remaining
    extra = {
        "current_cgpa": float(current),
        "target_cgpa": float(target),
        "credits_completed": float(done),
        "credits_remaining": float(remaining),
        "kind": "target_cgpa",
    }
    if required < 0:
        extra["note"] = (
            "Your current CGPA already exceeds the target even with zero "
            "in remaining credits."
        )
        required_display = Decimal("0")
    elif required > TEN:
        extra["note"] = (
            "This target is not reachable on a 10-point scale with the "
            "credits you have remaining."
        )
        required_display = required
    else:
        extra["note"] = "Target is achievable on a 10-point scale."
        required_display = required
    return CGPAResult(
        value=required_display,
        formula=(
            "Required SGPA = (target x (completed + remaining) "
            "- current x completed) / remaining"
        ),
        explanation=(
            "Average grade point needed across remaining credits to reach "
            "the target cumulative CGPA."
        ),
        extra=extra,
    )


def get_conversion_preset(key: str):
    for preset in CONVERSION_PRESETS:
        if preset["key"] == key:
            return preset
    return None
