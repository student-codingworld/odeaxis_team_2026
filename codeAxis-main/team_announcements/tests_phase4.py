"""Super Administrator management view tests (Feature Phase 4)."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from team_announcements.models import TeamAnnouncement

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
        "title": "Team celebration",
        "message": "Congratulations to the whole team!",
        "occasion": "Team Achievement",
        "start_at": now - timedelta(hours=1),
        "expires_at": now + timedelta(days=2),
        "status": TeamAnnouncement.Status.ACTIVE,
        "display_style": TeamAnnouncement.DisplayStyle.CARD,
        "targeting_mode": TeamAnnouncement.TargetingMode.ALL,
    }
    defaults.update(overrides)
    return TeamAnnouncement.objects.create(**defaults)


class AnnouncementPermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superadmin = make_user("annsuper", User.Role.SUPER_ADMINISTRATOR)
        cls.admin = make_user("annadmin", User.Role.ADMINISTRATOR)
        cls.student = make_user("annstudent", User.Role.STUDENT)
        cls.announcement = make_announcement()

    def test_list_requires_login(self):
        response = self.client.get(reverse("team_announcements:list"))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('team_announcements:list')}",
        )

    def test_non_super_admin_gets_403(self):
        for user in (self.admin, self.student):
            self.client.force_login(user)
            for name in (
                "team_announcements:list",
                "team_announcements:create",
            ):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 403, name)
            response = self.client.post(
                reverse("team_announcements:delete", args=[self.announcement.pk])
            )
            self.assertEqual(response.status_code, 403)
            self.client.logout()

    def test_super_admin_can_view_list_and_detail(self):
        self.client.force_login(self.superadmin)
        response = self.client.get(reverse("team_announcements:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Team greetings")
        response = self.client.get(
            reverse("team_announcements:detail", args=[self.announcement.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Team celebration")

    def test_sidebar_link_for_super_admin_only(self):
        from accounts.services import sidebar_groups

        super_groups = sidebar_groups(self.superadmin)
        admin_groups = sidebar_groups(self.admin)
        super_links = [
            label for _g, links in super_groups for label, _u, _i in links
        ]
        admin_links = [
            label for _g, links in admin_groups for label, _u, _i in links
        ]
        self.assertIn("Team greetings & announcements", super_links)
        self.assertNotIn("Team greetings & announcements", admin_links)


class AnnouncementCrudTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superadmin = make_user("crudsuper", User.Role.SUPER_ADMINISTRATOR)

    def setUp(self):
        self.client.force_login(self.superadmin)

    def _form_payload(self, **overrides):
        now = timezone.now()
        data = {
            "title": "Happy New Year",
            "message": "Wishing everyone a fantastic year ahead.",
            "occasion": "New Year",
            "display_style": "BANNER",
            "targeting_mode": "ALL",
            "target_roles": [],
            "start_at": now.strftime("%Y-%m-%dT%H:%M"),
            "expires_at": (now + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M"),
            "priority": "3",
            "is_dismissible": "on",
        }
        data.update(overrides)
        return data

    def test_create_draft_and_audit(self):
        response = self.client.post(
            reverse("team_announcements:create"), self._form_payload()
        )
        announcement = TeamAnnouncement.objects.get(title="Happy New Year")
        self.assertRedirects(
            response,
            reverse("team_announcements:detail", args=[announcement.pk]),
        )
        self.assertEqual(announcement.status, TeamAnnouncement.Status.DRAFT)
        self.assertEqual(announcement.created_by, self.superadmin)
        self.assertTrue(
            AuditLog.objects.filter(
                action="ANNOUNCEMENT_CREATED",
                entity_id=str(announcement.pk),
                user=self.superadmin,
            ).exists()
        )

    def test_create_rejects_invalid_date_range(self):
        now = timezone.now()
        response = self.client.post(
            reverse("team_announcements:create"),
            self._form_payload(
                start_at=(now + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M"),
                expires_at=now.strftime("%Y-%m-%dT%H:%M"),
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Expiry must not be before")
        self.assertFalse(TeamAnnouncement.objects.filter(title="Happy New Year").exists())

    def test_create_requires_role_selection_for_role_mode(self):
        response = self.client.post(
            reverse("team_announcements:create"),
            self._form_payload(targeting_mode="ROLES", target_roles=[]),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Select at least one role")

    def test_update_and_audit(self):
        announcement = make_announcement(title="Old title")
        response = self.client.post(
            reverse("team_announcements:update", args=[announcement.pk]),
            self._form_payload(title="Renewed title"),
        )
        announcement.refresh_from_db()
        self.assertEqual(announcement.title, "Renewed title")
        self.assertRedirects(
            response,
            reverse("team_announcements:detail", args=[announcement.pk]),
        )
        self.assertTrue(
            AuditLog.objects.filter(
                action="ANNOUNCEMENT_UPDATED",
                entity_id=str(announcement.pk),
            ).exists()
        )

    def test_delete_preserves_audit(self):
        announcement = make_announcement(title="Temporary note")
        pk = announcement.pk
        response = self.client.post(
            reverse("team_announcements:delete", args=[pk])
        )
        self.assertRedirects(response, reverse("team_announcements:list"))
        self.assertFalse(TeamAnnouncement.objects.filter(pk=pk).exists())
        entry = AuditLog.objects.filter(
            action="ANNOUNCEMENT_DELETED", entity_id=str(pk)
        ).first()
        self.assertIsNotNone(entry)
        self.assertEqual(entry.user, self.superadmin)

    def test_delete_get_not_allowed(self):
        announcement = make_announcement()
        response = self.client.get(
            reverse("team_announcements:delete", args=[announcement.pk])
        )
        self.assertEqual(response.status_code, 404)
        self.assertTrue(TeamAnnouncement.objects.filter(pk=announcement.pk).exists())

    def test_publish_action(self):
        now = timezone.now()
        announcement = make_announcement(
            status=TeamAnnouncement.Status.DRAFT,
            start_at=now + timedelta(hours=1),
            expires_at=now + timedelta(days=1),
        )
        response = self.client.post(
            reverse("team_announcements:publish", args=[announcement.pk]),
            {"action": "publish"},
        )
        announcement.refresh_from_db()
        after = timezone.now()
        self.assertEqual(announcement.status, TeamAnnouncement.Status.ACTIVE)
        self.assertLessEqual(announcement.start_at, after)
        self.assertGreaterEqual(announcement.start_at, now)
        self.assertTrue(
            AuditLog.objects.filter(
                action="ANNOUNCEMENT_PUBLISHED",
                entity_id=str(announcement.pk),
            ).exists()
        )
        self.assertRedirects(
            response,
            reverse("team_announcements:detail", args=[announcement.pk]),
        )

    def test_saving_priority_then_publishing(self):
        announcement = make_announcement(
            status=TeamAnnouncement.Status.DRAFT,
            start_at=timezone.now() - timedelta(minutes=1),
            expires_at=timezone.now() + timedelta(days=1),
        )
        self.client.post(
            reverse("team_announcements:update", args=[announcement.pk]),
            self._form_payload(title=announcement.title, priority="7"),
        )
        announcement.refresh_from_db()
        self.assertEqual(announcement.priority, 7)
        self.assertEqual(announcement.status, TeamAnnouncement.Status.DRAFT)

        response = self.client.post(
            reverse("team_announcements:publish", args=[announcement.pk]),
            {},
        )

        announcement.refresh_from_db()
        self.assertRedirects(
            response,
            reverse("team_announcements:detail", args=[announcement.pk]),
        )
        self.assertEqual(announcement.status, TeamAnnouncement.Status.ACTIVE)
        self.assertTrue(
            AuditLog.objects.filter(
                action="ANNOUNCEMENT_PUBLISHED",
                entity_id=str(announcement.pk),
            ).exists()
        )

    def test_publish_accepts_legacy_publish_now_action(self):
        announcement = make_announcement(
            status=TeamAnnouncement.Status.DRAFT,
            start_at=timezone.now() - timedelta(minutes=1),
            expires_at=timezone.now() + timedelta(days=1),
        )

        self.client.post(
            reverse("team_announcements:publish", args=[announcement.pk]),
            {"action": "Publish now"},
        )

        announcement.refresh_from_db()
        self.assertEqual(announcement.status, TeamAnnouncement.Status.ACTIVE)

    def test_schedule_requires_future_start(self):
        announcement = make_announcement(
            status=TeamAnnouncement.Status.DRAFT,
            start_at=timezone.now() - timedelta(hours=1),
        )
        self.client.post(
            reverse("team_announcements:publish", args=[announcement.pk]),
            {"action": "schedule"},
        )
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, TeamAnnouncement.Status.DRAFT)


class AnnouncementListStatsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superadmin = make_user("statsuper", User.Role.SUPER_ADMINISTRATOR)
        now = timezone.now()
        TeamAnnouncement.objects.create(
            title="D1",
            message="m",
            occasion="x",
            start_at=now,
            expires_at=now + timedelta(days=1),
            status=TeamAnnouncement.Status.DRAFT,
        )
        TeamAnnouncement.objects.create(
            title="S1",
            message="m",
            occasion="x",
            start_at=now + timedelta(days=1),
            expires_at=now + timedelta(days=2),
            status=TeamAnnouncement.Status.SCHEDULED,
        )
        TeamAnnouncement.objects.create(
            title="A1",
            message="m",
            occasion="x",
            start_at=now - timedelta(hours=1),
            expires_at=now + timedelta(days=1),
            status=TeamAnnouncement.Status.ACTIVE,
        )
        TeamAnnouncement.objects.create(
            title="E1",
            message="m",
            occasion="x",
            start_at=now - timedelta(days=5),
            expires_at=now - timedelta(days=1),
            status=TeamAnnouncement.Status.EXPIRED,
        )

    def test_stats_and_filters(self):
        self.client.force_login(self.superadmin)
        response = self.client.get(reverse("team_announcements:list"))
        self.assertEqual(response.status_code, 200)
        stats = response.context["stats"]
        self.assertEqual(stats["total"], 4)
        self.assertEqual(stats["draft"], 1)
        self.assertEqual(stats["scheduled"], 1)
        self.assertEqual(stats["active"], 1)
        self.assertEqual(stats["expired"], 1)

        response = self.client.get(
            reverse("team_announcements:list"), {"status": "ACTIVE"}
        )
        self.assertEqual(len(response.context["announcements"]), 1)
        self.assertEqual(response.context["announcements"][0].title, "A1")

        response = self.client.get(
            reverse("team_announcements:list"), {"q": "D1"}
        )
        self.assertEqual(len(response.context["announcements"]), 1)
