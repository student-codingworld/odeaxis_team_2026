"""Dynamic recipient targeting tests (Feature Phase 5).

Covers all/role/individual/combined targeting, live re-resolution for
newly eligible authorities, role registry dynamism, deduplication and
ineligible-account exclusion.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from team_announcements.models import TeamAnnouncement
from team_announcements.services import (
    eligible_authorities,
    eligible_role_choices,
    recipient_count,
    resolve_recipients,
    user_is_recipient,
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
        "title": "Targeting check",
        "message": "Hello team",
        "occasion": "Team Celebration",
        "start_at": now - timedelta(hours=1),
        "expires_at": now + timedelta(days=1),
        "status": TeamAnnouncement.Status.ACTIVE,
        "targeting_mode": TeamAnnouncement.TargetingMode.ALL,
    }
    defaults.update(overrides)
    return TeamAnnouncement.objects.create(**defaults)


class EligibleAuthorityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superadmin = make_user("t_super", User.Role.SUPER_ADMINISTRATOR)
        cls.admin = make_user("t_admin", User.Role.ADMINISTRATOR)
        cls.manager = make_user("t_mgr", User.Role.INTERNSHIP_OFFER_MANAGER)
        cls.student = make_user("t_stud", User.Role.STUDENT)
        cls.ambassador = make_user("t_amb", User.Role.AMBASSADOR)
        cls.inactive = make_user(
            "t_inactive",
            User.Role.ADMINISTRATOR,
            is_active=False,
            account_status=User.AccountStatus.INACTIVE,
        )
        cls.suspended = make_user(
            "t_susp",
            User.Role.ACADEMIC_CONTENT_MANAGER,
            account_status=User.AccountStatus.SUSPENDED,
            is_active=False,
        )

    def test_eligible_excludes_students_ambassadors_inactive(self):
        usernames = set(
            eligible_authorities().values_list("username", flat=True)
        )
        self.assertIn("t_super", usernames)
        self.assertIn("t_admin", usernames)
        self.assertIn("t_mgr", usernames)
        self.assertNotIn("t_stud", usernames)
        self.assertNotIn("t_amb", usernames)
        self.assertNotIn("t_inactive", usernames)
        self.assertNotIn("t_susp", usernames)

    def test_role_choices_exclude_student_and_ambassador(self):
        values = {value for value, _label in eligible_role_choices()}
        self.assertNotIn(User.Role.STUDENT, values)
        self.assertNotIn(User.Role.AMBASSADOR, values)
        self.assertIn(User.Role.SUPER_ADMINISTRATOR, values)
        self.assertIn(User.Role.ADMINISTRATOR, values)

    def test_role_choices_read_live_from_user_model(self):
        """Adding a role to User.Role.choices appears without code changes here."""
        # Simulate a newly registered role key already present on the model.
        self.assertIn(
            User.Role.AMBASSADOR_MANAGER,
            {value for value, _ in eligible_role_choices()},
        )
        # Choices come from the model registry, not a hard-coded local list.
        from django.contrib.auth import get_user_model as gum

        self.assertEqual(
            {v for v, _ in eligible_role_choices()},
            {
                v
                for v, _ in gum().Role.choices
                if v not in (gum().Role.STUDENT, gum().Role.AMBASSADOR)
            },
        )


class ResolveRecipientsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superadmin = make_user("r_super", User.Role.SUPER_ADMINISTRATOR)
        cls.admin1 = make_user("r_admin1", User.Role.ADMINISTRATOR)
        cls.admin2 = make_user("r_admin2", User.Role.ADMINISTRATOR)
        cls.reports = make_user("r_reports", User.Role.REPORTING_AUDIT_VIEWER)
        cls.content = make_user(
            "r_content", User.Role.ACADEMIC_CONTENT_MANAGER
        )
        cls.student = make_user("r_stud", User.Role.STUDENT)
        cls.ambassador = make_user("r_amb", User.Role.AMBASSADOR)

    def test_all_authorities_targeting(self):
        announcement = make_announcement(
            targeting_mode=TeamAnnouncement.TargetingMode.ALL
        )
        usernames = set(
            resolve_recipients(announcement).values_list("username", flat=True)
        )
        self.assertIn("r_super", usernames)
        self.assertIn("r_admin1", usernames)
        self.assertIn("r_reports", usernames)
        self.assertNotIn("r_stud", usernames)
        self.assertNotIn("r_amb", usernames)

    def test_role_specific_targeting(self):
        announcement = make_announcement(
            targeting_mode=TeamAnnouncement.TargetingMode.ROLES,
            target_roles=[User.Role.ADMINISTRATOR],
        )
        usernames = set(
            resolve_recipients(announcement).values_list("username", flat=True)
        )
        self.assertEqual(usernames, {"r_admin1", "r_admin2"})

    def test_multiple_role_selection(self):
        announcement = make_announcement(
            targeting_mode=TeamAnnouncement.TargetingMode.ROLES,
            target_roles=[
                User.Role.ADMINISTRATOR,
                User.Role.REPORTING_AUDIT_VIEWER,
            ],
        )
        usernames = set(
            resolve_recipients(announcement).values_list("username", flat=True)
        )
        self.assertEqual(
            usernames, {"r_admin1", "r_admin2", "r_reports"}
        )

    def test_individual_targeting(self):
        announcement = make_announcement(
            targeting_mode=TeamAnnouncement.TargetingMode.INDIVIDUALS,
        )
        announcement.target_users.set([self.content, self.reports])
        usernames = set(
            resolve_recipients(announcement).values_list("username", flat=True)
        )
        self.assertEqual(usernames, {"r_content", "r_reports"})

    def test_combined_roles_and_individuals_deduplicated(self):
        announcement = make_announcement(
            targeting_mode=TeamAnnouncement.TargetingMode.ROLES_AND_INDIVIDUALS,
            target_roles=[User.Role.ADMINISTRATOR],
        )
        # admin1 is already covered by the role; adding them again must not
        # produce a duplicate row.
        announcement.target_users.set([self.admin1, self.content])
        recipients = resolve_recipients(announcement)
        usernames = list(recipients.values_list("username", flat=True))
        self.assertEqual(len(usernames), len(set(usernames)))
        self.assertEqual(
            set(usernames),
            {"r_admin1", "r_admin2", "r_content"},
        )
        self.assertEqual(recipient_count(announcement), 3)

    def test_newly_eligible_authority_included_without_resave(self):
        announcement = make_announcement(
            targeting_mode=TeamAnnouncement.TargetingMode.ALL
        )
        before = recipient_count(announcement)
        make_user("r_brand_new", User.Role.ADMINISTRATOR)
        after = recipient_count(announcement)
        self.assertEqual(after, before + 1)

    def test_newly_created_role_discovered_dynamically(self):
        """A role key stored on the announcement is honoured if it exists."""
        # AMBASSADOR_MANAGER is a real role; target it specifically.
        make_user("r_am_mgr", User.Role.AMBASSADOR_MANAGER)
        announcement = make_announcement(
            targeting_mode=TeamAnnouncement.TargetingMode.ROLES,
            target_roles=[User.Role.AMBASSADOR_MANAGER],
        )
        usernames = set(
            resolve_recipients(announcement).values_list("username", flat=True)
        )
        self.assertEqual(usernames, {"r_am_mgr"})

    def test_stale_role_key_is_ignored_safely(self):
        announcement = make_announcement(
            targeting_mode=TeamAnnouncement.TargetingMode.ROLES,
            target_roles=["ROLE_THAT_NO_LONGER_EXISTS"],
        )
        self.assertEqual(recipient_count(announcement), 0)

    def test_inactive_individual_excluded_from_resolution(self):
        inactive = make_user(
            "r_inact",
            User.Role.ADMINISTRATOR,
            is_active=False,
            account_status=User.AccountStatus.INACTIVE,
        )
        announcement = make_announcement(
            targeting_mode=TeamAnnouncement.TargetingMode.INDIVIDUALS,
        )
        announcement.target_users.set([inactive, self.admin1])
        usernames = set(
            resolve_recipients(announcement).values_list("username", flat=True)
        )
        self.assertEqual(usernames, {"r_admin1"})

    def test_user_is_recipient_helper(self):
        announcement = make_announcement(
            targeting_mode=TeamAnnouncement.TargetingMode.ROLES,
            target_roles=[User.Role.REPORTING_AUDIT_VIEWER],
        )
        self.assertTrue(user_is_recipient(self.reports, announcement))
        self.assertFalse(user_is_recipient(self.student, announcement))
        self.assertFalse(user_is_recipient(None, announcement))

    def test_empty_role_and_individual_targeting_resolves_empty(self):
        announcement = make_announcement(
            targeting_mode=TeamAnnouncement.TargetingMode.ROLES_AND_INDIVIDUALS,
            target_roles=[],
        )
        self.assertEqual(recipient_count(announcement), 0)


class FormTargetingValidationTests(TestCase):
    def setUp(self):
        from team_announcements.forms import TeamAnnouncementForm

        self.Form = TeamAnnouncementForm
        self.admin = make_user("f_admin", User.Role.ADMINISTRATOR)
        self.student = make_user("f_stud", User.Role.STUDENT)
        self.now = timezone.now()

    def _payload(self, **overrides):
        data = {
            "title": "Form targeting",
            "message": "Body",
            "occasion": "Custom",
            "display_style": "CARD",
            "targeting_mode": "ALL",
            "start_at": self.now.strftime("%Y-%m-%dT%H:%M"),
            "expires_at": (self.now + timedelta(days=1)).strftime(
                "%Y-%m-%dT%H:%M"
            ),
            "priority": "0",
            "is_dismissible": "on",
        }
        data.update(overrides)
        return data

    def test_individual_queryset_excludes_students(self):
        form = self.Form()
        usernames = set(
            form.fields["target_users"].queryset.values_list(
                "username", flat=True
            )
        )
        self.assertIn("f_admin", usernames)
        self.assertNotIn("f_stud", usernames)

    def test_posting_student_pk_as_individual_rejected(self):
        form = self.Form(
            data=self._payload(
                targeting_mode="INDIVIDUALS",
                target_users=[str(self.student.pk)],
            )
        )
        self.assertFalse(form.is_valid())
        self.assertIn("target_users", form.errors)

    def test_role_choices_exclude_student(self):
        form = self.Form()
        values = {v for v, _ in form.fields["target_roles"].choices}
        self.assertNotIn(User.Role.STUDENT, values)
        self.assertIn(User.Role.ADMINISTRATOR, values)

    def test_all_mode_clears_role_and_individual_selections(self):
        form = self.Form(
            data=self._payload(
                targeting_mode="ALL",
                target_roles=[User.Role.ADMINISTRATOR],
                target_users=[str(self.admin.pk)],
            )
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["target_roles"], [])
