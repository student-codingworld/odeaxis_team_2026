"""Compression metadata and helpers.

PostgreSQL custom-format dumps (``pg_dump -Fc``) are already compressed
with zlib internally, so no second compression layer is applied to
database backups (re-compressing would waste CPU for no benefit).
Media archives use ``tar.gz``. Ratios and sizes are recorded on the
BackupRecord for observability.
"""
from __future__ import annotations

from ..models import BackupRecord

DB_COMPRESSION = "pg_dump-custom(zlib)"
MEDIA_COMPRESSION = "tar.gz"


def compression_for(content_kind: str) -> str:
    if content_kind == BackupRecord.ContentKind.DATABASE:
        return DB_COMPRESSION
    if content_kind == BackupRecord.ContentKind.MEDIA:
        return MEDIA_COMPRESSION
    return "none"


def compression_ratio(original: int | None, final: int | None) -> float | None:
    if not original or not final:
        return None
    return round(final / original, 4)
