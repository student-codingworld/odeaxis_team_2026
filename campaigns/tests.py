"""Phase 4: campaign lifecycle, visibility, eligibility, capacity and
manager permission tests."""
import shutil
import tempfile
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from programs.models import Branch, Program

from .models import InternshipBatch, InternshipCampaign
from .services import (
    batch_enrollment_eligibility,
    calculate_campaign_status,
    duplicate_campaign,
    refresh_campaign_status,
    remaining_capacity,
    set_campaign_published,
    set_registration_paused,
)

UserModel = get_user_model()

PASSWORD = "S3cure!TestPassw0rd"

MEDIA_ROOT = tempfile.mkdtemp(prefix="codeaxis-p14-camp-media-")


def make_user(username, role):
    return UserModel.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=PASSWORD,
        role=role,
    )


def make_program(code="CSE"):
    branch, _ = Branch.objects.get_or_create(code=code.upper(), name=f"{code} Dept")
    return Program.objects.create(
        name=f"{code} Engineering",
        program_code=code.upper(),
        short_description="Test program.",
        duration_text="8 weeks",
        duration_weeks=8,
        branch=branch,
    )


def make_campaign(**overrides):
    now = timezone.now()
    payload = {
        "name": "Summer Internship 2026",
        "campaign_code": f"SUMMER26-{uuid.uuid4().hex[:8]}",
        "campaign_type": InternshipCampaign.CampaignType.SUMMER,
        "short_description": "Summer internship campaign.",
        "display_start": now - timedelta(days=2),
        "display_end": now + timedelta(days=60),
        "registration_start": now - timedelta(days=1),
        "registration_end": now + timedelta(days=30),
    }
    payload.update(overrides)
    return InternshipCampaign.objects.create(**payload)


def make_batch(campaign, program, **overrides):
    now = timezone.now()
    payload = {
        "campaign": campaign,
        "program": program,
        "batch_code": f"B-{campaign.campaign_code}-01",
        "name": "Batch 1",
        "start_date": now + timedelta(days=10),
        "end_date": now + timedelta(days=68),
        "registration_start": now - timedelta(days=1),
        "registration_end": now + timedelta(days=25),
        "maximum_students": 30,
    }
    payload.update(overrides)
    return InternshipBatch.objects.create(**payload)


class LifecycleServiceTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        # Fixed window: display Jan-Jun 2026, registration Jan-Feb 2026.
        self.campaign = InternshipCampaign.objects.create(
            name="Lifecycle Campaign",
            campaign_code="LIFE01",
            short_description="Lifecycle tests.",
            display_start=self.now + timedelta(days=30),
            display_end=self.now + timedelta(days=200),
            registration_start=self.now + timedelta(days=31),
            registration_end=self.now + timedelta(days=90),
        )

    def status_at(self, at):
        return calculate_campaign_status(self.campaign, at=at)

    def test_unpublished_is_draft(self):
        self.campaign.is_published = False
        self.assertEqual(self.status_at(self.now), InternshipCampaign.Status.DRAFT)

    def test_published_before_display_is_scheduled(self):
        self.campaign.is_published = True
        self.assertEqual(
            self.status_at(self.now + timedelta(days=10)),
            InternshipCampaign.Status.SCHEDULED,
        )

    def test_within_registration_window_is_registration_open(self):
        self.campaign.is_published = True
        self.assertEqual(
            self.status_at(self.now + timedelta(days=40)),
            InternshipCampaign.Status.REGISTRATION_OPEN,
        )

    def test_after_registration_window_is_registration_closed(self):
        self.campaign.is_published = True
        self.assertEqual(
            self.status_at(self.now + timedelta(days=100)),
            InternshipCampaign.Status.REGISTRATION_CLOSED,
        )

    def test_after_registration_with_started_batch_is_in_progress(self):
        self.campaign.is_published = True
        InternshipBatch.objects.create(
            campaign=self.campaign,
            program=make_program(),
            batch_code="LIFE-B1",
            name="Batch",
            start_date=self.now + timedelta(days=95),
            end_date=self.now + timedelta(days=150),
            registration_start=self.now + timedelta(days=31),
            registration_end=self.now + timedelta(days=90),
            maximum_students=10,
        )
        self.assertEqual(
            self.status_at(self.now + timedelta(days=100)),
            InternshipCampaign.Status.IN_PROGRESS,
        )

    def test_after_display_end_is_completed(self):
        self.campaign.is_published = True
        self.assertEqual(
            self.status_at(self.now + timedelta(days=300)),
            InternshipCampaign.Status.COMPLETED,
        )

    def test_cancelled_wins_over_everything(self):
        self.campaign.is_published = True
        self.campaign.is_cancelled = True
        self.campaign.save()
        self.assertEqual(self.campaign.status, InternshipCampaign.Status.CANCELLED)
        self.assertEqual(
            self.status_at(self.now), InternshipCampaign.Status.CANCELLED
        )

    def test_stored_status_refreshed_on_save_and_refresh(self):
        self.campaign.is_published = True
        self.campaign.save()  # save() recomputes: inside window but pre-display
        self.assertEqual(self.campaign.status, InternshipCampaign.Status.SCHEDULED)
        InternshipCampaign.objects.filter(pk=self.campaign.pk).update(status="DRAFT")
        refresh_campaign_status(self.campaign)
        self.assertEqual(self.campaign.status, InternshipCampaign.Status.SCHEDULED)


class DraftVisibilityTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.draft = make_campaign(name="Draft Campaign", campaign_code="DRAFT01")
        self.published = make_campaign(
            name="Published Campaign",
            campaign_code="PUB01",
            is_published=True,
        )

    def test_public_list_shows_only_published_campaigns(self):
        response = self.client.get(reverse("campaigns:public_list"))
        self.assertEqual(response.status_code, 200)
        names = [c.name for c in response.context["campaigns"]]
        self.assertIn("Published Campaign", names)
        self.assertNotIn("Draft Campaign", names)

    def test_draft_detail_404_for_anonymous(self):
        response = self.client.get(
            reverse("campaigns:public_detail", kwargs={"slug": self.draft.slug})
        )
        self.assertEqual(response.status_code, 404)

    def test_published_detail_renders_with_batches(self):
        program = make_program()
        batch = make_batch(self.published, program, name="Open Batch")
        response = self.client.get(
            reverse("campaigns:public_detail", kwargs={"slug": self.published.slug})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Published Campaign")
        self.assertContains(response, "Open Batch")
        self.assertFalse(response.context["is_preview"])

    def test_offered_manager_can_preview_draft(self):
        manager = make_user("previewmgr", UserModel.Role.INTERNSHIP_OFFER_MANAGER)
        self.client.force_login(manager)
        response = self.client.get(
            reverse("campaigns:public_detail", kwargs={"slug": self.draft.slug})
            + "?preview=1"
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["is_preview"])

    def test_student_cannot_preview_draft(self):
        student = make_user("previewstu", UserModel.Role.STUDENT)
        self.client.force_login(student)
        response = self.client.get(
            reverse("campaigns:public_detail", kwargs={"slug": self.draft.slug})
            + "?preview=1"
        )
        self.assertEqual(response.status_code, 404)

    def test_manager_without_preview_flag_gets_404_for_draft(self):
        manager = make_user("nopreviewmgr", UserModel.Role.INTERNSHIP_OFFER_MANAGER)
        self.client.force_login(manager)
        response = self.client.get(
            reverse("campaigns:public_detail", kwargs={"slug": self.draft.slug})
        )
        self.assertEqual(response.status_code, 404)

    def test_out_of_display_window_not_publicly_visible(self):
        past = make_campaign(
            name="Old Campaign",
            campaign_code="OLD01",
            is_published=True,
            display_start=timezone.now() - timedelta(days=100),
            display_end=timezone.now() - timedelta(days=50),
            registration_start=timezone.now() - timedelta(days=100),
            registration_end=timezone.now() - timedelta(days=60),
        )
        response = self.client.get(
            reverse("campaigns:public_detail", kwargs={"slug": past.slug})
        )
        self.assertEqual(response.status_code, 404)
        listing = self.client.get(reverse("campaigns:public_list"))
        self.assertNotIn(past, listing.context["campaigns"])


class RegistrationWindowTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.campaign = make_campaign(is_published=True)
        self.program = make_program()
        self.batch = make_batch(self.campaign, self.program)

    def test_registration_open_allows_enrollment(self):
        result = batch_enrollment_eligibility(self.batch, at=self.now)
        self.assertTrue(result.allowed)
        self.assertEqual(result.code, "ELIGIBLE")

    def test_registration_not_open(self):
        result = batch_enrollment_eligibility(
            self.batch, at=self.now - timedelta(days=5)
        )
        self.assertFalse(result.allowed)
        self.assertEqual(result.code, "REGISTRATION_NOT_OPEN")

    def test_registration_closed(self):
        result = batch_enrollment_eligibility(
            self.batch, at=self.now + timedelta(days=40)
        )
        self.assertFalse(result.allowed)
        self.assertEqual(result.code, "REGISTRATION_CLOSED")

    def test_paused_registration_blocks(self):
        set_registration_paused(self.campaign, True)
        result = batch_enrollment_eligibility(self.batch, at=self.now)
        self.assertFalse(result.allowed)
        self.assertEqual(result.code, "REGISTRATION_PAUSED")

    def test_unpublished_campaign_blocks(self):
        self.campaign.is_published = False
        self.campaign.save()
        result = batch_enrollment_eligibility(self.batch, at=self.now)
        self.assertEqual(result.code, "CAMPAIGN_UNPUBLISHED")

    def test_cancelled_campaign_blocks(self):
        self.campaign.is_cancelled = True
        self.campaign.save()
        result = batch_enrollment_eligibility(self.batch, at=self.now)
        self.assertEqual(result.code, "CAMPAIGN_CANCELLED")

    def test_inactive_program_blocks(self):
        self.program.is_active = False
        self.program.save()
        result = batch_enrollment_eligibility(self.batch, at=self.now)
        self.assertEqual(result.code, "PROGRAM_INACTIVE")

    def test_inactive_batch_blocks(self):
        self.batch.is_active = False
        self.batch.save()
        result = batch_enrollment_eligibility(self.batch, at=self.now)
        self.assertEqual(result.code, "BATCH_INACTIVE")

    def test_cancelled_batch_blocks(self):
        self.batch.status = InternshipBatch.Status.CANCELLED
        self.batch.save()
        result = batch_enrollment_eligibility(self.batch, at=self.now)
        self.assertEqual(result.code, "BATCH_CANCELLED")


class CapacityTests(TestCase):
    def setUp(self):
        self.campaign = make_campaign(is_published=True)
        self.program = make_program()
        self.batch = make_batch(
            self.campaign, self.program, maximum_students=2, allow_waitlist=True
        )

    def test_remaining_capacity_uses_enrollment_count(self):
        with patch(
            "campaigns.services.enrolled_count", return_value=1
        ) as mocked:
            self.assertEqual(remaining_capacity(self.batch), 1)
            mocked.assert_called_once_with(self.batch)

    def test_full_batch_with_waitlist_blocks_but_offers_waitlist(self):
        with patch("campaigns.services.enrolled_count", return_value=2):
            result = batch_enrollment_eligibility(self.batch)
        self.assertFalse(result.allowed)
        self.assertEqual(result.code, "BATCH_FULL")
        self.assertTrue(result.waitlist_available)

    def test_full_batch_without_waitlist_blocks(self):
        self.batch.allow_waitlist = False
        self.batch.save()
        with patch("campaigns.services.enrolled_count", return_value=2):
            result = batch_enrollment_eligibility(self.batch)
        self.assertFalse(result.allowed)
        self.assertEqual(result.code, "BATCH_FULL")
        self.assertFalse(result.waitlist_available)

    def test_remaining_capacity_never_negative(self):
        with patch("campaigns.services.enrolled_count", return_value=99):
            self.assertEqual(remaining_capacity(self.batch), 0)

    def test_capacity_counts_zero_when_no_enrollments(self):
        self.assertEqual(remaining_capacity(self.batch), self.batch.maximum_students)


class ManagerPermissionTests(TestCase):
    def setUp(self):
        self.url = reverse("campaigns:manager_list")

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(self.url)
        self.assertRedirects(
            response, f"{reverse('accounts:login')}?next={self.url}"
        )

    def test_offer_manager_and_super_admin_allowed(self):
        for role, username in (
            (UserModel.Role.INTERNSHIP_OFFER_MANAGER, "permoffermgr"),
            (UserModel.Role.SUPER_ADMINISTRATOR, "permsuper"),
        ):
            with self.subTest(role=role):
                user = make_user(username, role)
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.url).status_code, 200)
                self.client.logout()

    def test_disallowed_roles_receive_403(self):
        for role, username in (
            (UserModel.Role.ADMINISTRATOR, "permadmin"),
            (UserModel.Role.ACADEMIC_CONTENT_MANAGER, "permcontent"),
            (UserModel.Role.REPORTING_AUDIT_VIEWER, "permreports"),
            (UserModel.Role.STUDENT, "permstudent"),
        ):
            with self.subTest(role=role):
                user = make_user(username, role)
                self.client.force_login(user)
                response = self.client.get(self.url)
                self.assertEqual(response.status_code, 403)

    def test_manager_can_create_publish_and_pause_campaign(self):
        manager = make_user("flowmgr", UserModel.Role.INTERNSHIP_OFFER_MANAGER)
        self.client.force_login(manager)
        now = timezone.now()
        response = self.client.post(
            reverse("campaigns:manager_create"),
            {
                "name": "Winter Bootcamp",
                "campaign_code": "WBOOT26",
                "campaign_type": InternshipCampaign.CampaignType.BOOTCAMP,
                "short_description": "Winter bootcamp.",
                "full_description": "",
                "display_start": (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
                "display_end": (now + timedelta(days=90)).strftime("%Y-%m-%dT%H:%M"),
                "registration_start": (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
                "registration_end": (now + timedelta(days=60)).strftime("%Y-%m-%dT%H:%M"),
            },
        )
        campaign = InternshipCampaign.objects.get(campaign_code="WBOOT26")
        self.assertRedirects(
            response, reverse("campaigns:manager_detail", kwargs={"pk": campaign.pk})
        )
        self.assertFalse(campaign.is_published)
        self.assertEqual(campaign.status, InternshipCampaign.Status.DRAFT)
        self.assertEqual(campaign.created_by, manager)

        publish = self.client.post(
            reverse("campaigns:publish", kwargs={"pk": campaign.pk})
        )
        self.assertEqual(publish.status_code, 302)
        campaign.refresh_from_db()
        self.assertTrue(campaign.is_published)

        pause = self.client.post(
            reverse("campaigns:pause_registration", kwargs={"pk": campaign.pk})
        )
        self.assertEqual(pause.status_code, 302)
        campaign.refresh_from_db()
        self.assertTrue(campaign.registration_paused)

        resume = self.client.post(
            reverse("campaigns:resume_registration", kwargs={"pk": campaign.pk})
        )
        self.assertEqual(resume.status_code, 302)
        campaign.refresh_from_db()
        self.assertFalse(campaign.registration_paused)

    def test_student_cannot_create_campaign(self):
        student = make_user("nostu", UserModel.Role.STUDENT)
        self.client.force_login(student)
        response = self.client.post(
            reverse("campaigns:manager_create"), {"name": "Hack"}
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(InternshipCampaign.objects.filter(name="Hack").exists())


class CampaignActionTests(TestCase):
    def setUp(self):
        self.manager = make_user("actmgr", UserModel.Role.INTERNSHIP_OFFER_MANAGER)
        self.campaign = make_campaign()

    def test_publish_sets_flag_and_audits(self):
        set_campaign_published(
            self.campaign, True, actor=self.manager
        )
        self.campaign.refresh_from_db()
        self.assertTrue(self.campaign.is_published)
        self.assertTrue(
            AuditLog.objects.filter(
                action="CAMPAIGN_PUBLISHED", user=self.manager
            ).exists()
        )

    def test_publish_twice_rejected(self):
        set_campaign_published(self.campaign, True, actor=self.manager)
        with self.assertRaises(ValueError):
            set_campaign_published(self.campaign, True, actor=self.manager)

    def test_cancelled_campaign_cannot_be_published(self):
        self.campaign.is_cancelled = True
        self.campaign.cancellation_reason = "Cancelled by management."
        self.campaign.save()
        with self.assertRaises(ValueError):
            set_campaign_published(self.campaign, True, actor=self.manager)

    def test_unpublish_also_resumes_registration_flag(self):
        set_campaign_published(self.campaign, True, actor=self.manager)
        set_registration_paused(self.campaign, True, actor=self.manager)
        set_campaign_published(self.campaign, False, actor=self.manager)
        self.campaign.refresh_from_db()
        self.assertFalse(self.campaign.is_published)
        self.assertFalse(self.campaign.registration_paused)
        self.assertTrue(
            AuditLog.objects.filter(action="CAMPAIGN_UNPUBLISHED").exists()
        )

    def test_pause_requires_published_campaign(self):
        with self.assertRaises(ValueError):
            set_registration_paused(self.campaign, True, actor=self.manager)

    def test_pause_and_resume_audit(self):
        set_campaign_published(self.campaign, True, actor=self.manager)
        set_registration_paused(self.campaign, True, actor=self.manager)
        set_registration_paused(self.campaign, False, actor=self.manager)
        self.assertTrue(
            AuditLog.objects.filter(action="CAMPAIGN_REGISTRATION_PAUSED").exists()
        )
        self.assertTrue(
            AuditLog.objects.filter(action="CAMPAIGN_REGISTRATION_RESUMED").exists()
        )

    def test_duplicate_creates_draft_copy_with_batches_and_prices(self):
        from pricing.models import BatchPrice

        program = make_program()
        batch = make_batch(self.campaign, program, batch_code="ORIG01")
        BatchPrice.objects.create(
            batch=batch, currency="INR", original_price=1000, base_price=800
        )
        copy = duplicate_campaign(self.campaign, actor=self.manager)

        self.assertNotEqual(copy.pk, self.campaign.pk)
        self.assertTrue(copy.name.endswith("(Copy)"))
        self.assertFalse(copy.is_published)
        self.assertEqual(copy.status, InternshipCampaign.Status.DRAFT)
        self.assertNotEqual(copy.campaign_code, self.campaign.campaign_code)
        copied_batch = copy.batches.get()
        self.assertEqual(copied_batch.program, program)
        self.assertNotEqual(copied_batch.batch_code, batch.batch_code)
        self.assertEqual(copied_batch.prices.get().base_price, batch.prices.get().base_price)
        self.assertTrue(
            AuditLog.objects.filter(action="CAMPAIGN_DUPLICATED").exists()
        )


class BatchManagementTests(TestCase):
    def setUp(self):
        self.manager = make_user("batchmgr", UserModel.Role.INTERNSHIP_OFFER_MANAGER)
        self.campaign = make_campaign(is_published=True)
        self.program = make_program()

    def _payload(self, **overrides):
        now = timezone.now()
        payload = {
            "program": str(self.program.pk),
            "batch_code": "NEWBATCH1",
            "name": "January Batch",
            "description": "",
            "start_date": (now + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M"),
            "end_date": (now + timedelta(days=60)).strftime("%Y-%m-%dT%H:%M"),
            "registration_start": (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
            "registration_end": (now + timedelta(days=4)).strftime("%Y-%m-%dT%H:%M"),
            "maximum_students": 25,
            "status": InternshipBatch.Status.UPCOMING,
        }
        payload.update(overrides)
        return payload

    def test_manager_creates_batch(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("campaigns:batch_create", kwargs={"pk": self.campaign.pk}),
            self._payload(),
        )
        self.assertRedirects(
            response,
            reverse("campaigns:manager_detail", kwargs={"pk": self.campaign.pk}),
        )
        batch = InternshipBatch.objects.get(batch_code="NEWBATCH1")
        self.assertEqual(batch.campaign, self.campaign)
        self.assertEqual(batch.maximum_students, 25)
        self.assertTrue(
            AuditLog.objects.filter(action="BATCH_CREATED").exists()
        )

    def test_invalid_batch_dates_rejected(self):
        self.client.force_login(self.manager)
        now = timezone.now()
        response = self.client.post(
            reverse("campaigns:batch_create", kwargs={"pk": self.campaign.pk}),
            self._payload(
                start_date=(now + timedelta(days=60)).strftime("%Y-%m-%dT%H:%M"),
                end_date=(now + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M"),
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("end_date", response.context["form"].errors)
        self.assertFalse(InternshipBatch.objects.filter(batch_code="NEWBATCH1").exists())

    def test_zero_capacity_rejected_by_database_constraint(self):
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                InternshipBatch.objects.create(
                    campaign=self.campaign,
                    program=self.program,
                    batch_code="ZERO01",
                    name="Zero capacity",
                    start_date=timezone.now() + timedelta(days=5),
                    end_date=timezone.now() + timedelta(days=60),
                    registration_start=timezone.now() - timedelta(days=1),
                    registration_end=timezone.now() + timedelta(days=4),
                    maximum_students=0,
                )
        self.assertFalse(InternshipBatch.objects.filter(batch_code="ZERO01").exists())


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class BannerImageAccessTests(TestCase):
    """Phase 14: banners stream from a dedicated endpoint; drafts are
    not world-readable while public media stays unexposed."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    @staticmethod
    def _png():
        return SimpleUploadedFile(
            "banner.png",
            b"\x89PNG\r\n\x1a\n" + b"\x00" * 64,
            content_type="image/png",
        )

    def setUp(self):
        self.published = make_campaign(
            name="Published Banner",
            campaign_code="PBNR01",
            is_published=True,
            banner_image=self._png(),
        )
        self.draft = make_campaign(
            name="Draft Banner",
            campaign_code="DBNR01",
            banner_image=self._png(),
        )
        self.manager = make_user(
            "campbannermgr", UserModel.Role.INTERNSHIP_OFFER_MANAGER
        )
        self.student_user = make_user(
            "campbannerstu", UserModel.Role.STUDENT
        )

    def test_public_banner_served_anonymously(self):
        url = reverse("campaigns:banner", args=[self.published.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("attachment", response["Content-Disposition"])

    def test_draft_banner_hidden_from_anonymous_and_students(self):
        url = reverse("campaigns:banner", args=[self.draft.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_draft_banner_visible_to_campaign_manager(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("campaigns:banner", args=[self.draft.pk]))
        self.assertEqual(response.status_code, 200)

    def test_banner_without_file_404(self):
        campaign = make_campaign(name="No Banner", campaign_code="NBNR01")
        self.assertEqual(
            self.client.get(reverse("campaigns:banner", args=[campaign.pk])).status_code,
            404,
        )

    def test_public_list_links_banner_endpoint(self):
        response = self.client.get(reverse("campaigns:public_list"))
        self.assertContains(
            response, reverse("campaigns:banner", args=[self.published.pk])
        )
        self.assertNotContains(
            response, reverse("campaigns:banner", args=[self.draft.pk])
        )
