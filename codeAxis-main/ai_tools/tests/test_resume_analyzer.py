"""Phase 3 Resume Analyzer tests."""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from ai_tools.services import ai_provider
from ai_tools.services.program_matching import recommend_programs
from ai_tools.services.resume_analysis import (
    analyze_resume_for_role,
    extract_jd_keywords,
)
from ai_tools.services.role_profiles import ROLE_PROFILES, get_profile

from .test_ats_checker import RESUME_TEXT, make_docx, make_pdf, upload

PYTHON_STRONG = RESUME_TEXT

PYTHON_WEAK = """
Alex Student
alex@example.com

Education
B.Tech IT, College of Engineering, 2022-2026

Skills
HTML, CSS, basic JavaScript

Projects
College club website using HTML and CSS
"""


class RoleProfileTests(TestCase):
    def test_five_initial_roles_exist(self):
        self.assertEqual(len(ROLE_PROFILES), 5)
        for key in [
            "python_developer",
            "java_developer",
            "data_analyst",
            "cloud_engineer",
            "devops_engineer",
        ]:
            self.assertIsNotNone(get_profile(key))

    def test_unknown_role_returns_none(self):
        self.assertIsNone(get_profile("astro_naut"))

    def test_profiles_have_required_structure(self):
        for key, profile in ROLE_PROFILES.items():
            with self.subTest(role=key):
                self.assertTrue(profile["required_skills"])
                self.assertTrue(profile["preferred_skills"])
                self.assertTrue(profile["portfolio_projects"])
                self.assertTrue(profile["program_keywords"])


class AnalysisTests(TestCase):
    def test_strong_python_resume_beats_weak_one(self):
        strong = analyze_resume_for_role(PYTHON_STRONG, "python_developer")
        weak = analyze_resume_for_role(PYTHON_WEAK, "python_developer")
        self.assertGreater(strong.role_match_percent, weak.role_match_percent)
        self.assertGreater(strong.overall_resume_score, weak.overall_resume_score)

    def test_missing_skills_reported_as_not_demonstrated(self):
        report = analyze_resume_for_role(PYTHON_WEAK, "python_developer")
        self.assertIn("python", report.missing_required)
        for gap in report.weak_sections:
            self.assertNotIn("lacks", gap.lower())

    def test_role_match_within_bounds_for_every_role(self):
        for role_key in ROLE_PROFILES:
            with self.subTest(role=role_key):
                report = analyze_resume_for_role(PYTHON_STRONG, role_key)
                self.assertGreaterEqual(report.role_match_percent, 0)
                self.assertLessEqual(report.role_match_percent, 100)
                self.assertGreaterEqual(report.overall_resume_score, 0)
                self.assertLessEqual(report.overall_resume_score, 100)

    def test_stable_score_normalisation(self):
        first = analyze_resume_for_role(PYTHON_STRONG, "python_developer")
        second = analyze_resume_for_role(PYTHON_STRONG, "python_developer")
        self.assertEqual(first.role_match_percent, second.role_match_percent)
        self.assertEqual(
            [r.action for r in first.recommendations],
            [r.action for r in second.recommendations],
        )

    def test_star_priorities_within_one_to_five(self):
        report = analyze_resume_for_role(PYTHON_WEAK, "python_developer")
        self.assertTrue(report.recommendations)
        for rec in report.recommendations:
            self.assertGreaterEqual(rec.stars, 1)
            self.assertLessEqual(rec.stars, 5)
            self.assertTrue(rec.explanation)

    def test_missing_required_gets_high_stars(self):
        report = analyze_resume_for_role(PYTHON_WEAK, "python_developer")
        skill_recs = [r for r in report.recommendations if r.category == "skill"]
        self.assertTrue(skill_recs)
        self.assertTrue(any(r.stars >= 4 for r in skill_recs))

    def test_job_description_coverage(self):
        jd = (
            "We need a Python developer with Django, REST API and "
            "PostgreSQL experience. Docker is a plus."
        )
        report = analyze_resume_for_role(
            PYTHON_STRONG, "python_developer", job_description=jd
        )
        self.assertTrue(report.job_description_used)
        self.assertIsNotNone(report.jd_keyword_coverage)
        self.assertGreaterEqual(report.jd_keyword_coverage, 0)
        self.assertLessEqual(report.jd_keyword_coverage, 100)

    def test_no_fabricated_programs_when_none_match(self):
        # Empty program table -> no program recommendations, only free steps.
        report = analyze_resume_for_role(PYTHON_WEAK, "python_developer")
        self.assertEqual(report.program_recommendations, [])

    def test_wording_avoids_claims_of_missing_ability(self):
        report = analyze_resume_for_role(PYTHON_WEAK, "python_developer")
        joined = " ".join(report.weak_sections + [
            r.action for r in report.recommendations
        ]).lower()
        self.assertNotIn("you lack", joined)
        self.assertNotIn("you do not know", joined)
        self.assertIn("not demonstrated", joined)


class JDKeywordTests(TestCase):
    def test_extracts_meaningful_terms(self):
        keywords = extract_jd_keywords(
            "Python Django REST API PostgreSQL Docker developer role"
        )
        self.assertIn("python", keywords)
        self.assertIn("django", keywords)

    def test_empty_jd_returns_empty(self):
        self.assertEqual(extract_jd_keywords(""), [])


class ProgramMatchingTests(TestCase):
    def test_no_programs_returns_empty_list(self):
        results = recommend_programs(get_profile("python_developer"), ["django"])
        self.assertEqual(results, [])

    def test_matches_configured_program_when_present(self):
        from programs.models import Branch, Program

        branch, _ = Branch.objects.get_or_create(
            code="CSE", defaults={"name": "Computer Science"}
        )
        Program.objects.create(
            name="Python Web Development",
            program_code="PYWEB-TEST",
            short_description="Learn Python and Django web development.",
            duration_text="8 weeks",
            duration_weeks=8,
            branch=branch,
            learning_outcomes="Build REST APIs with Django and PostgreSQL.",
            is_active=True,
        )
        results = recommend_programs(
            get_profile("python_developer"), ["django", "postgresql"]
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Python Web Development")
        self.assertIn("django", results[0]["reason"].lower())
        self.assertTrue(results[0]["url"].startswith("/programs/"))


class AIProviderTests(TestCase):
    def test_provider_disabled_by_default(self):
        self.assertFalse(ai_provider.provider_enabled())
        self.assertEqual(ai_provider.current_provider_name(), "none")

    def test_enhance_returns_none_when_disabled(self):
        self.assertIsNone(ai_provider.enhance_analysis("some resume text"))


class AnalyzerViewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.url = reverse("ai_tools:resume_analyzer")

    def tearDown(self):
        cache.clear()

    def test_get_shows_form_with_all_roles(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        for _, label in [
            (k, p["label"]) for k, p in ROLE_PROFILES.items()
        ]:
            self.assertContains(response, label)

    def test_post_requires_target_role(self):
        data = make_pdf(PYTHON_STRONG)
        response = self.client.post(
            self.url, {"resume": upload("resume.pdf", data, "application/pdf")}
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors.get("target_role"))

    def test_post_python_developer_returns_report(self):
        data = make_pdf(PYTHON_STRONG)
        response = self.client.post(
            self.url,
            {
                "resume": upload("resume.pdf", data, "application/pdf"),
                "target_role": "python_developer",
                "experience_level": "entry",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Python Developer")
        self.assertContains(response, "Role match")
        self.assertContains(response, "Prioritised next steps")

    def test_post_every_supported_role(self):
        data = make_docx(PYTHON_STRONG)
        for role_key in ROLE_PROFILES:
            with self.subTest(role=role_key):
                response = self.client.post(
                    self.url,
                    {
                        "resume": upload(
                            "resume.docx",
                            data,
                            "application/vnd.openxmlformats-officedocument"
                            ".wordprocessingml.document",
                        ),
                        "target_role": role_key,
                    },
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Role match")

    def test_guest_analysis_persists_nothing(self):
        from django.conf import settings
        from pathlib import Path

        media_root = Path(settings.MEDIA_ROOT)
        before = (
            sorted(p.relative_to(media_root) for p in media_root.rglob("*"))
            if media_root.exists()
            else []
        )
        data = make_pdf(PYTHON_STRONG)
        response = self.client.post(
            self.url,
            {
                "resume": upload("resume.pdf", data, "application/pdf"),
                "target_role": "python_developer",
            },
        )
        self.assertEqual(response.status_code, 200)
        after = (
            sorted(p.relative_to(media_root) for p in media_root.rglob("*"))
            if media_root.exists()
            else []
        )
        self.assertEqual(before, after)
        self.assertNotContains(response, "resume.pdf")

    def test_job_description_matching_in_view(self):
        data = make_pdf(PYTHON_STRONG)
        response = self.client.post(
            self.url,
            {
                "resume": upload("resume.pdf", data, "application/pdf"),
                "target_role": "python_developer",
                "job_description": (
                    "Python Django REST API PostgreSQL Docker required"
                ),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "keyword coverage")
