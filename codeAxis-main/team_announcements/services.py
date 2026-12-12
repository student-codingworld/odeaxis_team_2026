"""Team announcement business rules (image security, targeting, lifecycle).

Image uploads are validated server-side on extension, declared content
type, magic bytes and a Pillow decode pass. Filenames are never trusted;
storage always uses a UUID name under ``media/team_announcements/``.

Recipient targeting is resolved at publication/display time from the live
User table so newly created roles and newly eligible authorities are
included without re-saving the announcement.
"""
from __future__ import annotations

import hashlib
import io
from datetime import datetime
from pathlib import Path

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db.models import Q, QuerySet
from django.utils import timezone

from .utils import ALLOWED_IMAGE_EXTENSIONS, MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS

ALLOWED_CONTENT_TYPES = {
    "image/jpeg": {".jpg", ".jpeg"},
    "image/png": {".png"},
    "image/webp": {".webp"},
}

# Magic-byte prefixes used when the client content type is missing or wrong.
_MAGIC_PREFIXES: dict[str, bytes] = {
    "image/jpeg": b"\xff\xd8\xff",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/webp": b"RIFF",
}

_ALLOWED_FORMATS_LABEL = "JPG, JPEG, PNG or WEBP"


class AnnouncementImageError(ValidationError):
    """User-safe image validation failure."""


def _extension_of(filename: str) -> str:
    return Path(filename or "").suffix.lower()


def _sniff_content_type(head: bytes) -> str:
    """Best-effort content type from magic bytes; empty when unknown."""
    for content_type, prefix in _MAGIC_PREFIXES.items():
        if head.startswith(prefix):
            if content_type == "image/webp" and len(head) >= 12 and head[8:12] != b"WEBP":
                continue
            return content_type
    return ""


def validate_announcement_image(file: UploadedFile | None) -> UploadedFile | None:
    """Validate an announcement banner upload.

    Enforces allowed extensions, 5 MB max size, a pixel-count ceiling,
    consistent MIME type, magic-byte sniffing and a full Pillow decode so
    malformed images are rejected before they touch storage. Returns the
    file unchanged when valid; ``None``/empty when no file was provided.
    """
    if file is None:
        return None
    if hasattr(file, "size") and file.size == 0:
        raise AnnouncementImageError("The uploaded image is empty.")

    filename = getattr(file, "name", "") or ""
    extension = _extension_of(filename)
    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise AnnouncementImageError(
            f"Unsupported image type. Allowed types: {_ALLOWED_FORMATS_LABEL}."
        )

    size = getattr(file, "size", None)
    if size is not None and size > MAX_IMAGE_BYTES:
        raise AnnouncementImageError(
            f"Image must be {MAX_IMAGE_BYTES // (1024 * 1024)} MB or smaller."
        )

    declared = (getattr(file, "content_type", "") or "").strip().lower()
    if declared and declared not in ALLOWED_CONTENT_TYPES:
        raise AnnouncementImageError(
            f"File content type '{declared}' is not allowed. "
            f"Upload a {_ALLOWED_FORMATS_LABEL} image."
        )
    if declared and extension not in ALLOWED_CONTENT_TYPES[declared]:
        raise AnnouncementImageError(
            "The file extension does not match the file content type."
        )

    try:
        file.seek(0)
        head = file.read(16)
        file.seek(0)
    except (AttributeError, OSError, ValueError) as exc:
        raise AnnouncementImageError(
            "The uploaded image could not be read."
        ) from exc

    if not head:
        raise AnnouncementImageError("The uploaded image is empty.")

    sniffed = _sniff_content_type(head)
    expected_for_ext = next(
        (
            ct
            for ct, exts in ALLOWED_CONTENT_TYPES.items()
            if extension in exts
        ),
        "",
    )
    if sniffed and expected_for_ext and sniffed != expected_for_ext:
        raise AnnouncementImageError(
            "The file content does not match a valid "
            f"{_ALLOWED_FORMATS_LABEL} image."
        )
    if not sniffed and not declared:
        raise AnnouncementImageError(
            f"Unrecognised image data. Upload a {_ALLOWED_FORMATS_LABEL} image."
        )

    _verify_with_pillow(file, extension)

    try:
        file.seek(0)
    except (AttributeError, OSError, ValueError):
        pass
    return file


def _verify_with_pillow(file: UploadedFile, extension: str) -> None:
    """Decode the full image with Pillow; reject corrupt/malformed files."""
    from PIL import Image, UnidentifiedImageError

    try:
        file.seek(0)
        data = file.read()
        file.seek(0)
    except (AttributeError, OSError, ValueError) as exc:
        raise AnnouncementImageError(
            "The uploaded image could not be read."
        ) from exc

    try:
        with Image.open(io.BytesIO(data)) as img:
            if img.width * img.height > MAX_IMAGE_PIXELS:
                raise AnnouncementImageError(
                    "Image dimensions must not exceed "
                    f"{MAX_IMAGE_PIXELS:,} pixels."
                )
            img.verify()
        # verify() leaves the file in a bad state; reopen for a load pass.
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            fmt = (img.format or "").upper()
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        ValueError,
    ) as exc:
        raise AnnouncementImageError(
            "The file is not a valid image or is corrupted."
        ) from exc

    allowed_formats = {"JPEG": {"JPEG"}, "PNG": {"PNG"}, "WEBP": {"WEBP"}}
    expected = allowed_formats.get(
        "JPEG" if extension in {".jpg", ".jpeg"} else extension.lstrip(".").upper(),
        set(),
    )
    if expected and fmt not in expected:
        raise AnnouncementImageError(
            f"Image format '{fmt}' does not match the {extension} extension."
        )


def dashboard_image_preview(announcement) -> bytes:
    """Return a cached, bounded WebP rendition for dashboard image previews."""
    image = announcement.image
    if not image:
        raise AnnouncementImageError("The announcement has no image.")

    identity = (
        f"{announcement.pk}:{image.name}:"
        f"{announcement.updated_at.isoformat()}"
    )
    cache_key = "team-announcement-preview:" + hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with image.storage.open(image.name, "rb") as source_file:
            with Image.open(source_file) as source:
                if source.width * source.height > MAX_IMAGE_PIXELS:
                    raise AnnouncementImageError(
                        "Image dimensions exceed the supported limit."
                    )
                preview = ImageOps.exif_transpose(source)
                preview.thumbnail((1280, 720), Image.Resampling.LANCZOS)
                if preview.mode not in ("RGB", "RGBA"):
                    preview = preview.convert(
                        "RGBA" if "A" in preview.getbands() else "RGB"
                    )
                output = io.BytesIO()
                preview.save(output, format="WEBP", quality=82, method=4)
    except (
        OSError,
        ValueError,
        UnidentifiedImageError,
        Image.DecompressionBombError,
    ) as exc:
        raise AnnouncementImageError(
            "The announcement image could not be optimized."
        ) from exc

    data = output.getvalue()
    cache.set(cache_key, data, timeout=3600)
    return data


# --- Recipient targeting (resolved at publication/display time) ------------


def ineligible_authority_roles() -> set[str]:
    """Roles that never receive team announcements (live from User.Role)."""
    from accounts.models import User

    return {User.Role.STUDENT, User.Role.AMBASSADOR}


def eligible_role_choices() -> list[tuple[str, str]]:
    """Authority roles available for targeting, read dynamically."""
    from accounts.models import User

    excluded = ineligible_authority_roles()
    return [
        (value, label)
        for value, label in User.Role.choices
        if value not in excluded
    ]


def eligible_authorities() -> QuerySet:
    """Active authority accounts eligible to receive announcements.

    Excludes students, ambassadors and inactive/suspended accounts so
    targeting never delivers to users who cannot open a dashboard.
    """
    from accounts.models import User

    excluded = ineligible_authority_roles()
    return User.objects.filter(
        is_active=True,
        account_status=User.AccountStatus.ACTIVE,
    ).exclude(role__in=excluded)


def resolve_recipients(announcement, at: datetime | None = None) -> QuerySet:
    """Resolve the recipient queryset for an announcement.

    Evaluated against the **live** User table at call time (publication or
    display), not a snapshot from creation time — newly eligible authorities
    and newly added roles are included automatically. Results are distinct;
    overlapping role + individual targeting never duplicates a user.
    """
    from accounts.models import User

    from .models import TeamAnnouncement

    base = eligible_authorities()
    mode = announcement.targeting_mode

    if mode == TeamAnnouncement.TargetingMode.ALL:
        return base

    predicate = Q()
    matched = False

    if mode in (
        TeamAnnouncement.TargetingMode.ROLES,
        TeamAnnouncement.TargetingMode.ROLES_AND_INDIVIDUALS,
    ):
        # Keep only role keys that still exist on the User model.
        valid_roles = [
            role
            for role in (announcement.target_roles or [])
            if role in User.Role.values
        ]
        if valid_roles:
            predicate |= Q(role__in=valid_roles)
            matched = True

    if mode in (
        TeamAnnouncement.TargetingMode.INDIVIDUALS,
        TeamAnnouncement.TargetingMode.ROLES_AND_INDIVIDUALS,
    ):
        individual_ids = list(
            announcement.target_users.values_list("id", flat=True)
        )
        if individual_ids:
            predicate |= Q(pk__in=individual_ids)
            matched = True

    if not matched:
        return base.none()
    return base.filter(predicate).distinct()


def recipient_count(announcement, at: datetime | None = None) -> int:
    """Number of distinct eligible recipients right now."""
    return resolve_recipients(announcement, at=at).count()


def user_is_recipient(user, announcement, at: datetime | None = None) -> bool:
    """True when ``user`` is in the live-resolved recipient set."""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    return resolve_recipients(announcement, at=at).filter(pk=user.pk).exists()


# --- Lifecycle: DRAFT / SCHEDULED / ACTIVE / EXPIRED -----------------------


def calculate_announcement_status(announcement, at: datetime | None = None) -> str:
    """Derive lifecycle status from dates once the announcement is published.

    DRAFT is sticky: only an explicit publish/schedule action leaves it.
    Published announcements transition on read:
    ``start_at`` in the future → SCHEDULED, inside the window → ACTIVE,
    at/after ``expires_at`` → EXPIRED. Timezone-aware via Django settings.
    """
    from .models import TeamAnnouncement

    Status = TeamAnnouncement.Status
    at = at or timezone.now()
    if announcement.status == Status.DRAFT:
        return Status.DRAFT
    if at < announcement.start_at:
        return Status.SCHEDULED
    if at >= announcement.expires_at:
        return Status.EXPIRED
    return Status.ACTIVE


def refresh_announcement_status(announcement, at: datetime | None = None) -> str:
    """Persist the derived status when it changed. Returns the status."""
    from .models import TeamAnnouncement

    status = calculate_announcement_status(announcement, at=at)
    if announcement.status != status:
        TeamAnnouncement.objects.filter(pk=announcement.pk).update(status=status)
        announcement.status = status
    return status


def refresh_all_announcement_statuses(at: datetime | None = None) -> int:
    """Recompute stored statuses for every published announcement.

    Drafts are left untouched. Bulk ``UPDATE`` statements avoid loading
    every row; returns the number of announcements examined (for tests).
    """
    from .models import TeamAnnouncement

    Status = TeamAnnouncement.Status
    at = at or timezone.now()
    published = TeamAnnouncement.objects.exclude(status=Status.DRAFT)

    published.filter(start_at__gt=at).exclude(status=Status.SCHEDULED).update(
        status=Status.SCHEDULED
    )
    published.filter(expires_at__lte=at).exclude(status=Status.EXPIRED).update(
        status=Status.EXPIRED
    )
    published.filter(start_at__lte=at, expires_at__gt=at).exclude(
        status=Status.ACTIVE
    ).update(status=Status.ACTIVE)
    return published.count()


def is_active_at(announcement, at: datetime | None = None) -> bool:
    """True when the announcement is inside its publication window right now."""
    at = at or timezone.now()
    return announcement.start_at <= at < announcement.expires_at


def visible_announcements_for(
    user,
    at: datetime | None = None,
    display_style: str | None = None,
    include_dismissed: bool = True,
):
    """ACTIVE announcements targeted at ``user``, newest/highest priority first.

    Statuses are refreshed on read so scheduled items appear exactly when
    their start time arrives and expired items disappear without a cron job.
    """
    from .models import AnnouncementRecipient, TeamAnnouncement

    Status = TeamAnnouncement.Status
    at = at or timezone.now()
    refresh_all_announcement_statuses(at=at)

    qs = (
        TeamAnnouncement.objects.filter(
            status=Status.ACTIVE,
            start_at__lte=at,
            expires_at__gt=at,
        )
        .order_by("-priority", "-start_at", "-created_at")
    )
    if display_style:
        qs = qs.filter(display_style=display_style)

    if user is None or not getattr(user, "is_authenticated", False):
        return TeamAnnouncement.objects.none()

    matching_ids = [
        ann.pk
        for ann in qs
        if user_is_recipient(user, ann, at=at)
    ]
    result = qs.filter(pk__in=matching_ids)
    if not include_dismissed:
        dismissed = AnnouncementRecipient.objects.filter(
            user=user, dismissed_at__isnull=False
        ).values_list("announcement_id", flat=True)
        result = result.exclude(pk__in=list(dismissed))
    return result


# Per-style caps keep the dashboard payload small and predictable.
DASHBOARD_FEED_LIMITS: dict[str, int] = {
    "POPUP": 1,
    "CARD": 6,
    "BANNER": 3,
}


def dashboard_feed_payload(
    user,
    at: datetime | None = None,
    include_dismissed: bool = False,
) -> dict[str, list]:
    """Group visible announcements by display style for the dashboard feed.

    Called from the async feed endpoint so the dashboard shell renders
    first and is never blocked by announcement queries. Dismissed items
    are excluded by default so a closed announcement does not reappear.
    """
    from .models import TeamAnnouncement

    payload: dict[str, list] = {
        style.value: [] for style in TeamAnnouncement.DisplayStyle
    }
    if user is None or not getattr(user, "is_authenticated", False):
        return payload

    for style, limit in DASHBOARD_FEED_LIMITS.items():
        announcements = visible_announcements_for(
            user,
            at=at,
            display_style=style,
            include_dismissed=include_dismissed,
        )[:limit]
        payload[style] = list(announcements)
    return payload


# --- Dismissal and first-seen tracking -------------------------------------


class AnnouncementDismissError(ValidationError):
    """User-safe dismissal failure (not dismissible, not a recipient, …)."""


def dismiss_announcement(
    user,
    announcement,
    *,
    request=None,
    at: datetime | None = None,
):
    """Record an individual, idempotent dismissal for ``user``.

    Creates or updates ``AnnouncementRecipient.dismissed_at`` only for the
    acting user — never deletes the announcement and never affects other
    recipients. Raises ``AnnouncementDismissError`` when the user is not a
    live recipient or the announcement is not dismissible / not published.
    """
    from .models import AnnouncementRecipient

    if user is None or not getattr(user, "is_authenticated", False):
        raise AnnouncementDismissError("Sign in is required.")
    at = at or timezone.now()
    from .models import TeamAnnouncement

    if calculate_announcement_status(announcement, at=at) != (
        TeamAnnouncement.Status.ACTIVE
    ):
        raise AnnouncementDismissError(
            "This announcement is not currently active."
        )
    if not announcement.is_dismissible:
        raise AnnouncementDismissError(
            "This announcement must be acknowledged and cannot be dismissed."
        )
    if not user_is_recipient(user, announcement, at=at):
        # Do not reveal existence to non-recipients.
        raise AnnouncementDismissError("Announcement not found.")

    state, _created = AnnouncementRecipient.objects.get_or_create(
        announcement=announcement,
        user=user,
        defaults={"first_seen_at": at},
    )
    if state.dismissed_at is not None:
        return state  # already dismissed — idempotent

    state.dismissed_at = at
    if state.first_seen_at is None:
        state.first_seen_at = at
    state.save(update_fields=["dismissed_at", "first_seen_at"])

    from audit.services import log_audit

    log_audit(
        action="ANNOUNCEMENT_DISMISSED",
        request=request,
        user=user,
        entity=announcement,
        description=(
            f"{user.username} dismissed team announcement "
            f"'{announcement.title}'."
        ),
        old_value={"dismissed": False},
        new_value={
            "dismissed": True,
            "dismissed_at": at.isoformat(),
            "display_style": announcement.display_style,
        },
    )
    return state


def mark_announcements_seen(
    user,
    announcements,
    *,
    request=None,
    at: datetime | None = None,
) -> int:
    """Upsert ``first_seen_at`` for announcements returned in the feed.

    Does not create rows for already-dismissed pairs and never overwrites
    ``dismissed_at``. Returns the number of new state rows created.
    """
    from .models import AnnouncementRecipient

    if user is None or not getattr(user, "is_authenticated", False):
        return 0
    at = at or timezone.now()
    announcement_list = list(announcements)
    if not announcement_list:
        return 0

    announcement_ids = [a.pk for a in announcement_list]
    existing = set(
        AnnouncementRecipient.objects.filter(
            user=user,
            announcement_id__in=announcement_ids,
        ).values_list("announcement_id", flat=True)
    )
    to_create = [
        AnnouncementRecipient(
            announcement_id=pk,
            user=user,
            first_seen_at=at,
        )
        for pk in announcement_ids
        if pk not in existing
    ]
    if not to_create:
        return 0
    AnnouncementRecipient.objects.bulk_create(to_create)
    return len(to_create)
