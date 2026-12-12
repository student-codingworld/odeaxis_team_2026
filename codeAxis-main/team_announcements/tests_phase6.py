"""Lifecycle tests: DRAFT → SCHEDULED → ACTIVE → EXPIRED (Feature Phase 6).

All transitions are timezone-aware and driven by server-side on-read
refresh (no browser timers, no background cron required).
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from team_announcements.models import TeamAnnouncement
from team_announcements.services import (
    calculate_announcement_status,
    is_active_at,
    refresh_all_announcement_statuses,
    refresh_announcement_status,
    visible_announcements_for,
)

User = get_user_model()
PASSWORD = "S3cure!TestPassw0rd"


def make_user(username: str, role: str) -> User:
    return User.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=PASSWORD,
        role=role,
    )


def make_announcement(**overrides) -> TeamAnnouncement:
    now = timezone.now()
    defaults = {
        "title": "Lifecycle item",
        "message": "Body",
        "occasion": "Organizational Announcement",
        "start_at": now - timedelta(hours=1),
        "expires_at": now + timedelta(days=1),
        "status": TeamAnnouncement.Status.ACTIVE,
        "targeting_mode": TeamAnnouncement.TargetingMode.ALL,
    }
    defaults.update(overrides)
    return TeamAnnouncement.objects.create(**defaults)


class CalculateStatusTests(TestCase):
    def test_draft_is_sticky_even_inside_window(self):
        now = timezone.now()
        announcement = make_announcement(
            status=TeamAnnouncement.Status.DRAFT,
            start_at=now - timedelta(hours=1),
            expires_at=now + timedelta(days=1),
        )
        self.assertEqual(
            calculate_announcement_status(announcement, at=now),
            TeamAnnouncement.Status.DRAFT,
        )

    def test_scheduled_before_start(self):
        now = timezone.now()
        announcement = make_announcement(
            status=TeamAnnouncement.Status.SCHEDULED,
            start_at=now + timedelta(hours=2),
            expires_at=now + timedelta(days=1),
        )
        self.assertEqual(
            calculate_announcement_status(announcement, at=now),
            TeamAnnouncement.Status.SCHEDULED,
        )

    def test_active_inside_window(self):
        now = timezone.now()
        announcement = make_announcement(
            status=TeamAnnouncement.Status.ACTIVE,
            start_at=now - timedelta(hours=1),
            expires_at=now + timedelta(days=1),
        )
        self.assertEqual(
            calculate_announcement_status(announcement, at=now),
            TeamAnnouncement.Status.ACTIVE,
        )

    def test_expired_at_or_after_expiry(self):
        now = timezone.now()
        announcement = make_announcement(
            status=TeamAnnouncement.Status.ACTIVE,
            start_at=now - timedelta(days=2),
            expires_at=now - timedelta(minutes=1),
        )
        self.assertEqual(
            calculate_announcement_status(announcement, at=now),
            TeamAnnouncement.Status.EXPIRED,
        )
        # Exactly at expiry counts as expired (window is start <= t < expiry).
        announcement.expires_at = now
        self.assertEqual(
            calculate_announcement_status(announcement, at=now),
            TeamAnnouncement.Status.EXPIRED,
        )

    def test_boundaries(self):
        now = timezone.now()
        announcement = make_announcement(
            status=TeamAnnouncement.Status.SCHEDULED,
            start_at=now,
            expires_at=now + timedelta(hours=1),
        )
        # At start → active (start <= t).
        self.assertEqual(
            calculate_announcement_status(announcement, at=now),
            TeamAnnouncement.Status.ACTIVE,
        )
        # One microsecond before start → scheduled.
        self.assertEqual(
            calculate_announcement_status(
                announcement, at=now - timedelta(microseconds=1)
            ),
            TeamAnnouncement.Status.SCHEDULED,
        )

    def test_is_active_at_helper(self):
        now = timezone.now()
        announcement = make_announcement(
            start_at=now - timedelta(minutes=5),
            expires_at=now + timedelta(minutes=5),
        )
        self.assertTrue(is_active_at(announcement, at=now))
        self.assertFalse(
            is_active_at(announcement, at=now + timedelta(minutes=10))
        )


class RefreshStatusTests(TestCase):
    def test_refresh_persists_transition(self):
        now = timezone.now()
        announcement = make_announcement(
            status=TeamAnnouncement.Status.SCHEDULED,
            start_at=now - timedelta(minutes=1),
            expires_at=now + timedelta(days=1),
        )
        status = refresh_announcement_status(announcement, at=now)
        self.assertEqual(status, TeamAnnouncement.Status.ACTIVE)
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, TeamAnnouncement.Status.ACTIVE)

    def test_refresh_leaves_draft_untouched(self):
        now = timezone.now()
        announcement = make_announcement(
            status=TeamAnnouncement.Status.DRAFT,
            start_at=now - timedelta(hours=1),
            expires_at=now + timedelta(days=1),
        )
        refresh_announcement_status(announcement, at=now)
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, TeamAnnouncement.Status.DRAFT)

    def test_refresh_all_skips_drafts_and_updates_published(self):
        now = timezone.now()
        draft = make_announcement(
            title="Stay draft",
            status=TeamAnnouncement.Status.DRAFT,
            start_at=now - timedelta(hours=1),
            expires_at=now + timedelta(days=1),
        )
        scheduled_now_active = make_announcement(
            title="Was scheduled",
            status=TeamAnnouncement.Status.SCHEDULED,
            start_at=now - timedelta(minutes=1),
            expires_at=now + timedelta(days=1),
        )
        active_now_expired = make_announcement(
            title="Was active",
            status=TeamAnnouncement.Status.ACTIVE,
            start_at=now - timedelta(days=2),
            expires_at=now - timedelta(minutes=1),
        )
        refresh_all_announcement_statuses(at=now)
        draft.refresh_from_db()
        scheduled_now_active.refresh_from_db()
        active_now_expired.refresh_from_db()
        self.assertEqual(draft.status, TeamAnnouncement.Status.DRAFT)
        self.assertEqual(
            scheduled_now_active.status, TeamAnnouncement.Status.ACTIVE
        )
        self.assertEqual(active_now_expired.status, TeamAnnouncement.Status.EXPIRED)

    def test_scheduled_auto_activates_on_read_without_cron(self):
        """Simulates time passing: on-read refresh flips SCHEDULED → ACTIVE."""
        now = timezone.now()
        announcement = make_announcement(
            status=TeamAnnouncement.Status.SCHEDULED,
            start_at=now + timedelta(hours=1),
            expires_at=now + timedelta(days=1),
        )
        # Before start: still scheduled after refresh at 'now'.
        refresh_all_announcement_statuses(at=now)
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, TeamAnnouncement.Status.SCHEDULED)

        # After start time: refresh at a later instant activates it.
        later = now + timedelta(hours=1, minutes=1)
        refresh_all_announcement_statuses(at=later)
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, TeamAnnouncement.Status.ACTIVE)

    def test_active_auto_expires_on_read(self):
        now = timezone.now()
        announcement = make_announcement(
            status=TeamAnnouncement.Status.ACTIVE,
            start_at=now - timedelta(days=3),
            expires_at=now + timedelta(minutes=30),
        )
        refresh_all_announcement_statuses(at=now)
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, TeamAnnouncement.Status.ACTIVE)

        after_expiry = now + timedelta(hours=1)
        refresh_all_announcement_statuses(at=after_expiry)
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, TeamAnnouncement.Status.EXPIRED)


class VisibilityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = make_user("vis_admin", User.Role.ADMINISTRATOR)
        cls.reports = make_user("vis_reports", User.Role.REPORTING_AUDIT_VIEWER)
        cls.student = make_user("vis_stud", User.Role.STUDENT)
        cls.now = timezone.now()

    def test_only_active_targeted_visible(self):
        active = make_announcement(
            title="Visible one",
            status=TeamAnnouncement.Status.ACTIVE,
            start_at=self.now - timedelta(hours=1),
            expires_at=self.now + timedelta(days=1),
        )
        make_announcement(
            title="Draft one",
            status=TeamAnnouncement.Status.DRAFT,
            start_at=self.now - timedelta(hours=1),
            expires_at=self.now + timedelta(days=1),
        )
        make_announcement(
            title="Scheduled one",
            status=TeamAnnouncement.Status.SCHEDULED,
            start_at=self.now + timedelta(days=1),
            expires_at=self.now + timedelta(days=2),
        )
        expired = make_announcement(
            title="Expired one",
            status=TeamAnnouncement.Status.ACTIVE,
            start_at=self.now - timedelta(days=5),
            expires_at=self.now - timedelta(days=1),
        )
        refresh_all_announcement_statuses(at=self.now)

        titles = set(
            visible_announcements_for(self.admin_user, at=self.now).values_list(
                "title", flat=True
            )
        )
        self.assertEqual(titles, {"Visible one"})
        self.assertNotIn("Draft one", titles)
        self.assertNotIn("Scheduled one", titles)
        # Expired status refreshed out of the active window.
        expired.refresh_from_db()
        self.assertEqual(expired.status, TeamAnnouncement.Status.EXPIRED)
        self.assertTrue(visible_announcements_for(self.admin_user).filter(pk=active.pk).exists())

    def test_targeting_applies_to_visibility(self):
        make_announcement(
            title="Admins only",
            status=TeamAnnouncement.Status.ACTIVE,
            start_at=self.now - timedelta(hours=1),
            expires_at=self.now + timedelta(days=1),
            targeting_mode=TeamAnnouncement.TargetingMode.ROLES,
            target_roles=[User.Role.ADMINISTRATOR],
        )
        self.assertTrue(
            visible_announcements_for(self.admin_user, at=self.now).exists()
        )
        self.assertFalse(
            visible_announcements_for(self.reports, at=self.now).exists()
        )
        self.assertFalse(
            visible_announcements_for(self.student, at=self.now).exists()
        )

    def test_anonymous_sees_nothing(self):
        make_announcement(
            status=TeamAnnouncement.Status.ACTIVE,
            start_at=self.now - timedelta(hours=1),
            expires_at=self.now + timedelta(days=1),
        )
        from django.contrib.auth.models import AnonymousUser

        self.assertFalse(
            visible_announcements_for(AnonymousUser(), at=self.now).exists()
        )

    def test_display_style_filter(self):
        make_announcement(
            title="Popup one",
            display_style=TeamAnnouncement.DisplayStyle.POPUP,
            status=TeamAnnouncement.Status.ACTIVE,
            start_at=self.now - timedelta(hours=1),
            expires_at=self.now + timedelta(days=1),
        )
        make_announcement(
            title="Banner one",
            display_style=TeamAnnouncement.DisplayStyle.BANNER,
            status=TeamAnnouncement.Status.ACTIVE,
            start_at=self.now - timedelta(hours=1),
            expires_at=self.now + timedelta(days=1),
        )
        popups = visible_announcements_for(
            self.admin_user,
            at=self.now,
            display_style=TeamAnnouncement.DisplayStyle.POPUP,
        )
        self.assertEqual(
            list(popups.values_list("title", flat=True)), ["Popup one"]
        )


class ListViewRefreshTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superadmin = make_user("lc_super", User.Role.SUPER_ADMINISTRATOR)

    def test_list_view_refreshes_stale_status(self):
        now = timezone.now()
        announcement = make_announcement(
            title="Stale scheduled",
            status=TeamAnnouncement.Status.SCHEDULED,
            start_at=now - timedelta(minutes=5),
            expires_at=now + timedelta(days=1),
        )
        self.client.force_login(self.superadmin)
        response = self.client.get(reverse("team_announcements:list"))
        self.assertEqual(response.status_code, 200)
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, TeamAnnouncement.Status.ACTIVE)
        self.assertEqual(response.context["stats"]["active"], 1)
        self.assertEqual(response.context["stats"]["scheduled"], 0)

    def test_invalid_date_range_rejected_on_create(self):
        self.client.force_login(self.superadmin)
        now = timezone.now()
        response = self.client.post(
            reverse("team_announcements:create"),
            {
                "title": "Bad window",
                "message": "x",
                "occasion": "Custom",
                "display_style": "CARD",
                "targeting_mode": "ALL",
                "start_at": (now + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M"),
                "expires_at": now.strftime("%Y-%m-%dT%H:%M"),
                "priority": "0",
                "is_dismissible": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Expiry must not be before")
        self.assertFalse(
            TeamAnnouncement.objects.filter(title="Bad window").exists()
        )
