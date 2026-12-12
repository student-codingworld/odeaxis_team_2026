"""Dismissal tracking + audit logging tests (Feature Phase 8).

Covers per-user independent dismissal, feed exclusion after dismiss,
idempotency, non-dismissible protection, recipient authorization,
AnnouncementRecipient lifecycle fields and ANNOUNCEMENT_DISMISSED audit.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from team_announcements.models import AnnouncementRecipient, TeamAnnouncement
from team_announcements.services import (
    AnnouncementDismissError,
    dismiss_announcement,
    dashboard_feed_payload,
    mark_announcements_seen,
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
        "title": "Dismiss me",
        "message": "Body for dismissal tests.",
        "occasion": "Team Note",
        "start_at": now - timedelta(hours=1),
        "expires_at": now + timedelta(days=1),
        "status": TeamAnnouncement.Status.ACTIVE,
        "targeting_mode": TeamAnnouncement.TargetingMode.ALL,
        "display_style": TeamAnnouncement.DisplayStyle.CARD,
        "is_dismissible": True,
    }
    defaults.update(overrides)
    return TeamAnnouncement.objects.create(**defaults)


class DismissServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("dis_admin", User.Role.ADMINISTRATOR)
        cls.manager = make_user("dis_mgr", User.Role.INTERNSHIP_OFFER_MANAGER)
        cls.student = make_user("dis_stud", User.Role.STUDENT)

    def test_dismiss_creates_recipient_state(self):
        announcement = make_announcement()
        state = dismiss_announcement(self.admin, announcement)
        self.assertIsNotNone(state.dismissed_at)
        self.assertIsNotNone(state.first_seen_at)
        self.assertTrue(state.is_dismissed)
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, TeamAnnouncement.Status.ACTIVE)

    def test_dismissal_is_per_user(self):
        announcement = make_announcement()
        dismiss_announcement(self.admin, announcement)
        self.assertTrue(
            AnnouncementRecipient.objects.filter(
                announcement=announcement, user=self.admin
            ).exists()
        )
        self.assertFalse(
            AnnouncementRecipient.objects.filter(
                announcement=announcement, user=self.manager
            ).exists()
        )
        # Other user still sees it in the feed payload.
        payload = dashboard_feed_payload(self.manager, include_dismissed=False)
        self.assertEqual(len(payload["CARD"]), 1)

    def test_dismissed_user_excluded_from_feed(self):
        announcement = make_announcement()
        dismiss_announcement(self.admin, announcement)
        payload = dashboard_feed_payload(self.admin, include_dismissed=False)
        self.assertEqual(payload["CARD"], [])
        # Include path still returns it for audit/admin views.
        payload_all = dashboard_feed_payload(self.admin, include_dismissed=True)
        self.assertEqual(len(payload_all["CARD"]), 1)

    def test_dismiss_is_idempotent(self):
        announcement = make_announcement()
        first = dismiss_announcement(self.admin, announcement)
        second = dismiss_announcement(self.admin, announcement)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(
            AnnouncementRecipient.objects.filter(
                announcement=announcement, user=self.admin
            ).count(),
            1,
        )
        self.assertEqual(first.dismissed_at, second.dismissed_at)

    def test_non_dismissible_rejected(self):
        announcement = make_announcement(is_dismissible=False)
        with self.assertRaises(AnnouncementDismissError):
            dismiss_announcement(self.admin, announcement)
        self.assertFalse(AnnouncementRecipient.objects.exists())

    def test_non_recipient_rejected(self):
        announcement = make_announcement(
            targeting_mode=TeamAnnouncement.TargetingMode.ROLES,
            target_roles=[User.Role.INTERNSHIP_OFFER_MANAGER],
        )
        with self.assertRaises(AnnouncementDismissError):
            dismiss_announcement(self.admin, announcement)

    def test_student_cannot_dismiss(self):
        announcement = make_announcement()
        with self.assertRaises(AnnouncementDismissError):
            dismiss_announcement(self.student, announcement)

    def test_draft_cannot_be_dismissed(self):
        announcement = make_announcement(status=TeamAnnouncement.Status.DRAFT)
        with self.assertRaises(AnnouncementDismissError):
            dismiss_announcement(self.admin, announcement)

    def test_scheduled_and_expired_announcements_cannot_be_dismissed(self):
        now = timezone.now()
        inactive_windows = (
            {
                "status": TeamAnnouncement.Status.SCHEDULED,
                "start_at": now + timedelta(hours=1),
                "expires_at": now + timedelta(days=1),
            },
            {
                "status": TeamAnnouncement.Status.EXPIRED,
                "start_at": now - timedelta(days=2),
                "expires_at": now - timedelta(hours=1),
            },
        )
        for overrides in inactive_windows:
            with self.subTest(status=overrides["status"]):
                announcement = make_announcement(**overrides)
                with self.assertRaises(AnnouncementDismissError):
                    dismiss_announcement(self.admin, announcement, at=now)

    def test_dismiss_writes_audit_log(self):
        announcement = make_announcement(title="Audited dismiss")
        dismiss_announcement(self.admin, announcement, request=None)
        entry = AuditLog.objects.get(action="ANNOUNCEMENT_DISMISSED")
        self.assertEqual(entry.user, self.admin)
        self.assertEqual(
            entry.entity_type, "team_announcements.TeamAnnouncement"
        )
        self.assertEqual(entry.entity_id, str(announcement.pk))
        self.assertIn("Audited dismiss", entry.description)
        self.assertEqual(entry.new_value["dismissed"], True)

    def test_mark_announcements_seen_upserts_first_seen(self):
        announcement = make_announcement()
        created = mark_announcements_seen(self.admin, [announcement])
        self.assertEqual(created, 1)
        state = AnnouncementRecipient.objects.get(
            announcement=announcement, user=self.admin
        )
        self.assertIsNotNone(state.first_seen_at)
        self.assertIsNone(state.dismissed_at)
        # Second call is a no-op for existing rows.
        created_again = mark_announcements_seen(self.admin, [announcement])
        self.assertEqual(created_again, 0)

    def test_mark_seen_does_not_clear_dismissed(self):
        announcement = make_announcement()
        dismiss_announcement(self.admin, announcement)
        mark_announcements_seen(self.admin, [announcement])
        state = AnnouncementRecipient.objects.get(
            announcement=announcement, user=self.admin
        )
        self.assertIsNotNone(state.dismissed_at)


class DismissEndpointTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("disep_admin", User.Role.ADMINISTRATOR)
        cls.manager = make_user("disep_mgr", User.Role.INTERNSHIP_OFFER_MANAGER)
        cls.student = make_user("disep_stud", User.Role.STUDENT)

    def setUp(self):
        self.announcement = make_announcement()
        self.url = reverse(
            "team_announcements:dismiss", kwargs={"pk": self.announcement.pk}
        )

    def test_anonymous_gets_403(self):
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 403)

    def test_get_not_allowed(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 405)

    def test_recipient_dismiss_success(self):
        self.client.force_login(self.admin)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["announcement_id"], self.announcement.pk)
        self.assertIsNotNone(data["dismissed_at"])
        self.assertTrue(
            AnnouncementRecipient.objects.filter(
                announcement=self.announcement, user=self.admin
            ).exists()
        )

    def test_recipient_dismiss_idempotent_endpoint(self):
        self.client.force_login(self.admin)
        self.client.post(self.url)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)

    def test_non_recipient_gets_404(self):
        # manager is a recipient under ALL; retarget to exclude them
        self.announcement.targeting_mode = (
            TeamAnnouncement.TargetingMode.ROLES
        )
        self.announcement.target_roles = [User.Role.ACADEMIC_CONTENT_MANAGER]
        self.announcement.save(
            update_fields=["targeting_mode", "target_roles"]
        )
        self.client.force_login(self.manager)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 404)

    def test_non_dismissible_gets_400(self):
        self.announcement.is_dismissible = False
        self.announcement.save(update_fields=["is_dismissible"])
        self.client.force_login(self.admin)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 400)
        self.assertIn("detail", response.json())

    def test_dismiss_writes_audit_via_endpoint(self):
        self.client.force_login(self.admin)
        self.client.post(self.url)
        self.assertTrue(
            AuditLog.objects.filter(action="ANNOUNCEMENT_DISMISSED").exists()
        )

    def test_feed_excludes_after_endpoint_dismiss(self):
        feed_url = reverse("team_announcements:dashboard_feed")
        self.client.force_login(self.admin)
        before = self.client.get(feed_url).json()
        self.assertEqual(len(before["cards"]), 1)
        self.client.post(self.url)
        after = self.client.get(feed_url).json()
        self.assertEqual(after["cards"], [])

    def test_feed_marks_first_seen(self):
        feed_url = reverse("team_announcements:dashboard_feed")
        self.client.force_login(self.admin)
        self.client.get(feed_url)
        state = AnnouncementRecipient.objects.get(
            announcement=self.announcement, user=self.admin
        )
        self.assertIsNotNone(state.first_seen_at)
        self.assertIsNone(state.dismissed_at)


class AnnouncementImageAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("img_access_admin", User.Role.ADMINISTRATOR)

    def test_recipient_cannot_fetch_scheduled_or_expired_image(self):
        self.client.force_login(self.admin)
        now = timezone.now()
        inactive_windows = (
            {
                "status": TeamAnnouncement.Status.SCHEDULED,
                "start_at": now + timedelta(hours=1),
                "expires_at": now + timedelta(days=1),
            },
            {
                "status": TeamAnnouncement.Status.EXPIRED,
                "start_at": now - timedelta(days=2),
                "expires_at": now - timedelta(hours=1),
            },
        )
        for overrides in inactive_windows:
            with self.subTest(status=overrides["status"]):
                announcement = make_announcement(**overrides)
                announcement.image.name = "team_announcements/private.png"
                announcement.save(update_fields=["image"])
                response = self.client.get(
                    reverse(
                        "team_announcements:image",
                        kwargs={"pk": announcement.pk},
                    )
                )
                self.assertEqual(response.status_code, 404)


class AdminAuditCoverageTests(TestCase):
    """Every important administrative action must leave an AuditLog row."""

    @classmethod
    def setUpTestData(cls):
        cls.superadmin = make_user("audit_super", User.Role.SUPER_ADMINISTRATOR)

    def setUp(self):
        self.client.force_login(self.superadmin)

    def _create_draft(self, title="Audited announcement"):
        return make_announcement(
            title=title,
            status=TeamAnnouncement.Status.DRAFT,
        )

    def test_create_is_audited(self):
        # Create via the real view so form_valid runs.
        url = reverse("team_announcements:create")
        now = timezone.now()
        response = self.client.post(
            url,
            {
                "title": "New via form",
                "message": "Hello",
                "occasion": "Custom",
                "display_style": TeamAnnouncement.DisplayStyle.POPUP,
                "targeting_mode": TeamAnnouncement.TargetingMode.ALL,
                "start_at": now.strftime("%Y-%m-%dT%H:%M"),
                "expires_at": (now + timedelta(days=2)).strftime(
                    "%Y-%m-%dT%H:%M"
                ),
                "priority": 0,
                "is_dismissible": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        entry = AuditLog.objects.filter(action="ANNOUNCEMENT_CREATED").first()
        self.assertIsNotNone(entry)
        self.assertEqual(entry.user, self.superadmin)

    def test_update_is_audited(self):
        announcement = self._create_draft()
        url = reverse(
            "team_announcements:update", kwargs={"pk": announcement.pk}
        )
        now = timezone.now()
        response = self.client.post(
            url,
            {
                "title": "Updated title",
                "message": "Hello again",
                "occasion": "Custom",
                "display_style": TeamAnnouncement.DisplayStyle.CARD,
                "targeting_mode": TeamAnnouncement.TargetingMode.ALL,
                "start_at": now.strftime("%Y-%m-%dT%H:%M"),
                "expires_at": (now + timedelta(days=3)).strftime(
                    "%Y-%m-%dT%H:%M"
                ),
                "priority": 2,
                "is_dismissible": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        entry = AuditLog.objects.filter(action="ANNOUNCEMENT_UPDATED").first()
        self.assertIsNotNone(entry)
        self.assertEqual(entry.old_value["title"], "Audited announcement")
        self.assertEqual(entry.new_value["title"], "Updated title")

    def test_publish_is_audited(self):
        announcement = self._create_draft()
        url = reverse(
            "team_announcements:publish", kwargs={"pk": announcement.pk}
        )
        response = self.client.post(url, {"action": "publish"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            AuditLog.objects.filter(action="ANNOUNCEMENT_PUBLISHED").exists()
        )

    def test_schedule_is_audited(self):
        announcement = self._create_draft()
        # Ensure a future start so publish records a scheduled transition.
        announcement.start_at = timezone.now() + timedelta(hours=2)
        announcement.expires_at = timezone.now() + timedelta(days=2)
        announcement.save(update_fields=["start_at", "expires_at"])
        url = reverse(
            "team_announcements:publish", kwargs={"pk": announcement.pk}
        )
        response = self.client.post(url, {"action": "schedule"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            AuditLog.objects.filter(action="ANNOUNCEMENT_SCHEDULED").exists()
        )

    def test_unpublish_is_audited(self):
        announcement = make_announcement()
        url = reverse(
            "team_announcements:publish", kwargs={"pk": announcement.pk}
        )
        response = self.client.post(url, {"action": "unpublish"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            AuditLog.objects.filter(action="ANNOUNCEMENT_UNPUBLISHED").exists()
        )

    def test_delete_is_audited_and_preserves_history(self):
        announcement = make_announcement(title="Delete audited")
        url = reverse(
            "team_announcements:delete", kwargs={"pk": announcement.pk}
        )
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        entry = AuditLog.objects.filter(action="ANNOUNCEMENT_DELETED").first()
        self.assertIsNotNone(entry)
        self.assertEqual(entry.entity_id, str(announcement.pk))
        self.assertEqual(entry.old_value["title"], "Delete audited")
        self.assertFalse(
            TeamAnnouncement.objects.filter(pk=announcement.pk).exists()
        )

    def test_audit_list_requires_report_role(self):
        # Student / ambassador must not reach the audit log surface.
        student = make_user("audit_stud", User.Role.STUDENT)
        self.client.force_login(student)
        from django.urls import reverse as r

        response = self.client.get(r("audit:log_list"))
        self.assertIn(response.status_code, (302, 403))
