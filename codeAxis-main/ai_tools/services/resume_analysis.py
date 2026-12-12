"""Rule-based role matching and resume analysis.

Calculates a 0-100 estimated role-match from documented factors and
builds prioritised recommendations. No external AI provider is required.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .role_profiles import get_profile

# Extra terms used only for role matching detection (beyond the ATS
# skill dictionary) so role profiles can reference skills like networking.
EXTRA_MATCH_TERMS = {
    "networking",
    "hibernate",
    "maven",
    "junit",
    "monitoring",
    "security",
    "terraform",
    "ansible",
    "jenkins",
    "power bi",
    "tableau",
    "statistics",
    "etl",
    "excel",
    "data analysis",
    "data analytics",
    "spring boot",
    "spring",
    "ci/cd",
    "rest api",
    "rest apis",
    "rest",
}

JD_STOPWORDS = {
    "the", "and", "for", "with", "you", "our", "are", "will", "can",
    "have", "has", "work", "team", "job", "role", "year", "years",
    "experience", "required", "preferred", "must", "should", "etc",
    "using", "use", "strong", "good", "well", "ability", "skills",
    "knowledge", "understanding", "including", "within", "other",
    "ensure", "provide", "support", "develop", "building", "experience",
}


def _term_present(text_lower: str, term: str) -> bool:
    pattern = r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])"
    return bool(re.search(pattern, text_lower))


def detect_role_skills(text_lower: str, skills: list[str]) -> list[str]:
    return [s for s in skills if _term_present(text_lower, s)]


def extract_jd_keywords(job_description: str, limit: int = 12) -> list[str]:
    """Extract frequent meaningful tokens from a job description."""
    if not job_description:
        return []
    tokens = re.findall(r"[a-z][a-z+#/.]{1,}", job_description.lower())
    counts: dict[str, int] = {}
    for token in tokens:
        if token in JD_STOPWORDS or len(token) < 3:
            continue
        counts[token] = counts.get(token, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [term for term, _ in ranked[:limit]]


@dataclass
class PriorityRecommendation:
    action: str
    stars: int  # 1-5 recommended priority
    explanation: str
    category: str = "general"


@dataclass
class AnalyzerReport:
    role_key: str
    role_label: str
    overall_resume_score: float
    role_match_percent: float
    detected_required: list[str]
    detected_preferred: list[str]
    missing_required: list[str]
    missing_preferred: list[str]
    strengths: list[str]
    weak_sections: list[str]
    keywords_to_consider: list[str]
    portfolio_projects: list[dict]
    certification_options: list[str]
    recommendations: list[PriorityRecommendation]
    program_recommendations: list[dict] = field(default_factory=list)
    job_description_used: bool = False
    jd_keyword_coverage: float | None = None
    ai_provider_used: bool = False
    parsing_warnings: list[str] = field(default_factory=list)


def _stars_from_gap(
    *,
    importance: float,
    gap_severity: float,
    actionable: bool,
    jd_relevant: bool,
) -> int:
    """Documented star-priority mapping (1-5).

    raw = importance*2 + gap_severity*2 + (1 if actionable) + (1 if JD-relevant)
    - Required-skill gaps (1.0, 1.0, actionable) score 5+ without a JD.
    - Preferred-skill gaps (0.6, 0.6, actionable) score ~3 without a JD.
    - JD-relevant actions gain one star of priority.
    """
    raw = importance * 2.0 + gap_severity * 2.0
    if actionable:
        raw += 1.0
    if jd_relevant:
        raw += 1.0
    if raw >= 5.0:
        return 5
    if raw >= 4.0:
        return 4
    if raw >= 3.0:
        return 3
    if raw >= 2.0:
        return 2
    return 1


def analyze_resume_for_role(
    text: str,
    role_key: str,
    *,
    job_description: str = "",
    experience_level: str = "entry",
    base_report=None,
    program_recommendations: list[dict] | None = None,
) -> AnalyzerReport:
    """Analyse resume text against a role profile.

    ``base_report`` may be a previously computed ATSReport whose overall
    score is reused for the resume-quality component so evidence is not
    double-counted.
    """
    profile = get_profile(role_key)
    if profile is None:
        raise ValueError(f"Unknown role: {role_key}")

    text_lower = (text or "").lower()
    required = profile["required_skills"]
    preferred = profile["preferred_skills"]

    detected_required = detect_role_skills(text_lower, required)
    detected_preferred = detect_role_skills(text_lower, preferred)
    missing_required = [s for s in required if s not in detected_required]
    missing_preferred = [s for s in preferred if s not in detected_preferred]

    # --- Role match (0-100) from documented factors --------------------
    # Required coverage: 40 points
    req_ratio = (
        len(detected_required) / len(required) if required else 1.0
    )
    # Preferred coverage: 25 points
    pref_ratio = (
        len(detected_preferred) / len(preferred) if preferred else 1.0
    )
    # Experience relevance: 15 points
    exp_hits = detect_role_skills(text_lower, profile["experience_keywords"])
    exp_ratio = (
        min(1.0, len(exp_hits) / 3) if profile["experience_keywords"] else 0.0
    )
    # Project evidence: 10 points (projects section + role skill overlap)
    has_projects = bool(
        re.search(r"(?<![a-z])(projects?|portfolio)(?![a-z])", text_lower)
    )
    project_score = 0.0
    if has_projects:
        project_score = 0.5
        overlap = set(detected_required) | set(detected_preferred)
        project_score += min(0.5, len(overlap) / 10)

    # Job-description coverage: 10 points when a JD is supplied.
    jd_coverage = None
    jd_keywords: list[str] = []
    jd_hits = 0
    if job_description.strip():
        jd_keywords = extract_jd_keywords(job_description)
        if jd_keywords:
            jd_hits = sum(1 for kw in jd_keywords if kw in text_lower)
            jd_coverage = round(jd_hits / len(jd_keywords) * 100, 1)
        else:
            jd_coverage = 0.0

    match = (
        req_ratio * 40
        + pref_ratio * 25
        + exp_ratio * 15
        + project_score * 10
    )
    if job_description.strip():
        jd_points = (jd_coverage or 0) / 100 * 10
        match += jd_points
    else:
        # Without a JD the remaining 10 points are redistributed so the
        # scale stays 0-100 on comparable factors only.
        match = match / 90 * 100

    match = max(0.0, min(100.0, match))

    # --- Overall resume score ------------------------------------------
    if base_report is not None:
        overall = base_report.overall
    else:
        from .ats_scoring import score_resume

        overall = score_resume(text).overall

    # --- Strengths ------------------------------------------------------
    strengths: list[str] = []
    for skill in detected_required:
        strengths.append(f"Required skill demonstrated in the resume: {skill}.")
    for skill in detected_preferred[:6]:
        strengths.append(f"Preferred skill found: {skill}.")
    if exp_hits:
        strengths.append(
            "Experience language relevant to the role appears in the "
            "resume (for example: "
            + ", ".join(exp_hits[:4])
            + ")."
        )
    if has_projects:
        strengths.append("A projects or portfolio section is present.")

    # --- Weak sections --------------------------------------------------
    weak_sections: list[str] = []
    if missing_required:
        weak_sections.append(
            "Required skills not demonstrated in the provided resume: "
            + ", ".join(missing_required)
            + "."
        )
    if not has_projects:
        weak_sections.append(
            "No projects or portfolio section was found - project "
            "evidence is critical for student and early-career resumes."
        )
    if not exp_hits and experience_level in {"mid", "senior"}:
        weak_sections.append(
            "Experience descriptions do not clearly use role-relevant "
            "language (for example API, pipeline, dashboard)."
        )

    # --- Star-priority recommendations ---------------------------------
    recommendations: list[PriorityRecommendation] = []
    jd_set = set(jd_keywords)
    for skill in missing_required:
        recommendations.append(
            PriorityRecommendation(
                action=(
                    f"Add truthful evidence for {skill} (skills section "
                    f"plus a project or experience bullet that uses it)."
                ),
                stars=_stars_from_gap(
                    importance=1.0,
                    gap_severity=1.0,
                    actionable=True,
                    jd_relevant=skill in jd_set,
                ),
                explanation=(
                    "Required for the target role and absent from the "
                    "provided resume, so it carries maximum priority."
                ),
                category="skill",
            )
        )
    for skill in missing_preferred[:5]:
        recommendations.append(
            PriorityRecommendation(
                action=(
                    f"If you have used {skill}, add a short achievement "
                    f"bullet; otherwise consider learning it via a small "
                    f"project."
                ),
                stars=_stars_from_gap(
                    importance=0.6,
                    gap_severity=0.6,
                    actionable=True,
                    jd_relevant=skill in jd_set,
                ),
                explanation=(
                    "Preferred skill with moderate impact on role match; "
                    "priority rises when the job description mentions it."
                ),
                category="skill",
            )
        )
    if not has_projects:
        top_project = profile["portfolio_projects"][0]
        recommendations.append(
            PriorityRecommendation(
                action=(
                    f"Build and document the project: {top_project['title']}."
                ),
                stars=_stars_from_gap(
                    importance=0.9,
                    gap_severity=0.9,
                    actionable=True,
                    jd_relevant=True,
                ),
                explanation=(
                    "Project evidence is heavily weighted for student and "
                    "entry-level role matching."
                ),
                category="project",
            )
        )
    # Job-description keyword gaps
    if job_description.strip() and jd_keywords:
        covered = [kw for kw in jd_keywords if kw in text_lower]
        gaps = [kw for kw in jd_keywords if kw not in text_lower]
        if gaps:
            recommendations.append(
                PriorityRecommendation(
                    action=(
                        "Where truthful, reflect job-description keywords "
                        "you genuinely match: " + ", ".join(gaps[:6]) + "."
                    ),
                    stars=_stars_from_gap(
                        importance=0.7,
                        gap_severity=0.7,
                        actionable=True,
                        jd_relevant=True,
                    ),
                    explanation=(
                        f"Job-description keyword coverage is "
                        f"{jd_coverage}% ({len(covered)}/{len(jd_keywords)})."
                    ),
                    category="keywords",
                )
            )
    recommendations.sort(key=lambda r: (-r.stars, r.category, r.action))
    recommendations = recommendations[:10]

    # --- Keywords to consider -------------------------------------------
    keywords_to_consider = [
        s for s in (missing_required + missing_preferred) if s not in jd_set
    ][:10]
    if job_description.strip():
        keywords_to_consider = list(
            dict.fromkeys(
                [kw for kw in jd_keywords if kw not in text_lower]
                + keywords_to_consider
            )
        )[:12]

    return AnalyzerReport(
        role_key=role_key,
        role_label=profile["label"],
        overall_resume_score=overall,
        role_match_percent=round(match, 1),
        detected_required=detected_required,
        detected_preferred=detected_preferred,
        missing_required=missing_required,
        missing_preferred=missing_preferred,
        strengths=strengths[:10],
        weak_sections=weak_sections,
        keywords_to_consider=keywords_to_consider,
        portfolio_projects=profile["portfolio_projects"],
        certification_options=profile["certification_options"],
        recommendations=recommendations,
        program_recommendations=list(program_recommendations or []),
        job_description_used=bool(job_description.strip()),
        jd_keyword_coverage=jd_coverage,
        ai_provider_used=False,
    )
