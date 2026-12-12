"""Generate level- and time-adapted roadmaps from structured templates.

Deterministic rules only - no AI API. Stage durations are derived from
relative weights and the learner's daily minutes; intermediate/advanced
learners skip or compress early foundation stages.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from django.utils import timezone

from .roadmap_templates import LEVEL_START_INDEX, get_template

MIN_MINUTES_PER_DAY = 15
MAX_MINUTES_PER_DAY = 600
MIN_TOTAL_WEEKS = 1
MAX_TOTAL_WEEKS = 104


@dataclass
class RoadmapStage:
    index: int
    title: str
    learn: str
    why: str
    practice: list[str]
    project: str
    criteria: str
    certification: str | None
    estimated_weeks: float
    estimated_hours: float
    program_hint: str | None = None


@dataclass
class Roadmap:
    role_key: str
    role_label: str
    level: str
    minutes_per_day: int
    total_weeks: float
    total_hours: float
    stages: list[RoadmapStage] = field(default_factory=list)
    skipped_foundations: list[str] = field(default_factory=list)
    current_skills: list[str] = field(default_factory=list)
    target_completion_weeks: int | None = None
    pace_note: str = ""

    @property
    def target_date(self):
        return timezone.localdate() + timedelta(weeks=self.total_weeks)


def _clamp_minutes(minutes: int) -> int:
    return max(MIN_MINUTES_PER_DAY, min(MAX_MINUTES_PER_DAY, int(minutes)))


def generate_roadmap(
    role_key: str,
    *,
    level: str = "beginner",
    minutes_per_day: int = 60,
    current_skills: list[str] | None = None,
    target_completion_weeks: int | None = None,
) -> Roadmap:
    template = get_template(role_key)
    if template is None:
        raise ValueError(f"Unknown role: {role_key}")
    if level not in LEVEL_START_INDEX:
        raise ValueError(f"Unknown level: {level}")

    minutes_per_day = _clamp_minutes(minutes_per_day)
    current_skills = [s.strip().lower() for s in (current_skills or []) if s.strip()]

    all_stages = template["stages"]
    start = LEVEL_START_INDEX[level]
    skipped = [s["title"] for s in all_stages[:start]]
    active = all_stages[start:]

    # If the learner already lists a stage-matching skill set in the
    # first active stage's title words, compress that stage slightly.
    weekly_minutes = minutes_per_day * 7
    total_weight = sum(s["weight"] for s in active) or 1

    # Default: scale weights so total ≈ 12 weeks at 60 min/day; then
    # scale by intensity relative to that baseline.
    baseline_weekly_minutes = 60 * 7
    intensity = weekly_minutes / baseline_weekly_minutes
    base_total_weeks = 12.0 * (total_weight / 30.0)  # 30 ≈ typical total weight
    total_weeks = base_total_weeks / max(intensity, 0.25)

    stages: list[RoadmapStage] = []
    for offset, stage in enumerate(active, start=1):
        stage_weeks = total_weeks * (stage["weight"] / total_weight)
        # Never show less than a few days of work for any stage.
        stage_weeks = max(stage_weeks, 0.5)
        hours = stage_weeks * (weekly_minutes / 60.0)
        practice_items = [
            line.strip()
            for line in (stage.get("practice") or "").split(".")
            if line.strip()
        ]
        if not practice_items:
            practice_items = [stage.get("practice") or ""]
        stages.append(
            RoadmapStage(
                index=offset,
                title=stage["title"],
                learn=stage["learn"],
                why=stage["why"],
                practice=practice_items,
                project=stage["project"],
                criteria=stage["criteria"],
                certification=stage.get("certification"),
                estimated_weeks=round(stage_weeks, 1),
                estimated_hours=round(hours, 1),
            )
        )

    total_weeks = round(sum(s.estimated_weeks for s in stages), 1)
    total_weeks = max(MIN_TOTAL_WEEKS, min(MAX_TOTAL_WEEKS, total_weeks))
    total_hours = round(sum(s.estimated_hours for s in stages), 1)

    pace_note = (
        f"Assuming {minutes_per_day} minutes per day "
        f"({round(minutes_per_day * 7 / 60, 1)} hours/week)."
    )
    if level == "intermediate":
        pace_note += " Intermediate level: early foundation stages are skipped."
    elif level == "advanced":
        pace_note += (
            " Advanced level: foundations are skipped; focus is on depth "
            "and portfolio evidence."
        )

    # Optional target completion: warn when the plan overruns.
    if target_completion_weeks:
        if total_weeks > target_completion_weeks:
            pace_note += (
                f" At this pace the plan needs about {total_weeks} weeks, "
                f"which is longer than your {target_completion_weeks}-week "
                "target - increase daily minutes or reduce scope."
            )
        else:
            pace_note += (
                f" This fits within your {target_completion_weeks}-week "
                "target."
            )

    return Roadmap(
        role_key=role_key,
        role_label=template["label"],
        level=level,
        minutes_per_day=minutes_per_day,
        total_weeks=total_weeks,
        total_hours=total_hours,
        stages=stages,
        skipped_foundations=skipped,
        current_skills=current_skills,
        target_completion_weeks=target_completion_weeks,
        pace_note=pace_note,
    )


def roadmap_to_dict(roadmap: Roadmap) -> dict:
    """JSON-serialisable snapshot for optional authenticated saving."""
    return {
        "role_key": roadmap.role_key,
        "role_label": roadmap.role_label,
        "level": roadmap.level,
        "minutes_per_day": roadmap.minutes_per_day,
        "total_weeks": roadmap.total_weeks,
        "total_hours": roadmap.total_hours,
        "skipped_foundations": roadmap.skipped_foundations,
        "current_skills": roadmap.current_skills,
        "target_completion_weeks": roadmap.target_completion_weeks,
        "pace_note": roadmap.pace_note,
        "stages": [
            {
                "index": s.index,
                "title": s.title,
                "learn": s.learn,
                "why": s.why,
                "practice": s.practice,
                "project": s.project,
                "criteria": s.criteria,
                "certification": s.certification,
                "estimated_weeks": s.estimated_weeks,
                "estimated_hours": s.estimated_hours,
            }
            for s in roadmap.stages
        ],
    }
