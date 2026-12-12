"""Deterministic ATS resume scoring engine.

Every score is computed from documented rules over the extracted text.
No external AI provider is required. The engine never invents numbers:
each component returns a 0-100 score plus a human explanation of what
was measured.

Component weights for the overall ATS score (sum to 1.0):

- ats_compatibility  0.20  (structure the parser could read cleanly)
- formatting         0.15  (contact block, length, action language)
- skills             0.25  (breadth of recognised technical skills)
- keywords           0.15  (common professional keyword coverage)
- experience         0.15  (experience section evidence and quantification)
- education          0.10  (education section presence and clarity)

When the visitor has not chosen a target role the engine reports general
resume quality only and does not claim role-specific relevance.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

WEIGHTS = {
    "ats_compatibility": 0.20,
    "formatting": 0.15,
    "skills": 0.25,
    "keywords": 0.15,
    "experience": 0.15,
    "education": 0.10,
}

COMPONENT_EXPLANATIONS = {
    "ats_compatibility": (
        "How cleanly an applicant tracking system could read the file: "
        "extractable text, no encryption problems, reasonable document size."
    ),
    "formatting": (
        "Basic resume hygiene: contact details, sensible length, action "
        "verbs and a clear structure that parses well."
    ),
    "skills": (
        "Breadth of recognised technical and tooling skills found in the "
        "text. This is not a judgement of your skill level, only of "
        "what is written down."
    ),
    "keywords": (
        "Coverage of common professional keywords recruiters and ATS "
        "filters often look for (for example collaboration, delivery, "
        "quality, documentation)."
    ),
    "experience": (
        "Evidence of work experience: an experience section, role titles, "
        "and quantified achievements (numbers, percentages, metrics)."
    ),
    "education": (
        "Presence and clarity of an education section with a recognised "
        "qualification label."
    ),
}

SECTION_PATTERNS = {
    "summary": r"\b(summary|objective|profile|about me)\b",
    "experience": r"\b(work\s+experience|professional\s+experience|employment|experience|internships?)\b",
    "education": r"\b(education|academic|qualifications?|degrees?|bachelor|b\.?tech|m\.?tech|bca|mca|diploma|high\s+school)\b",
    "skills": r"\b(skills|technical\s+skills|competencies|technologies|tech\s+stack)\b",
    "projects": r"\b(projects?|portfolio|capstone)\b",
    "certifications": r"\b(certifications?|certificates?|courses?|training)\b",
}

# Recognised technical skills (lowercase). Kept general so the engine
# stays honest for visitors who have not selected a target role.
TECH_SKILLS = {
    "python", "java", "javascript", "typescript", "c", "c++", "c#", "go",
    "rust", "php", "ruby", "kotlin", "swift", "sql", "html", "css",
    "react", "angular", "vue", "next.js", "node.js", "express",
    "django", "flask", "fastapi", "spring", "spring boot", "laravel",
    "rails", "graphql", "rest", "rest api", "rest apis",
    "mysql", "postgresql", "mongodb", "redis", "sqlite", "oracle",
    "aws", "azure", "gcp", "docker", "kubernetes", "terraform",
    "jenkins", "git", "github", "gitlab", "bitbucket", "linux",
    "bash", "powershell", "html5", "css3", "sass", "bootstrap",
    "tailwind", "jquery", "xml", "json", "yaml",
    "pandas", "numpy", "matplotlib", "seaborn", "scikit-learn",
    "tensorflow", "pytorch", "machine learning", "deep learning",
    "data analysis", "data analytics", "power bi", "tableau", "excel",
    "statistics", "etl", "airflow", "spark", "hadoop",
    "ci/cd", "devops", "agile", "scrum", "jira", "ansible",
    "nginx", "firebase", "supabase", "graphql",
}

PROFESSIONAL_KEYWORDS = {
    "team", "collaboration", "communication", "problem solving",
    "problem-solving", "leadership", "documentation", "testing",
    "debugging", "deployment", "api", "database", "responsive",
    "performance", "security", "version control", "code review",
    "agile", "sprint", "stakeholder", "deadline", "delivery",
    "optimization", "optimisation", "automation", "monitoring",
    "analysis", "design", "implementation", "integration",
}

ACTION_VERBS = {
    "built", "developed", "designed", "implemented", "created", "led",
    "improved", "optimized", "optimised", "automated", "deployed",
    "managed", "delivered", "introduced", "reduced", "increased",
    "migrated", "refactored", "tested", "mentored", "coordinated",
    "architected", "engineered", "streamlined", "established",
}

DEGREE_KEYWORDS = {
    "bachelor", "b.tech", "btech", "bca", "b.sc", "bcs", "master",
    "m.tech", "mtech", "mca", "m.sc", "mba", "diploma", "ph.d",
    "degree", "graduation", "postgraduate", "undergraduate",
}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(
    r"(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{2,4}\)?[\s-]?)?\d{3,4}[\s-]?\d{3,4}"
)
LINKEDIN_RE = re.compile(r"linkedin\.com/in/", re.IGNORECASE)
GITHUB_RE = re.compile(r"github\.com/", re.IGNORECASE)


@dataclass
class ScoreComponent:
    key: str
    label: str
    score: float
    explanation: str
    details: list[str] = field(default_factory=list)


@dataclass
class ATSReport:
    overall: float
    components: list[ScoreComponent]
    detected_skills: list[str]
    missing_keywords: list[str]
    missing_sections: list[str]
    suggestions: list[str]
    warnings: list[str]
    word_count: int
    role_specific: bool = False

    def component_map(self) -> dict[str, float]:
        return {c.key: c.score for c in self.components}


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _find_sections(text_lower: str) -> dict[str, bool]:
    return {
        name: bool(re.search(pattern, text_lower))
        for name, pattern in SECTION_PATTERNS.items()
    }


def _score_ats_compatibility(text: str, parse_warnings: list[str]) -> ScoreComponent:
    score = 100.0
    details: list[str] = []
    if parse_warnings:
        score -= 15 * len(parse_warnings)
        details.append(
            f"{len(parse_warnings)} parsing warning(s) were reported."
        )
    words = len(text.split())
    if words < 50:
        score -= 40
        details.append("Very little text was extracted from the document.")
    elif words < 120:
        score -= 15
        details.append("The document is on the short side for a resume.")
    else:
        details.append("A useful amount of text was extracted.")
    # Tabular-only or symbol-heavy content hurts ATS readability.
    pipe_rows = text.count("|")
    if pipe_rows > 40:
        score -= 10
        details.append("Heavy table usage can confuse some ATS parsers.")
    return ScoreComponent(
        key="ats_compatibility",
        label="ATS compatibility",
        score=_clamp(score),
        explanation=COMPONENT_EXPLANATIONS["ats_compatibility"],
        details=details,
    )


def _score_formatting(text: str, sections: dict[str, bool]) -> ScoreComponent:
    score = 0.0
    details: list[str] = []
    if EMAIL_RE.search(text):
        score += 25
        details.append("Email address found.")
    else:
        details.append("No email address was detected in the text.")
    if PHONE_RE.search(text):
        score += 20
        details.append("Phone number found.")
    else:
        details.append("No phone number was detected in the text.")
    if LINKEDIN_RE.search(text) or GITHUB_RE.search(text):
        score += 10
        details.append("LinkedIn or GitHub profile link found.")
    words = len(text.split())
    if 250 <= words <= 900:
        score += 25
        details.append("Length is within a typical resume range.")
    elif 120 <= words < 250 or 900 < words <= 1400:
        score += 15
        details.append("Length is acceptable but could be tightened.")
    else:
        score += 5
        details.append("Length is unusual for a one-to-two page resume.")
    present = sum(1 for v in sections.values() if v)
    score += min(20, present * 4)
    details.append(f"{present} standard resume section heading(s) detected.")
    return ScoreComponent(
        key="formatting",
        label="Formatting",
        score=_clamp(score),
        explanation=COMPONENT_EXPLANATIONS["formatting"],
        details=details,
    )


def _detect_skills(text_lower: str) -> list[str]:
    found: list[str] = []
    for skill in sorted(TECH_SKILLS):
        # Word-boundary style match; skills with symbols handled loosely.
        pattern = r"(?<![a-z0-9])" + re.escape(skill) + r"(?![a-z0-9])"
        if re.search(pattern, text_lower):
            found.append(skill)
    return found


def _score_skills(detected: list[str]) -> ScoreComponent:
    count = len(detected)
    # 0 skills -> 0; 15+ recognised skills -> 100. Linear in between.
    score = _clamp(count / 15 * 100)
    details = [
        f"{count} recognised technical skill(s) detected.",
        "This measures what is written on the resume, not proven ability.",
    ]
    return ScoreComponent(
        key="skills",
        label="Skills",
        score=score,
        explanation=COMPONENT_EXPLANATIONS["skills"],
        details=details,
    )


def _score_keywords(text_lower: str) -> tuple[ScoreComponent, list[str]]:
    found = [kw for kw in PROFESSIONAL_KEYWORDS if kw in text_lower]
    score = _clamp(len(found) / 10 * 100)
    details = [
        f"{len(found)} of 10+ common professional keywords detected.",
    ]
    return ScoreComponent(
        key="keywords",
        label="Keywords",
        score=score,
        explanation=COMPONENT_EXPLANATIONS["keywords"],
        details=details,
    ), sorted(PROFESSIONAL_KEYWORDS - set(found))


def _score_experience(text: str, text_lower: str, sections: dict[str, bool]) -> ScoreComponent:
    score = 0.0
    details: list[str] = []
    if sections["experience"]:
        score += 40
        details.append("An experience or employment section was detected.")
    else:
        details.append("No clear experience/employment section was detected.")
    titles = sum(
        1
        for verb in ACTION_VERBS
        if re.search(rf"(?<![a-z]){verb}(?![a-z])", text_lower)
    )
    if titles >= 5:
        score += 30
        details.append("Strong use of action verbs.")
    elif titles >= 2:
        score += 18
        details.append("Some action verbs were found; add more per role.")
    elif titles >= 1:
        score += 8
        details.append("Only one action verb was found.")
    else:
        details.append("No common action verbs (built, developed, led...) found.")
    metrics = len(re.findall(r"\d+\s*%|\b\d{2,}\b", text))
    if metrics >= 5:
        score += 30
        details.append("Good use of numbers and metrics in achievements.")
    elif metrics >= 2:
        score += 18
        details.append("A few metrics found; quantify more achievements.")
    elif metrics >= 1:
        score += 8
        details.append("Only one numeric achievement was detected.")
    else:
        details.append(
            "No quantified achievements (percentages or large numbers) found."
        )
    return ScoreComponent(
        key="experience",
        label="Experience",
        score=_clamp(score),
        explanation=COMPONENT_EXPLANATIONS["experience"],
        details=details,
    )


def _score_education(text_lower: str, sections: dict[str, bool]) -> ScoreComponent:
    score = 0.0
    details: list[str] = []
    if sections["education"]:
        score += 50
        details.append("An education-related section was detected.")
    else:
        details.append("No education section was detected.")
    if any(kw in text_lower for kw in DEGREE_KEYWORDS):
        score += 40
        details.append("A recognised degree or qualification keyword was found.")
    else:
        details.append(
            "No degree keyword (Bachelor, B.Tech, Diploma...) was found."
        )
    if re.search(r"\b(20\d{2}|19\d{2})\b", text_lower):
        score += 10
        details.append("Graduation or attendance years appear in the text.")
    else:
        details.append("No graduation year was detected.")
    return ScoreComponent(
        key="education",
        label="Education",
        score=_clamp(score),
        explanation=COMPONENT_EXPLANATIONS["education"],
        details=details,
    )


def _build_suggestions(
    components: dict[str, ScoreComponent],
    detected_skills: list[str],
    missing_keywords: list[str],
    missing_sections: list[str],
) -> list[str]:
    suggestions: list[str] = []
    if "experience" in missing_sections:
        suggestions.append(
            "Add a Work Experience (or Internships) section, even if the "
            "roles were college projects or freelance work."
        )
    if "education" in missing_sections:
        suggestions.append(
            "Add an Education section with your qualification, college "
            "and graduation year."
        )
    if "skills" in missing_sections:
        suggestions.append(
            "Add a dedicated Skills section so ATS keyword filters can "
            "find your technical skills quickly."
        )
    if "projects" in missing_sections:
        suggestions.append(
            "Include a Projects section - concrete project evidence "
            "strengthens a student resume significantly."
        )
    if components["experience"].score < 50:
        suggestions.append(
            "Quantify achievements with numbers (for example 'reduced "
            "load time by 40%') wherever you honestly can."
        )
    if components["formatting"].score < 60:
        suggestions.append(
            "Ensure your email and phone number appear as plain text near "
            "the top of the resume."
        )
    if len(detected_skills) < 5:
        suggestions.append(
            "List more of the technologies you have actually used "
            "(languages, frameworks, databases, tools)."
        )
    if missing_keywords:
        top = ", ".join(missing_keywords[:5])
        suggestions.append(
            f"Consider weaving in relevant keywords such as: {top} - only "
            "where they truthfully describe your work."
        )
    if len(suggestions) < 3:
        suggestions.append(
            "Keep the resume to one or two pages, use standard section "
            "headings, and save as PDF unless a job posting asks otherwise."
        )
    return suggestions[:8]


def score_resume(text: str, parse_warnings: list[str] | None = None) -> ATSReport:
    """Score extracted resume text and return a transparent report."""
    parse_warnings = list(parse_warnings or [])
    text = text or ""
    text_lower = text.lower()
    words = len(text.split())

    sections = _find_sections(text_lower)
    missing_sections = [name for name, present in sections.items() if not present]

    detected_skills = _detect_skills(text_lower)
    skills_component = _score_skills(detected_skills)
    keywords_component, missing_keywords = _score_keywords(text_lower)

    components_list = [
        _score_ats_compatibility(text, parse_warnings),
        _score_formatting(text, sections),
        skills_component,
        keywords_component,
        _score_experience(text, text_lower, sections),
        _score_education(text_lower, sections),
    ]
    component_map = {c.key: c for c in components_list}
    overall = _clamp(
        sum(component_map[key].score * weight for key, weight in WEIGHTS.items())
    )

    suggestions = _build_suggestions(
        component_map, detected_skills, missing_keywords, missing_sections
    )

    return ATSReport(
        overall=round(overall, 1),
        components=components_list,
        detected_skills=detected_skills,
        missing_keywords=missing_keywords[:15],
        missing_sections=missing_sections,
        suggestions=suggestions,
        warnings=parse_warnings,
        word_count=words,
        role_specific=False,
    )
