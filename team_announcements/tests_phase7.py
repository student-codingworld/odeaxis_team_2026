"""Recipient dashboard display tests (Feature Phase 7).

Covers the async feed endpoint, popup/card/banner fragments, dashboard
slot injection, progressive shell (no announcements in initial HTML) and
recipient/visibility rules.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from team_announcements.models import TeamAnnouncement
from team_announcements.services import (
    DASHBOARD_FEED_LIMITS,
    dashboard_feed_payload,
)

User = get_user_model()
PASSWORD = "S3cure!TestPassw0rd"


def make_user(username: str, role: str, **overrides) -> User:
    defaults = {
        "email": f"{username}@example.com",
        "password": PASSWORD,
        "role": role,
    }
    defaults.update(overrides)
    return User.objects.create_user(username=username, **defaults)


def make_announcement(**overrides) -> TeamAnnouncement:
    now = timezone.now()
    defaults = {
        "title": "Dashboard feed item",
        "message": "Celebrate with the team.",
        "occasion": "Festival Greeting",
        "start_at": now - timedelta(hours=1),
        "expires_at": now + timedelta(days=1),
        "status": TeamAnnouncement.Status.ACTIVE,
        "targeting_mode": TeamAnnouncement.TargetingMode.ALL,
        "display_style": TeamAnnouncement.DisplayStyle.CARD,
    }
    defaults.update(overrides)
    return TeamAnnouncement.objects.create(**defaults)


class DashboardFeedPayloadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("feed_admin", User.Role.ADMINISTRATOR)
        cls.student = make_user("feed_stud", User.Role.STUDENT)
        cls.manager = make_user("feed_mgr", User.Role.INTERNSHIP_OFFER_MANAGER)

    def test_anonymous_gets_empty_styles(self):
        payload = dashboard_feed_payload(None)
        self.assertEqual(set(payload), {"POPUP", "CARD", "BANNER"})
        self.assertEqual(payload["POPUP"], [])
        self.assertEqual(payload["CARD"], [])
        self.assertEqual(payload["BANNER"], [])

    def test_groups_by_display_style(self):
        make_announcement(
            title="P1", display_style=TeamAnnouncement.DisplayStyle.POPUP
        )
        make_announcement(
            title="C1", display_style=TeamAnnouncement.DisplayStyle.CARD
        )
        make_announcement(
            title="B1", display_style=TeamAnnouncement.DisplayStyle.BANNER
        )
        payload = dashboard_feed_payload(self.admin)
        self.assertEqual([a.title for a in payload["POPUP"]], ["P1"])
        self.assertEqual([a.title for a in payload["CARD"]], ["C1"])
        self.assertEqual([a.title for a in payload["BANNER"]], ["B1"])

    def test_student_never_receives_feed(self):
        make_announcement(targeting_mode=TeamAnnouncement.TargetingMode.ALL)
        payload = dashboard_feed_payload(self.student)
        self.assertEqual(payload["POPUP"], [])
        self.assertEqual(payload["CARD"], [])
        self.assertEqual(payload["BANNER"], [])

    def test_role_targeting_applies_in_feed(self):
        make_announcement(
            title="For managers only",
            targeting_mode=TeamAnnouncement.TargetingMode.ROLES,
            target_roles=[User.Role.INTERNSHIP_OFFER_MANAGER],
        )
        manager_payload = dashboard_feed_payload(self.manager)
        admin_payload = dashboard_feed_payload(self.admin)
        self.assertEqual(len(manager_payload["CARD"]), 1)
        self.assertEqual(admin_payload["CARD"], [])

    def test_limits_per_style(self):
        limit = DASHBOARD_FEED_LIMITS["CARD"]
        now = timezone.now()
        for index in range(limit + 3):
            make_announcement(
                title=f"Card {index}",
                display_style=TeamAnnouncement.DisplayStyle.CARD,
                priority=index,
                start_at=now - timedelta(minutes=limit + 3 - index),
            )
        payload = dashboard_feed_payload(self.admin)
        self.assertEqual(len(payload["CARD"]), limit)

    def test_draft_scheduled_expired_excluded(self):
        now = timezone.now()
        make_announcement(
            title="Draft item", status=TeamAnnouncement.Status.DRAFT
        )
        make_announcement(
            title="Scheduled item",
            status=TeamAnnouncement.Status.SCHEDULED,
            start_at=now + timedelta(hours=2),
            expires_at=now + timedelta(days=2),
        )
        make_announcement(
            title="Expired item",
            status=TeamAnnouncement.Status.ACTIVE,
            start_at=now - timedelta(days=3),
            expires_at=now - timedelta(days=1),
        )
        payload = dashboard_feed_payload(self.admin)
        titles = [a.title for style in payload for a in payload[style]]
        self.assertEqual(titles, [])


class DashboardFeedEndpointTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("feedep_admin", User.Role.ADMINISTRATOR)
        cls.student = make_user("feedep_stud", User.Role.STUDENT)
        cls.superadmin = make_user("feedep_super", User.Role.SUPER_ADMINISTRATOR)

    def setUp(self):
        self.url = reverse("team_announcements:dashboard_feed")

    def test_feed_requires_login_but_returns_empty_for_anonymous(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["popups"], [])
        self.assertEqual(data["cards"], [])
        self.assertEqual(data["banners"], [])

    def test_feed_returns_html_fragments_for_recipient(self):
        make_announcement(
            title="Happy Diwali",
            message="Wishing you light and joy.",
            display_style=TeamAnnouncement.DisplayStyle.POPUP,
        )
        make_announcement(
            title="Sprint kickoff",
            display_style=TeamAnnouncement.DisplayStyle.CARD,
        )
        make_announcement(
            title="Office closed",
            display_style=TeamAnnouncement.DisplayStyle.BANNER,
        )
        self.client.force_login(self.admin)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data["popups"]), 1)
        self.assertEqual(len(data["cards"]), 1)
        self.assertEqual(len(data["banners"]), 1)
        self.assertIn("Happy Diwali", data["popups"][0])
        self.assertIn("Sprint kickoff", data["cards"][0])
        self.assertIn("Office closed", data["banners"][0])
        self.assertIn("announcement-popup", data["popups"][0])
        self.assertIn("announcement-card", data["cards"][0])
        self.assertIn("announcement-banner", data["banners"][0])

    def test_feed_excludes_non_recipients(self):
        make_announcement(
            title="Managers only",
            targeting_mode=TeamAnnouncement.TargetingMode.ROLES,
            target_roles=[User.Role.INTERNSHIP_OFFER_MANAGER],
        )
        self.client.force_login(self.admin)
        data = self.client.get(self.url).json()
        self.assertEqual(data["cards"], [])
        self.assertEqual(data["popups"], [])
        self.assertEqual(data["banners"], [])

    def test_feed_includes_super_admin_when_targeted(self):
        make_announcement(title="All hands", display_style=TeamAnnouncement.DisplayStyle.BANNER)
        self.client.force_login(self.superadmin)
        data = self.client.get(self.url).json()
        self.assertEqual(len(data["banners"]), 1)

    def test_student_feed_is_empty(self):
        make_announcement()
        self.client.force_login(self.student)
        data = self.client.get(self.url).json()
        self.assertEqual(data["popups"], [])
        self.assertEqual(data["cards"], [])
        self.assertEqual(data["banners"], [])

    def test_cta_and_image_rendered_when_present(self):
        announcement = make_announcement(
            title="With CTA",
            cta_text="View details",
            cta_url="https://example.com/details",
            display_style=TeamAnnouncement.DisplayStyle.CARD,
        )
        # Attach a tiny valid image via the model field path override is
        # heavy; CTA alone proves optional fields render. Image URL is
        # asserted when image field is set using a fake name.
        announcement.image.name = "team_announcements/test.png"
        announcement.save(update_fields=["image"])
        self.client.force_login(self.admin)
        data = self.client.get(self.url).json()
        self.assertIn("View details", data["cards"][0])
        self.assertIn("https://example.com/details", data["cards"][0])
        self.assertIn(
            reverse("team_announcements:image", kwargs={"pk": announcement.pk}),
            data["cards"][0],
        )


class DashboardTemplateInjectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("dash_admin", User.Role.ADMINISTRATOR)

    def test_dashboard_contains_async_slots_and_script(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("accounts:admin_dashboard"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('id="announcementBanners"', content)
        self.assertIn('id="announcementCards"', content)
        self.assertIn('id="announcementPopups"', content)
        self.assertIn("announcements.js", content)
        self.assertIn('data-announcement-slot="POPUP"', content)

    def test_dashboard_shell_does_not_embed_announcement_content(self):
        make_announcement(
            title="SECRET_FEED_TITLE_XYZ",
            display_style=TeamAnnouncement.DisplayStyle.CARD,
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse("accounts:admin_dashboard"))
        # Progressive load: shell HTML must not block on announcement data.
        self.assertNotContains(response, "SECRET_FEED_TITLE_XYZ")

    def test_dashboard_slots_start_hidden(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("accounts:admin_dashboard"))
        content = response.content.decode()
        self.assertIn(
            'id="announcementBanners" class="announcement-slot mb-3" '
            'data-announcement-slot="BANNER" hidden',
            content,
        )
        self.assertIn(
            'id="announcementCards" class="announcement-slot row g-3 mb-3" '
            'data-announcement-slot="CARD" hidden',
            content,
        )
