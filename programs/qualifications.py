"""Shared academic qualification taxonomy and difficulty mapping.

Used by project templates and MCQ questions (Phase 6). Qualification
applicability and difficulty stay distinct fields; the mapping only
*recommends* a difficulty for a single selected qualification and never
overwrites an explicitly chosen value.
"""
from django.core.exceptions import ValidationError


class Qualification:
    """Qualification codes shared with students.StudentProfile."""

    DIPLOMA = "DIPLOMA"
    BCA = "BCA"
    BTECH = "BTECH"
    OTHER = "OTHER"

    CHOICES = (
        (DIPLOMA, "Diploma"),
        (BCA, "BCA"),
        (BTECH, "B.Tech"),
        (OTHER, "Other"),
    )
    CODES = frozenset({code for code, _ in CHOICES})
    LABELS = dict(CHOICES)


class Difficulty:
    EASY = "EASY"
    MEDIUM = "MEDIUM"
    HARD = "HARD"

    CHOICES = (
        (EASY, "Easy"),
        (MEDIUM, "Medium"),
        (HARD, "Hard"),
    )
    CODES = frozenset({code for code, _ in CHOICES})


# Recommended default difficulty per qualification (spec sections 11 and 12).
DEFAULT_DIFFICULTY_BY_QUALIFICATION = {
    Qualification.DIPLOMA: Difficulty.EASY,
    Qualification.BCA: Difficulty.MEDIUM,
    Qualification.BTECH: Difficulty.HARD,
    Qualification.OTHER: Difficulty.MEDIUM,
}


def suggest_difficulty(qualifications: list[str]) -> str | None:
    """Mapped difficulty for exactly one qualification, else None.

    Multiple qualifications (or an implicit "all") have no single mapped
    value - the content manager must choose one explicitly.
    """
    if qualifications and len(qualifications) == 1:
        return DEFAULT_DIFFICULTY_BY_QUALIFICATION.get(qualifications[0])
    return None


def validate_qualifications(qualifications) -> list[str]:
    """Normalize and validate a qualification applicability list."""
    if not isinstance(qualifications, (list, tuple)) or not qualifications:
        raise ValidationError(
            "Select at least one applicable qualification."
        )
    codes = []
    for value in qualifications:
        code = str(value).strip().upper()
        if code not in Qualification.CODES:
            raise ValidationError(
                f"'{value}' is not a valid qualification. Choose from "
                "Diploma, BCA, B.Tech or Other."
            )
        if code not in codes:
            codes.append(code)
    return codes


def resolve_difficulty(qualifications, difficulty: str | None) -> str:
    """Apply the qualification applicability + difficulty rule.

    - one qualification: suggest (or keep) the mapped difficulty
    - multiple qualifications: an explicit difficulty is required
    """
    codes = validate_qualifications(qualifications)
    cleaned = (difficulty or "").strip().upper()
    if cleaned and cleaned not in Difficulty.CODES:
        raise ValidationError("Difficulty must be Easy, Medium or Hard.")
    if len(codes) == 1:
        return cleaned or DEFAULT_DIFFICULTY_BY_QUALIFICATION[codes[0]]
    if not cleaned:
        raise ValidationError(
            "Select a difficulty explicitly when multiple qualifications "
            "apply."
        )
    return cleaned
