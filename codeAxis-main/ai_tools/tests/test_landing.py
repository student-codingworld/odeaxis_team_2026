"""Phase 1 AI Tools landing page, navbar and tool URL tests."""
from django.test import TestCase
from django.urls import reverse

from ai_tools.tools import get_tools

TOOL_URL_NAMES = [
    "ai_tools:ats_resume_checker",
    "ai_tools:resume_analyzer",
    "ai_tools:career_roadmap",
    "ai_tools:internship_readiness",
    "ai_tools:cgpa_calculator",
]


class LandingPageTests(TestCase):
    def setUp(self):
        self.url = reverse("ai_tools:landing")

    def test_landing_is_public(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_landing_shows_heading_and_description(self):
        response = self.client.get(self.url)
        self.assertContains(response, "AI Tools for Students")
        self.assertContains(response, "Explore free tools")

    def test_landing_lists_all_five_tools(self):
        response = self.client.get(self.url)
        self.assertEqual(len(get_tools()), 5)
        for tool in get_tools():
            with self.subTest(tool=tool["key"]):
                self.assertContains(response, tool["name"])
                self.assertContains(response, tool["url"])

    def test_landing_has_no_dead_tool_links(self):
        # internship_readiness requires a student login (302 to login).
        response = self.client.get(self.url)
        for tool in get_tools():
            with self.subTest(tool=tool["key"]):
                tool_response = self.client.get(tool["url"])
                if tool["key"] == "internship_readiness":
                    self.assertEqual(tool_response.status_code, 302)
                else:
                    self.assertEqual(tool_response.status_code, 200)


class ToolPageTests(TestCase):
    def test_every_public_tool_page_renders(self):
        for url_name in [
            "ai_tools:ats_resume_checker",
            "ai_tools:resume_analyzer",
            "ai_tools:career_roadmap",
            "ai_tools:cgpa_calculator",
        ]:
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)

    def test_public_tool_pages_have_meta_description(self):
        for url_name in [
            "ai_tools:ats_resume_checker",
            "ai_tools:resume_analyzer",
            "ai_tools:career_roadmap",
            "ai_tools:cgpa_calculator",
        ]:
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertContains(response, 'name="description"')

    def test_internship_readiness_requires_student_login(self):
        response = self.client.get(reverse("ai_tools:internship_readiness"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)


class NavbarTests(TestCase):
    def test_home_page_contains_ai_tools_link(self):
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("ai_tools:landing"))
        self.assertContains(response, ">AI Tools</a>")

    def test_existing_navbar_links_still_present(self):
        response = self.client.get(reverse("core:home"))
        for url_name in [
            "core:home",
            "core:programs",
            "campaigns:public_list",
            "core:how_it_works",
            "core:about",
            "core:contact",
            "certificates:verify",
            "accounts:login",
            "students:register",
        ]:
            with self.subTest(url_name=url_name):
                self.assertContains(response, reverse(url_name))
