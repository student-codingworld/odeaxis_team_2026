"""Internship Readiness Score from verified CodeAxis data.

Weights (fixed by specification, sum to 1.0):

- resume            0.20
- skills            0.25
- assessments       0.20
- projects          0.20
- certifications    0.10
- profile_completion 0.05

Each component is scored 0-100 from actual platform evidence. When no
qualifying evidence exists the component is marked ``assessed=False``
with a clear explanation - it is never silently treated as zero or full
marks. The overall score is the weighted average of assessed components
only, re-normalised across their weights so missing evidence neither
punishes nor rewards the student. Unassessed weight is reported
explicitly.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from django.db.models import Avg, Max

WEIGHTS = {
    "resume": 0.20,
    "skills": 0.25,
    "assessments": 0.20,
    "projects": 0.20,
    "certifications": 0.10,
    "profile_completion": 0.05,
}

PROFILE_FIELDS = [
    ("full_name", "Full name"),
    ("phone_number", "Phone number"),
    ("college_name", "College name"),
    ("academic_year", "Academic year"),
    ("semester", "Semester"),
    ("branch", "Branch"),
    ("profile_photo", "Profile photo"),
]


@dataclass
class ReadinessComponent:
    key: str
    label: str
    weight: float
    score: float | None  # None when unassessed
    assessed: bool
    explanation: str
    details: list[str] = field(default_factory=list)
    improvement: str = ""


@dataclass
class ReadinessReport:
    overall: float | None
    components: list[ReadinessComponent]
    unassessed_weight: float
    disclaimer: str = (
        "This score measures preparation according to CodeAxis criteria "
        "using verified platform data. It does not guarantee an "
        "internship or job."
    )

    def component_map(self) -> dict[str, ReadinessComponent]:
        return {c.key: c for c in self.components}


def _profile_completion_score(profile) -> tuple[float | None, list[str], str]:
    if profile is None:
        return None, [], "No student profile is available."
    filled = 0
    details: list[str] = []
    missing: list[str] = []
    for field_name, label in PROFILE_FIELDS:
        value = getattr(profile, field_name, None)
        if value not in (None, ""):
            filled += 1
        else:
            missing.append(label)
    score = round(filled / len(PROFILE_FIELDS) * 100, 1)
    details.append(f"{filled} of {len(PROFILE_FIELDS)} key profile fields completed.")
    if missing:
        details.append("Still missing: " + ", ".join(missing) + ".")
    improvement = (
        f"Complete {len(missing)} remaining profile field(s) to raise this "
        "component."
        if missing
        else "All tracked profile fields are complete."
    )
    return score, details, improvement


def _assessment_score(profile) -> tuple[float | None, list[str], str]:
    from examinations.models import ExamAttempt

    attempts = ExamAttempt.objects.filter(
        status=ExamAttempt.Status.GRADED,
        assignment__enrollment__student=profile,
    )
    if not attempts.exists():
        return (
            None,
            [],
            "Take and complete a CodeAxis examination so assessments can "
            "be scored from verified results.",
        )
    avg = attempts.aggregate(avg=Avg("percentage"), best=Max("percentage"))
    avg_pct = float(avg["avg"] or 0)
    best_pct = float(avg["best"] or 0)
    passed_count = attempts.filter(passed=True).count()
    # Blend average performance (70%) with best performance (30%).
    score = round(avg_pct * 0.7 + best_pct * 0.3, 1)
    details = [
        f"{attempts.count()} graded attempt(s); average {avg_pct:.1f}%, "
        f"best {best_pct:.1f}%.",
        f"{passed_count} attempt(s) passed.",
    ]
    improvement = (
        "Retake or complete more assessments to raise your average and "
        "best scores."
        if score < 80
        else "Maintain your assessment performance."
    )
    return score, details, improvement


def _project_score(profile) -> tuple[float | None, list[str], str]:
    from projects.models import ProjectAllocation, ProjectSubmission

    allocations = ProjectAllocation.objects.filter(enrollment__student=profile)
    if not allocations.exists():
        return (
            None,
            [],
            "Get a project allocated and submit work so project evidence "
            "can be verified.",
        )
    approved_allocations = allocations.filter(
        status=ProjectAllocation.Status.APPROVED
    ).count()
    submissions = ProjectSubmission.objects.filter(
        allocation__enrollment__student=profile
    )
    approved_submissions = submissions.filter(
        status=ProjectSubmission.Status.APPROVED
    )
    total = allocations.count()
    approval_rate = approved_allocations / total if total else 0.0

    marks_avg = approved_submissions.aggregate(avg=Avg("marks_awarded"))["avg"]
    max_marks_values = []
    for submission in approved_submissions.select_related(
        "allocation__project_template"
    ):
        template_max = getattr(
            submission.allocation.project_template, "maximum_marks", None
        )
        if template_max and submission.marks_awarded is not None:
            max_marks_values.append(
                float(submission.marks_awarded) / float(template_max) * 100
            )
    marks_score = (
        sum(max_marks_values) / len(max_marks_values)
        if max_marks_values
        else None
    )

    if marks_score is not None:
        score = round(approval_rate * 50 + marks_score * 0.5, 1)
    else:
        score = round(approval_rate * 100, 1)

    details = [
        f"{approved_allocations} of {total} allocation(s) approved.",
        f"{submissions.count()} submission(s) recorded.",
    ]
    if marks_avg is not None:
        details.append(f"Average marks on approved submissions: {marks_avg}.")
    improvement = (
        "Submit project work and address revision feedback until "
        "allocations are approved."
        if approval_rate < 1
        else "All current allocations are approved; keep the quality high."
    )
    return score, details, improvement


def _certification_score(profile) -> tuple[float | None, list[str], str]:
    from certificates.models import Certificate

    live = Certificate.objects.filter(
        enrollment__student=profile,
        status__in=[Certificate.Status.VALID, Certificate.Status.EXPIRED],
    )
    count = live.count()
    if count == 0:
        return (
            None,
            [],
            "Complete an eligible CodeAxis enrollment to earn a verified "
            "certificate.",
        )
    score = min(100.0, count * 50.0)
    details = [f"{count} verified certificate(s) on record."]
    improvement = (
        "Continue your enrollments to earn additional verified credentials."
        if count < 2
        else "Strong certification coverage for an intern profile."
    )
    return score, details, improvement


def _resume_component() -> ReadinessComponent:
    return ReadinessComponent(
        key="resume",
        label="Resume",
        weight=WEIGHTS["resume"],
        score=None,
        assessed=False,
        explanation=(
            "Resume evidence requires a consented, saved ATS report. Guest "
            "scans are not stored, so this component stays unassessed until "
            "a resume workflow is completed on your account."
        ),
        details=["No saved resume report is linked to this profile."],
        improvement=(
            "Run the ATS Resume Checker and save a report when that option "
            "is available on your account."
        ),
    )


def _skills_component(profile) -> ReadinessComponent:
    """Skills from verified exam performance in skill-relevant categories.

    Uses graded exam attempts as the verified skills signal - claimed
    skills on a profile are not treated as verified assessments.
    """
    from examinations.models import ExamAttempt

    attempts = ExamAttempt.objects.filter(
        status=ExamAttempt.Status.GRADED,
        assignment__enrollment__student=profile,
    ).select_related("assignment__template")

    if not attempts.exists():
        return ReadinessComponent(
            key="skills",
            label="Skills",
            weight=WEIGHTS["skills"],
            score=None,
            assessed=False,
            explanation=(
                "Skills are measured from verified assessment results. No "
                "graded assessments are linked to this profile yet."
            ),
            details=[],
            improvement=(
                "Complete a relevant technical assessment so your skills "
                "can be verified on the platform."
            ),
        )

    # Verified skill signal = pass rate blended with average percentage.
    total = attempts.count()
    passed = attempts.filter(passed=True).count()
    avg = float(attempts.aggregate(avg=Avg("percentage"))["avg"] or 0)
    pass_rate = passed / total if total else 0.0
    score = round(pass_rate * 50 + avg * 0.5, 1)
    details = [
        f"{passed} of {total} graded assessments passed.",
        f"Average assessment percentage: {avg:.1f}%.",
        "Claimed profile skills are not counted; only verified assessment "
        "results are used.",
    ]
    improvement = (
        "Improve your average assessment score and pass rate to raise "
        "verified skills."
        if score < 75
        else "Verified skills look strong; maintain them with advanced "
        "assessments."
    )
    return ReadinessComponent(
        key="skills",
        label="Skills",
        weight=WEIGHTS["skills"],
        score=score,
        assessed=True,
        explanation=(
            "Verified from graded CodeAxis assessments (pass rate 50% + "
            "average percentage 50%)."
        ),
        details=details,
        improvement=improvement,
    )


def compute_readiness(user) -> ReadinessReport:
    """Compute the readiness report for an authenticated student user."""
    profile = getattr(user, "student_profile", None)

    components: list[ReadinessComponent] = []

    components.append(_resume_component())
    components.append(_skills_component(profile))

    # Assessments
    score, details, improvement = _assessment_score(profile)
    components.append(
        ReadinessComponent(
            key="assessments",
            label="Assessments",
            weight=WEIGHTS["assessments"],
            score=score,
            assessed=score is not None,
            explanation=(
                "Average of graded exam percentages (70%) plus best "
                "attempt (30%) from verified CodeAxis results."
                if score is not None
                else "No graded exam attempts are linked to this profile."
            ),
            details=details,
            improvement=improvement,
        )
    )

    # Projects
    score, details, improvement = _project_score(profile)
    components.append(
        ReadinessComponent(
            key="projects",
            label="Projects",
            weight=WEIGHTS["projects"],
            score=score,
            assessed=score is not None,
            explanation=(
                "Allocation approval rate (50%) plus average marks "
                "percentage on approved submissions (50%)."
                if score is not None
                else "No project allocations are linked to this profile."
            ),
            details=details,
            improvement=improvement,
        )
    )

    # Certifications
    score, details, improvement = _certification_score(profile)
    components.append(
        ReadinessComponent(
            key="certifications",
            label="Certifications",
            weight=WEIGHTS["certifications"],
            score=score,
            assessed=score is not None,
            explanation=(
                "Verified live certificates (50 points each, capped at 100)."
                if score is not None
                else "No verified certificates are linked to this profile."
            ),
            details=details,
            improvement=improvement,
        )
    )

    # Profile completion
    score, details, improvement = _profile_completion_score(profile)
    components.append(
        ReadinessComponent(
            key="profile_completion",
            label="Profile completion",
            weight=WEIGHTS["profile_completion"],
            score=score,
            assessed=score is not None,
            explanation=(
                "Share of key profile fields actually completed."
                if score is not None
                else "No student profile is available."
            ),
            details=details,
            improvement=improvement,
        )
    )

    # Weighted overall over assessed components only.
    assessed = [c for c in components if c.assessed and c.score is not None]
    unassessed_weight = round(
        sum(c.weight for c in components if not c.assessed), 4
    )
    if assessed:
        weight_sum = sum(c.weight for c in assessed)
        overall = round(
            sum(c.score * c.weight for c in assessed) / weight_sum, 1
        )
    else:
        overall = None

    return ReadinessReport(
        overall=overall,
        components=components,
        unassessed_weight=unassessed_weight,
    )


def improvement_opportunities(report: ReadinessReport) -> list[dict]:
    """Concrete next steps sorted by weighted upside (no arbitrary bonuses)."""
    steps: list[dict] = []
    for component in report.components:
        if component.score is None:
            upside = component.weight * 100
            steps.append(
                {
                    "label": component.label,
                    "action": component.improvement or component.explanation,
                    "potential_points": round(upside, 1),
                    "unassessed": True,
                }
            )
        elif component.score < 100:
            # Maximum theoretical gain if this component reached 100.
            gain = (100 - component.score) * component.weight
            steps.append(
                {
                    "label": component.label,
                    "action": component.improvement or component.explanation,
                    "potential_points": round(gain, 1),
                    "unassessed": False,
                }
            )
    steps.sort(key=lambda s: -s["potential_points"])
    return steps[:8]
