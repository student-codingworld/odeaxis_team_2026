"""Phase 4 Career Roadmap Generator tests."""
import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from ai_tools.models import SavedRoadmap
from ai_tools.services.roadmap_generator import generate_roadmap, roadmap_to_dict
from ai_tools.services.roadmap_templates import ROADMAP_TEMPLATES

UserModel = get_user_model()
PASSWORD = "S3cure!TestPassw0rd"


def make_user(username="roadmap_user"):
    return UserModel.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=PASSWORD,
    )


class TemplateTests(TestCase):
    def test_five_role_templates(self):
        self.assertEqual(len(ROADMAP_TEMPLATES), 5)

    def test_devops_stage_count_and_titles(self):
        stages = ROADMAP_TEMPLATES["devops_engineer"]["stages"]
        self.assertEqual(len(stages), 12)
        titles = [s["title"].lower() for s in stages]
        self.assertTrue(any("linux" in t for t in titles))
        self.assertTrue(any("kubernetes" in t for t in titles))
        self.assertTrue(any("ci/cd" in t or "cicd" in t for t in titles))
        self.assertTrue(any("interview" in t for t in titles))

    def test_every_stage_has_required_fields(self):
        for role, template in ROADMAP_TEMPLATES.items():
            for stage in template["stages"]:
                with self.subTest(role=role, stage=stage["title"]):
                    for key in ("title", "weight", "learn", "why", "practice", "project", "criteria"):
                        self.assertIn(key, stage)
                    self.assertGreater(stage["weight"], 0)


class GeneratorTests(TestCase):
    def test_unknown_role_raises(self):
        with self.assertRaises(ValueError):
            generate_roadmap("astro_naut")

    def test_unknown_level_raises(self):
        with self.assertRaises(ValueError):
            generate_roadmap("python_developer", level="wizard")

    def test_minutes_clamped_to_valid_range(self):
        low = generate_roadmap("python_developer", minutes_per_day=1)
        high = generate_roadmap("python_developer", minutes_per_day=99999)
        self.assertEqual(low.minutes_per_day, 15)
        self.assertEqual(high.minutes_per_day, 600)

    def test_more_daily_time_shorter_plan(self):
        one_hour = generate_roadmap("python_developer", minutes_per_day=60)
        four_hours = generate_roadmap("python_developer", minutes_per_day=240)
        self.assertLess(four_hours.total_weeks, one_hour.total_weeks)

    def test_advanced_skips_foundation_stages(self):
        beginner = generate_roadmap("devops_engineer", level="beginner")
        advanced = generate_roadmap("devops_engineer", level="advanced")
        self.assertGreater(len(beginner.stages), len(advanced.stages))
        self.assertTrue(advanced.skipped_foundations)
        self.assertEqual(advanced.stages[0].title, "Networking fundamentals")

    def test_intermediate_skips_first_stage_only(self):
        beginner = generate_roadmap("python_developer", level="beginner")
        intermediate = generate_roadmap("python_developer", level="intermediate")
        self.assertEqual(
            len(intermediate.stages), len(beginner.stages) - 1
        )
        self.assertEqual(len(intermediate.skipped_foundations), 1)

    def test_target_completion_overrun_noted(self):
        roadmap = generate_roadmap(
            "python_developer",
            minutes_per_day=30,
            target_completion_weeks=2,
        )
        self.assertIn("longer than your 2-week target", roadmap.pace_note)

    def test_target_completion_fit_noted(self):
        roadmap = generate_roadmap(
            "python_developer",
            minutes_per_day=300,
            target_completion_weeks=52,
        )
        self.assertIn("fits within your 52-week target", roadmap.pace_note)

    def test_current_skills_recorded(self):
        roadmap = generate_roadmap(
            "python_developer",
            current_skills=["Python", " Git "],
        )
        self.assertEqual(roadmap.current_skills, ["python", "git"])

    def test_stages_have_positive_time_estimates(self):
        roadmap = generate_roadmap("data_analyst", minutes_per_day=90)
        for stage in roadmap.stages:
            self.assertGreater(stage.estimated_weeks, 0)
            self.assertGreater(stage.estimated_hours, 0)

    def test_total_weeks_within_global_bounds(self):
        tiny = generate_roadmap("java_developer", minutes_per_day=600)
        huge = generate_roadmap("java_developer", minutes_per_day=15)
        self.assertGreaterEqual(tiny.total_weeks, 1)
        self.assertLessEqual(huge.total_weeks, 104)

    def test_roadmap_to_dict_is_json_serialisable(self):
        roadmap = generate_roadmap("cloud_engineer")
        payload = roadmap_to_dict(roadmap)
        json.dumps(payload)
        self.assertEqual(len(payload["stages"]), len(roadmap.stages))


class GuestViewTests(TestCase):
    def setUp(self):
        self.url = reverse("ai_tools:career_roadmap")

    def test_get_shows_form(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Generate your roadmap")

    def test_guest_can_preview_roadmap(self):
        response = self.client.post(
            self.url,
            {
                "target_role": "devops_engineer",
                "level": "beginner",
                "minutes_per_day": 60,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "DevOps Engineer roadmap")
        self.assertContains(response, "Linux fundamentals")

    def test_invalid_minutes_rejected(self):
        response = self.client.post(
            self.url,
            {
                "target_role": "python_developer",
                "level": "beginner",
                "minutes_per_day": 5,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors.get("minutes_per_day"))

    def test_guest_preview_creates_no_saved_roadmap(self):
        before = SavedRoadmap.objects.count()
        response = self.client.post(
            self.url,
            {
                "target_role": "python_developer",
                "level": "beginner",
                "minutes_per_day": 60,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(SavedRoadmap.objects.count(), before)

    def test_save_requires_login(self):
        response = self.client.post(
            reverse("ai_tools:save_roadmap"),
            {"target_role": "python_developer"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)


class SavedRoadmapTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.other = make_user("other_user")
        self.client.force_login(self.user)

    def _generate_payload(self, role="python_developer"):
        response = self.client.post(
            reverse("ai_tools:career_roadmap"),
            {
                "target_role": role,
                "level": "beginner",
                "minutes_per_day": 60,
            },
        )
        return response

    def test_authenticated_user_can_save(self):
        self._generate_payload()
        payload = {
            "target_role": "python_developer",
            "level": "beginner",
            "minutes_per_day": 60,
            "roadmap_payload": json.dumps({"stages": []}),
        }
        response = self.client.post(reverse("ai_tools:save_roadmap"), payload)
        self.assertEqual(SavedRoadmap.objects.filter(user=self.user).count(), 1)
        saved = SavedRoadmap.objects.get(user=self.user)
        self.assertRedirects(
            response, reverse("ai_tools:roadmap_detail", args=[saved.pk])
        )

    def test_roadmap_detail_owner_only(self):
        saved = SavedRoadmap.objects.create(
            user=self.user,
            role_key="python_developer",
            role_label="Python Developer",
            level="beginner",
            minutes_per_day=60,
            total_weeks=12,
            total_hours=60,
            payload={"stages": [], "pace_note": "", "total_weeks": 12},
        )
        # Owner can view.
        response = self.client.get(
            reverse("ai_tools:roadmap_detail", args=[saved.pk])
        )
        self.assertEqual(response.status_code, 200)

        # Other user gets 404 (ownership enforced; no existence leak).
        self.client.force_login(self.other)
        response = self.client.get(
            reverse("ai_tools:roadmap_detail", args=[saved.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_roadmap_list_shows_only_own(self):
        SavedRoadmap.objects.create(
            user=self.user,
            role_key="python_developer",
            role_label="Python Developer",
            level="beginner",
            minutes_per_day=60,
            total_weeks=12,
            total_hours=60,
            payload={},
        )
        SavedRoadmap.objects.create(
            user=self.other,
            role_key="java_developer",
            role_label="Java Developer",
            level="beginner",
            minutes_per_day=60,
            total_weeks=12,
            total_hours=60,
            payload={},
        )
        response = self.client.get(reverse("ai_tools:roadmap_list"))
        self.assertContains(response, "Python Developer")
        self.assertNotContains(response, "Java Developer")

    def test_delete_owner_only(self):
        mine = SavedRoadmap.objects.create(
            user=self.user,
            role_key="python_developer",
            role_label="Python Developer",
            level="beginner",
            minutes_per_day=60,
            total_weeks=12,
            total_hours=60,
            payload={},
        )
        theirs = SavedRoadmap.objects.create(
            user=self.other,
            role_key="java_developer",
            role_label="Java Developer",
            level="beginner",
            minutes_per_day=60,
            total_weeks=12,
            total_hours=60,
            payload={},
        )
        # Other user cannot delete mine.
        self.client.force_login(self.other)
        response = self.client.post(
            reverse("ai_tools:roadmap_delete", args=[mine.pk])
        )
        self.assertEqual(response.status_code, 404)
        self.assertTrue(SavedRoadmap.objects.filter(pk=mine.pk).exists())

        # Owner can delete.
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("ai_tools:roadmap_delete", args=[mine.pk])
        )
        self.assertRedirects(response, reverse("ai_tools:roadmap_list"))
        self.assertFalse(SavedRoadmap.objects.filter(pk=mine.pk).exists())

    def test_toggle_stage_progress(self):
        saved = SavedRoadmap.objects.create(
            user=self.user,
            role_key="python_developer",
            role_label="Python Developer",
            level="beginner",
            minutes_per_day=60,
            total_weeks=12,
            total_hours=60,
            payload={
                "stages": [
                    {"index": 0, "title": "A"},
                    {"index": 1, "title": "B"},
                ],
                "pace_note": "",
                "total_weeks": 12,
            },
        )
        response = self.client.post(
            reverse("ai_tools:roadmap_toggle_stage", args=[saved.pk]),
            {"stage_index": 0},
        )
        self.assertRedirects(
            response, reverse("ai_tools:roadmap_detail", args=[saved.pk])
        )
        saved.refresh_from_db()
        self.assertEqual(saved.completed_stage_indexes, [0])
        self.assertEqual(saved.progress_percent, 50.0)

        # Toggle off.
        self.client.post(
            reverse("ai_tools:roadmap_toggle_stage", args=[saved.pk]),
            {"stage_index": 0},
        )
        saved.refresh_from_db()
        self.assertEqual(saved.completed_stage_indexes, [])

    def test_toggle_invalid_stage_rejected(self):
        saved = SavedRoadmap.objects.create(
            user=self.user,
            role_key="python_developer",
            role_label="Python Developer",
            level="beginner",
            minutes_per_day=60,
            total_weeks=12,
            total_hours=60,
            payload={"stages": [{"index": 0, "title": "A"}]},
        )
        response = self.client.post(
            reverse("ai_tools:roadmap_toggle_stage", args=[saved.pk]),
            {"stage_index": 99},
        )
        self.assertEqual(response.status_code, 404)
