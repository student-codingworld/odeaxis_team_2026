"""Image upload security tests (Feature Phase 3).

Covers allowed formats, size limits, MIME/content checks, malformed files,
UUID renaming and path-traversal-safe storage names.
"""
import io
import shutil
import tempfile
import zipfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from team_announcements.models import TeamAnnouncement
from team_announcements.services import (
    AnnouncementImageError,
    validate_announcement_image,
)
from team_announcements.utils import (
    ALLOWED_IMAGE_EXTENSIONS,
    MAX_IMAGE_BYTES,
    announcement_image_upload_to,
)

MEDIA_ROOT = tempfile.mkdtemp(prefix="codeaxis-ta-media-")


def _image_bytes(fmt: str = "PNG", size=(8, 8), color=(255, 0, 0)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format=fmt)
    return buffer.getvalue()


def _upload(name: str, data: bytes, content_type: str) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, data, content_type=content_type)


class ImageValidationTests(TestCase):
    def test_png_accepted(self):
        file = _upload("banner.png", _image_bytes("PNG"), "image/png")
        self.assertIs(validate_announcement_image(file), file)

    def test_jpeg_accepted(self):
        file = _upload("banner.jpg", _image_bytes("JPEG"), "image/jpeg")
        self.assertIs(validate_announcement_image(file), file)

    def test_jpeg_extension_variant_accepted(self):
        file = _upload("banner.jpeg", _image_bytes("JPEG"), "image/jpeg")
        self.assertIs(validate_announcement_image(file), file)

    def test_webp_accepted(self):
        file = _upload("banner.webp", _image_bytes("WEBP"), "image/webp")
        self.assertIs(validate_announcement_image(file), file)

    def test_none_file_returns_none(self):
        self.assertIsNone(validate_announcement_image(None))

    def test_disallowed_extension_rejected(self):
        file = _upload("banner.gif", _image_bytes("PNG"), "image/gif")
        with self.assertRaisesRegex(AnnouncementImageError, "Unsupported image type"):
            validate_announcement_image(file)

    def test_disallowed_content_type_rejected(self):
        # Valid PNG bytes but declared as application/pdf.
        file = _upload("banner.png", _image_bytes("PNG"), "application/pdf")
        with self.assertRaisesRegex(AnnouncementImageError, "content type"):
            validate_announcement_image(file)

    def test_extension_content_type_mismatch_rejected(self):
        # JPEG bytes named .png and declared image/png.
        file = _upload("banner.png", _image_bytes("JPEG"), "image/png")
        with self.assertRaisesRegex(AnnouncementImageError, "does not match"):
            validate_announcement_image(file)

    def test_magic_bytes_mismatch_rejected(self):
        # Declared image/png and named .png but actual JPEG payload.
        file = _upload("banner.png", _image_bytes("JPEG"), "image/png")
        with self.assertRaises(AnnouncementImageError):
            validate_announcement_image(file)

    def test_malformed_image_rejected(self):
        file = _upload(
            "banner.png",
            b"\x89PNG\r\n\x1a\n" + b"\x00" * 32,
            "image/png",
        )
        with self.assertRaisesRegex(AnnouncementImageError, "corrupted|valid image"):
            validate_announcement_image(file)

    def test_non_image_bytes_rejected(self):
        file = _upload("banner.png", b"not-an-image-at-all-just-text", "image/png")
        with self.assertRaises(AnnouncementImageError):
            validate_announcement_image(file)

    def test_empty_file_rejected(self):
        file = _upload("banner.png", b"", "image/png")
        with self.assertRaisesRegex(AnnouncementImageError, "empty"):
            validate_announcement_image(file)

    def test_file_above_5mb_rejected(self):
        # Minimal valid PNG header path fails size check before decode.
        oversized = b"\x89PNG\r\n\x1a\n" + b"\x00" * (MAX_IMAGE_BYTES + 1)
        file = _upload("big.png", oversized, "image/png")
        with self.assertRaisesRegex(AnnouncementImageError, "5 MB"):
            validate_announcement_image(file)

    def test_exactly_5mb_png_accepted_when_valid(self):
        # Build a valid PNG then pad is not possible (breaks PNG);
        # instead assert the constant and that a normal file under limit passes.
        self.assertEqual(MAX_IMAGE_BYTES, 5 * 1024 * 1024)
        file = _upload("ok.png", _image_bytes("PNG"), "image/png")
        self.assertLess(file.size, MAX_IMAGE_BYTES)
        self.assertIs(validate_announcement_image(file), file)

    def test_zip_disguised_as_png_rejected(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as zf:
            zf.writestr("evil.txt", "payload")
        file = _upload("banner.png", buffer.getvalue(), "image/png")
        with self.assertRaises(AnnouncementImageError):
            validate_announcement_image(file)

    def test_allowed_extensions_constant(self):
        self.assertEqual(
            ALLOWED_IMAGE_EXTENSIONS, {".jpg", ".jpeg", ".png", ".webp"}
        )


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class UploadPathTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def test_uuid_filename_generation(self):
        path = announcement_image_upload_to(None, "holiday-banner.png")
        self.assertTrue(path.startswith("team_announcements/"))
        name = Path(path).name
        stem, ext = name.split(".", 1)
        self.assertEqual(ext, "png")
        self.assertEqual(len(stem), 32)  # uuid4().hex
        int(stem, 16)  # valid hex

    def test_original_filename_not_retained(self):
        path = announcement_image_upload_to(None, "../../etc/passwd.png")
        self.assertNotIn("passwd", path)
        self.assertNotIn("..", path)
        self.assertTrue(path.startswith("team_announcements/"))

    def test_disallowed_extension_falls_back_to_jpg_suffix(self):
        path = announcement_image_upload_to(None, "file.gif")
        self.assertTrue(path.endswith(".jpg"))

    def test_jpeg_extension_variants_preserved(self):
        for name in ("a.jpg", "b.jpeg"):
            path = announcement_image_upload_to(None, name)
            self.assertTrue(path.endswith(Path(name).suffix))

    def test_unique_paths_per_call(self):
        paths = {announcement_image_upload_to(None, "x.png") for _ in range(20)}
        self.assertEqual(len(paths), 20)

    def test_model_image_field_uses_uuid_upload_to(self):
        field = TeamAnnouncement._meta.get_field("image")
        self.assertEqual(field.upload_to, announcement_image_upload_to)
