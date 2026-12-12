"""Dashboard and page rendering tests with real data (no fakes)."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from campaigns.tests import make_user

from backup_management.models import (
    BackupAlert,
    BackupDestination,
    BackupRecord,
    BackupRetentionPolicy,
    BackupTransfer,
)
from backup_management.services import destination_service

from .test_models import make_destination, make_record


class DashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superadmin = make_user("db_super", User.Role.SUPER_ADMINISTRATOR)
        cls.student = make_user("db_stu", User.Role.STUDENT)

    def setUp(self):
        BackupRecord.objects.all().delete()
        BackupDestination.objects.all().delete()
        BackupAlert.objects.all().delete()

    def test_dashboard_renders_for_super_admin(self):
        make_record(backup_id="BKP-DB-1")
        self.client.force_login(self.superadmin)
        response = self.client.get(reverse("backup_management:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "BKP-DB-1")

    def test_dashboard_shows_destination_health(self):
        destination_service.register_destination(name="Dash Dest")
        self.client.force_login(self.superadmin)
        response = self.client.get(reverse("backup_management:dashboard"))
        self.assertEqual(response.status_code, 200)
        # Fleet health card reflects the registered destination.
        self.assertContains(response, "1 enabled destination")
        self.assertContains(response, "0/1 online")

    def test_dashboard_shows_open_alerts(self):
        BackupAlert.objects.create(
            alert_type=BackupAlert.AlertType.BACKUP_FAILED,
            message="Nightly job failed",
            dedup_key="db-fail-1",
        )
        self.client.force_login(self.superadmin)
        response = self.client.get(reverse("backup_management:dashboard"))
        self.assertContains(response, "Nightly job failed")

    def test_dashboard_blocked_for_student(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("backup_management:dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_dashboard_anonymous_redirects(self):
        response = self.client.get(reverse("backup_management:dashboard"))
        self.assertEqual(response.status_code, 302)


class HistoryAndDetailsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superadmin = make_user("hs_super", User.Role.SUPER_ADMINISTRATOR)

    def setUp(self):
        BackupRecord.objects.all().delete()

    def test_history_lists_records_newest_first(self):
        old = make_record(backup_id="BKP-H-OLD")
        BackupRecord.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(days=2),
        )
        make_record(backup_id="BKP-H-NEW")
        self.client.force_login(self.superadmin)
        response = self.client.get(reverse("backup_management:backup_history"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertLess(content.index("BKP-H-NEW"), content.index("BKP-H-OLD"))

    def test_history_search_filters(self):
        make_record(backup_id="BKP-SEARCH-ME")
        make_record(backup_id="BKP-OTHER-ONE")
        self.client.force_login(self.superadmin)
        response = self.client.get(
            reverse("backup_management:backup_history"), {"q": "SEARCH-ME"},
        )
        self.assertContains(response, "BKP-SEARCH-ME")
        self.assertNotContains(response, "BKP-OTHER-ONE")

    def test_details_page_shows_transfer_status(self):
        record = make_record()
        destination = make_destination("HD Dest")
        BackupTransfer.objects.create(
            backup=record, destination=destination,
            status=BackupTransfer.TransferStatus.VERIFIED,
            checksum_match=True, verified_at=timezone.now(),
        )
        self.client.force_login(self.superadmin)
        response = self.client.get(
            reverse("backup_management:backup_details", kwargs={"pk": record.pk}),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "HD Dest")
        self.assertContains(response, "Verified")


class RetentionPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superadmin = make_user("rp_super", User.Role.SUPER_ADMINISTRATOR)

    def test_retention_page_renders_policy(self):
        self.client.force_login(self.superadmin)
        response = self.client.get(reverse("backup_management:retention_settings"))
        self.assertEqual(response.status_code, 200)
        policy = BackupRetentionPolicy.get_solo()
        self.assertContains(response, str(policy.daily_retention_days))

    def test_retention_post_updates_policy(self):
        self.client.force_login(self.superadmin)
        response = self.client.post(
            reverse("backup_management:retention_settings"),
            {
                "daily_retention_days": 14,
                "weekly_retention_weeks": 8,
                "monthly_retention_months": 6,
                "execution_schedule_time": "03:00",
                "is_enabled": "on",
                "confirm": "1",
            },
        )
        self.assertEqual(response.status_code, 302)
        policy = BackupRetentionPolicy.get_solo()
        self.assertEqual(policy.daily_retention_days, 14)
        self.assertEqual(policy.weekly_retention_weeks, 8)


class AlertsAndProtectedPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superadmin = make_user("ap_super", User.Role.SUPER_ADMINISTRATOR)

    def test_alerts_page_lists_and_resolves(self):
        alert = BackupAlert.objects.create(
            alert_type=BackupAlert.AlertType.TRANSFER_FAILED,
            message="Copy to DR failed",
            dedup_key="ap-1",
        )
        self.client.force_login(self.superadmin)
        response = self.client.get(reverse("backup_management:alerts_list"))
        self.assertContains(response, "Copy to DR failed")
        response = self.client.post(
            reverse("backup_management:alert_resolve", kwargs={"pk": alert.pk}),
        )
        self.assertEqual(response.status_code, 302)
        alert.refresh_from_db()
        self.assertTrue(alert.is_resolved)

    def test_protected_page_lists_protected_only(self):
        protected = make_record(backup_id="BKP-PROT")
        protected.mark_protected(reason="hold")
        make_record(backup_id="BKP-FREE")
        self.client.force_login(self.superadmin)
        response = self.client.get(reverse("backup_management:protected_backups"))
        self.assertContains(response, "BKP-PROT")
        self.assertNotContains(response, "BKP-FREE")


class BackupNowFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superadmin = make_user("bn_super", User.Role.SUPER_ADMINISTRATOR)

    def test_backup_now_queues_and_redirects(self):
        self.client.force_login(self.superadmin)
        with patch(
            "backup_management.views.backup_service.spawn_detached_job",
            return_value=True,
        ):
            response = self.client.post(
                reverse("backup_management:backup_now"), {"kind": "DATABASE"},
            )
        self.assertEqual(response.status_code, 302)
        record = BackupRecord.objects.get(backup_type=BackupRecord.BackupType.MANUAL)
        self.assertEqual(record.creation_status, BackupRecord.CreationStatus.QUEUED)
        self.assertIn(str(record.pk), response["Location"])

    def test_backup_now_media_kind(self):
        self.client.force_login(self.superadmin)
        with patch(
            "backup_management.views.backup_service.spawn_detached_job",
            return_value=True,
        ):
            response = self.client.post(
                reverse("backup_management:backup_now"), {"kind": "MEDIA"},
            )
        self.assertEqual(response.status_code, 302)
        record = BackupRecord.objects.filter(
            content_kind=BackupRecord.ContentKind.MEDIA,
        ).first()
        self.assertIsNotNone(record)

    def test_unprotect_view(self):
        record = make_record(backup_id="BKP-UP")
        record.mark_protected(reason="x")
        self.client.force_login(self.superadmin)
        response = self.client.post(
            reverse("backup_management:unprotect_backup", kwargs={"pk": record.pk}),
        )
        self.assertEqual(response.status_code, 302)
        record.refresh_from_db()
        self.assertFalse(record.is_protected)
