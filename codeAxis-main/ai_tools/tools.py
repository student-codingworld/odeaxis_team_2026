"""Registry of public AI Tools.

A single source of truth for tool metadata used by the landing page,
navbar integration and per-tool views. New tools are added here (plus a
URL route and view) without restructuring the application.
"""

from django.urls import reverse


def _tool(
    *,
    key,
    url_name,
    name,
    icon,
    description,
    benefit,
    availability="Free",
    meta_description="",
):
    return {
        "key": key,
        "url_name": url_name,
        "url": reverse(url_name),
        "name": name,
        "icon": icon,
        "description": description,
        "benefit": benefit,
        "availability": availability,
        "meta_description": meta_description or description,
    }


def get_tools():
    """Return every published tool, ordered for the landing page."""
    return [
        _tool(
            key="ats_resume_checker",
            url_name="ai_tools:ats_resume_checker",
            name="ATS Resume Checker",
            icon="bi-file-earmark-check",
            description=(
                "Upload a PDF or DOCX resume and get an instant compatibility,"
                " formatting, skills and keyword report - no account required."
            ),
            benefit="See how well your resume parses before an ATS does.",
            meta_description=(
                "Free ATS resume checker. Upload a PDF or DOCX and get "
                "ATS compatibility, formatting, skills and keyword scores "
                "instantly - no sign-up required."
            ),
        ),
        _tool(
            key="resume_analyzer",
            url_name="ai_tools:resume_analyzer",
            name="AI Resume Analyzer",
            icon="bi-search-heart",
            description=(
                "Deep, target-role analysis of your resume with strengths,"
                " skill gaps, project ideas and prioritised next steps."
            ),
            benefit="Role-specific recommendations for Python, Java, Data"
            " Analyst, Cloud and DevOps paths.",
            meta_description=(
                "Free resume analyzer for students. Pick a target role and "
                "get strengths, missing skills, project suggestions and "
                "prioritised next steps."
            ),
        ),
        _tool(
            key="career_roadmap",
            url_name="ai_tools:career_roadmap",
            name="Career Roadmap Generator",
            icon="bi-signpost-split",
            description=(
                "Generate a structured learning roadmap for your target role,"
                " adapted to your level and daily study time."
            ),
            benefit="A stage-by-stage plan with practice tasks and completion"
            " criteria.",
            meta_description=(
                "Free career roadmap generator for students. Choose a role, "
                "level and study time to get a structured learning path with "
                "practice tasks."
            ),
        ),
        _tool(
            key="internship_readiness",
            url_name="ai_tools:internship_readiness",
            name="Internship Readiness Score",
            icon="bi-speedometer2",
            description=(
                "Measure your internship preparation using verified CodeAxis"
                " data across resume, skills, assessments, projects and more."
            ),
            benefit="A transparent weighted score with concrete improvement"
            " steps.",
            availability="Free for students",
            meta_description=(
                "Check your internship readiness score from verified "
                "CodeAxis data - resume, skills, assessments, projects, "
                "certifications and profile completion."
            ),
        ),
        _tool(
            key="cgpa_calculator",
            url_name="ai_tools:cgpa_calculator",
            name="CGPA and Percentage Calculator",
            icon="bi-calculator",
            description=(
                "Convert CGPA to percentage and back, calculate semester GPA"
                " and plan a target CGPA - fully free."
            ),
            benefit="Credit-weighted calculations with clearly explained"
            " formulas.",
            meta_description=(
                "Free CGPA and percentage calculator. Convert CGPA to "
                "percentage, calculate semester GPA, overall CGPA and target "
                "CGPA with explained formulas."
            ),
        ),
    ]


def get_tool(key):
    """Return one tool dict by key, or None if unknown."""
    for tool in get_tools():
        if tool["key"] == key:
            return tool
    return None
