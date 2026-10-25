"""Configurable target-role profiles for the Resume Analyzer.

Adding a new role means adding one entry here - the scoring engine and
recommendation builder iterate over the shared structure and do not need
rewriting.
"""
from __future__ import annotations

ROLE_PROFILES: dict[str, dict] = {
    "python_developer": {
        "key": "python_developer",
        "label": "Python Developer",
        "required_skills": [
            "python",
            "sql",
            "git",
        ],
        "preferred_skills": [
            "django",
            "flask",
            "fastapi",
            "rest",
            "rest api",
            "postgresql",
            "mysql",
            "mongodb",
            "testing",
            "docker",
            "linux",
            "javascript",
            "html",
            "css",
            "api",
            "ci/cd",
        ],
        "experience_keywords": [
            "backend",
            "api",
            "web application",
            "automation",
            "scripting",
            "microservice",
        ],
        "portfolio_projects": [
            {
                "title": "REST API with authentication",
                "why": (
                    "Building a documented REST API with token auth shows "
                    "employers concrete backend evidence that resumes often "
                    "miss."
                ),
                "skills": ["python", "rest api", "postgresql", "git"],
            },
            {
                "title": "Web dashboard with Django",
                "why": (
                    "A deployed Django project demonstrates server-side "
                    "rendering, ORM usage and deployment awareness."
                ),
                "skills": ["python", "django", "postgresql", "docker"],
            },
            {
                "title": "CLI automation tool",
                "why": (
                    "A focused automation script proves problem-solving with "
                    "Python beyond tutorials."
                ),
                "skills": ["python", "linux", "testing"],
            },
        ],
        "certification_options": [
            "Python programming assessments on CodeAxis",
            "Django web development project track",
        ],
        "program_keywords": ["python", "django", "backend", "web"],
    },
    "java_developer": {
        "key": "java_developer",
        "label": "Java Developer",
        "required_skills": [
            "java",
            "sql",
            "git",
        ],
        "preferred_skills": [
            "spring",
            "spring boot",
            "rest",
            "rest api",
            "mysql",
            "postgresql",
            "hibernate",
            "maven",
            "junit",
            "docker",
            "linux",
            "javascript",
            "html",
            "css",
        ],
        "experience_keywords": [
            "backend",
            "enterprise",
            "api",
            "microservice",
            "spring",
        ],
        "portfolio_projects": [
            {
                "title": "Spring Boot REST service",
                "why": (
                    "A Spring Boot service with persistence and tests is "
                    "standard evidence for junior Java roles."
                ),
                "skills": ["java", "spring boot", "rest api", "sql"],
            },
            {
                "title": "Inventory or billing system",
                "why": (
                    "A CRUD domain application shows schema design and "
                    "business-logic thinking."
                ),
                "skills": ["java", "mysql", "git"],
            },
        ],
        "certification_options": [
            "Java programming assessments on CodeAxis",
            "Spring-oriented project track",
        ],
        "program_keywords": ["java", "spring", "backend", "web"],
    },
    "data_analyst": {
        "key": "data_analyst",
        "label": "Data Analyst",
        "required_skills": [
            "sql",
            "excel",
            "data analysis",
        ],
        "preferred_skills": [
            "python",
            "pandas",
            "numpy",
            "matplotlib",
            "power bi",
            "tableau",
            "statistics",
            "machine learning",
            "etl",
            "excel",
            "data analytics",
        ],
        "experience_keywords": [
            "dashboard",
            "report",
            "analysis",
            "dataset",
            "kpi",
            "visualization",
        ],
        "portfolio_projects": [
            {
                "title": "Exploratory data analysis portfolio",
                "why": (
                    "A notebook-driven analysis of a public dataset with "
                    "clear charts is the fastest way to show analyst "
                    "readiness."
                ),
                "skills": ["python", "pandas", "matplotlib", "statistics"],
            },
            {
                "title": "Interactive BI dashboard",
                "why": (
                    "A Power BI or Tableau dashboard with stated KPIs "
                    "demonstrates stakeholder-ready communication."
                ),
                "skills": ["power bi", "sql", "excel"],
            },
        ],
        "certification_options": [
            "Data analytics assessments on CodeAxis",
            "Python for data analysis project track",
        ],
        "program_keywords": ["data", "analyst", "analytics", "python"],
    },
    "cloud_engineer": {
        "key": "cloud_engineer",
        "label": "Cloud Engineer",
        "required_skills": [
            "linux",
            "git",
            "networking",
        ],
        "preferred_skills": [
            "aws",
            "azure",
            "gcp",
            "docker",
            "kubernetes",
            "terraform",
            "python",
            "bash",
            "ci/cd",
            "jenkins",
            "ansible",
            "nginx",
        ],
        "experience_keywords": [
            "cloud",
            "deployment",
            "infrastructure",
            "server",
            "migration",
            "cost",
        ],
        "portfolio_projects": [
            {
                "title": "Static site or API deployed to a cloud provider",
                "why": (
                    "A real deployment with environment variables, TLS and "
                    "DNS proves cloud fundamentals better than theory."
                ),
                "skills": ["aws", "docker", "linux", "ci/cd"],
            },
            {
                "title": "Infrastructure-as-code sandbox",
                "why": (
                    "A Terraform or CloudFormation repository shows "
                    "repeatable infrastructure skills."
                ),
                "skills": ["terraform", "aws", "git"],
            },
        ],
        "certification_options": [
            "Cloud fundamentals assessments on CodeAxis",
            "DevOps-oriented project track",
        ],
        "program_keywords": ["cloud", "aws", "devops", "infrastructure"],
    },
    "devops_engineer": {
        "key": "devops_engineer",
        "label": "DevOps Engineer",
        "required_skills": [
            "git",
            "linux",
            "ci/cd",
        ],
        "preferred_skills": [
            "docker",
            "kubernetes",
            "terraform",
            "ansible",
            "jenkins",
            "python",
            "bash",
            "aws",
            "azure",
            "gcp",
            "nginx",
            "monitoring",
            "security",
        ],
        "experience_keywords": [
            "pipeline",
            "release",
            "deployment",
            "automation",
            "monitoring",
            "incident",
        ],
        "portfolio_projects": [
            {
                "title": "CI/CD pipeline for a sample application",
                "why": (
                    "A working pipeline that builds, tests and deploys on "
                    "every push is the single strongest DevOps portfolio "
                    "signal."
                ),
                "skills": ["ci/cd", "docker", "git", "python"],
            },
            {
                "title": "Containerised multi-service stack",
                "why": (
                    "Composing app, database and reverse proxy with Docker "
                    "Compose shows practical orchestration skill."
                ),
                "skills": ["docker", "linux", "nginx"],
            },
        ],
        "certification_options": [
            "DevOps assessments on CodeAxis",
            "Cloud and CI/CD project track",
        ],
        "program_keywords": ["devops", "cloud", "docker", "ci/cd"],
    },
}

ROLE_CHOICES = [
    (key, profile["label"]) for key, profile in ROLE_PROFILES.items()
]

EXPERIENCE_LEVELS = [
    ("entry", "Entry (0-1 years / student)"),
    ("mid", "Mid (2-4 years)"),
    ("senior", "Senior (5+ years)"),
]


def get_profile(role_key: str) -> dict | None:
    return ROLE_PROFILES.get(role_key)
