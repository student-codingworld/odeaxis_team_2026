"""File helpers for team announcement uploads.

Uploaded celebration banners are renamed to UUID filenames so original
names (which may contain path traversal sequences) are never trusted or
retained on disk.
"""
import uuid
from pathlib import Path

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_IMAGE_PIXELS = 20_000_000


def announcement_image_upload_to(instance, filename: str) -> str:
    """Store under ``media/team_announcements/`` with a UUID filename."""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ALLOWED_IMAGE_EXTENSIONS:
        suffix = ".jpg"
    return f"team_announcements/{uuid.uuid4().hex}{suffix}"
