"""Dashboard image optimization and delivery tests."""
import io
import shutil
import tempfile
from datetime import timedelta

from django.contrib import admin as django_admin
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from team_announcements.admin import (
    AnnouncementRecipientAdmin,
    TeamAnnouncementAdmin,
)
from team_announcements.models import AnnouncementRecipient, TeamAnnouncement
from team_announcements.services import dashboard_image_preview

MEDIA_ROOT = tempfile.mkdtemp(prefix="codeaxis-announcement-preview-")
User = get_user_model()


def _png_bytes(size=(2400, 1350)):
    output = io.BytesIO()
    Image.new("RGB", size, (20, 70, 130)).save(output, format="PNG")
    return output.getvalue()


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class DashboardImagePreviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="preview_admin",
            email="preview-admin@example.com",
            password="test-password",
            role=User.Role.ADMINISTRATOR,
        )

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def _announcement_with_image(self):
        now = timezone.now()
        announcement = TeamAnnouncement.objects.create(
            title="Preview image",
            message="An optimized dashboard preview.",
            occasion="Team Update",
            start_at=now - timedelta(minutes=5),
            expires_at=now + timedelta(days=1),
            status=TeamAnnouncement.Status.ACTIVE,
            targeting_mode=TeamAnnouncement.TargetingMode.ALL,
            display_style=TeamAnnouncement.DisplayStyle.CARD,
        )
        announcement.image.save(
            "large-banner.png",
            SimpleUploadedFile(
                "large-banner.png",
                _png_bytes(),
                content_type="image/png",
            ),
            save=True,
        )
        return announcement

    def test_preview_is_downscaled_and_encoded_as_webp(self):
        announcement = self._announcement_with_image()
        original_name = announcement.image.name

        preview_bytes = dashboard_image_preview(announcement)

        with Image.open(io.BytesIO(preview_bytes)) as preview:
            self.assertEqual(preview.format, "WEBP")
            self.assertLessEqual(preview.width, 1280)
            self.assertLessEqual(preview.height, 720)
        announcement.refresh_from_db()
        self.assertEqual(announcement.image.name, original_name)

    def test_dashboard_endpoint_serves_private_webp_preview(self):
        announcement = self._announcement_with_image()
        self.client.force_login(self.user)

        response = self.client.get(
            reverse(
                "team_announcements:image",
                kwargs={"pk": announcement.pk},
            ),
            {"variant": "dashboard"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/webp")
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertIn("preview.webp", response["Content-Disposition"])

    def test_dashboard_image_template_requests_optimized_variant(self):
        announcement = self._announcement_with_image()
        self.client.force_login(self.user)

        response = self.client.get(reverse("team_announcements:dashboard_feed"))

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            f"/announcements/image/{announcement.pk}/?variant=dashboard",
            response.json()["cards"][0],
        )


class AnnouncementAdminPermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superadmin = User.objects.create_user(
            username="preview_super",
            email="preview-super@example.com",
            password="test-password",
            role=User.Role.SUPER_ADMINISTRATOR,
        )
        cls.authority = User.objects.create_user(
            username="preview_authority",
            email="preview-authority@example.com",
            password="test-password",
            role=User.Role.ADMINISTRATOR,
        )

    def test_django_admin_is_read_only_and_limited_to_super_administrator(self):
        request = RequestFactory().get("/admin/")
        announcement_admin = TeamAnnouncementAdmin(
            TeamAnnouncement, django_admin.site
        )
        recipient_admin = AnnouncementRecipientAdmin(
            AnnouncementRecipient,
            django_admin.site,
        )

        request.user = self.superadmin
        for model_admin in (announcement_admin, recipient_admin):
            self.assertTrue(model_admin.has_view_permission(request))
            self.assertFalse(model_admin.has_add_permission(request))
            self.assertFalse(model_admin.has_change_permission(request))
            self.assertFalse(model_admin.has_delete_permission(request))

        request.user = self.authority
        for model_admin in (announcement_admin, recipient_admin):
            self.assertFalse(model_admin.has_module_permission(request))
            self.assertFalse(model_admin.has_view_permission(request))
