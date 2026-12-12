"""Filesystem and logical storage monitoring.

Filesystem capacity uses cheap ``shutil.disk_usage`` calls. Logical media
size requires a directory walk, so it is recomputed at most once per hour
and reused from the previous stored result otherwise. Nothing is ever
deleted or cleaned automatically and no file contents are exposed.
"""
from __future__ import annotations

import os
import shutil
import time
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .constants import DEFAULT_STORAGE_THRESHOLDS, STORAGE
from .outcome import CheckOutcome

# Reuse the logical-size calculation at most this often (seconds).
LOGICAL_SIZE_MAX_AGE = 3600


def _paths() -> dict[str, Path]:
    return {
        "application": Path(settings.BASE_DIR),
        "media": Path(settings.MEDIA_ROOT),
        "backups": Path(settings.CODEAXIS_BACKUP_STORAGE_PATH),
        "backup_staging": Path(settings.BACKUP_STAGING_DIR),
        "logs": Path(settings.BASE_DIR) / "var" / "log",
    }


def _disk_entry(path: Path) -> dict:
    exists = path.exists()
    if not exists:
        return {"path": str(path), "exists": False}
    try:
        usage = shutil.disk_usage(path)
    except OSError as exc:
        return {"path": str(path), "exists": True, "error": str(exc)[:200]}
    pct = round(usage.used / usage.total * 100, 1) if usage.total else 0.0
    return {
        "path": str(path),
        "exists": True,
        "total_bytes": usage.total,
        "used_bytes": usage.used,
        "free_bytes": usage.free,
        "used_pct": pct,
    }


def _tree_size(path: Path, *, max_entries: int = 200_000) -> tuple[int | None, int | None]:
    """Total size/file count of a directory tree. Returns (bytes, files)."""
    if not path.exists():
        return None, None
    total = 0
    count = 0
    try:
        for root, _dirs, files in os.walk(path):
            for name in files:
                try:
                    total += os.stat(os.path.join(root, name)).st_size
                    count += 1
                except OSError:
                    continue
                if count >= max_entries:
                    return total, count
    except OSError:
        return None, None
    return total, count


def _previous_logical_snapshot() -> dict:
    from ..models import HealthCheckResult

    prev = (
        HealthCheckResult.objects.filter(service_name=STORAGE)
        .order_by("-checked_at")
        .values("metrics", "checked_at")
        .first()
    )
    if not prev:
        return {}
    metrics = prev.get("metrics") or {}
    checked_at = prev.get("checked_at")
    if not checked_at:
        return {}
    age = (timezone.now() - checked_at).total_seconds()
    if age > LOGICAL_SIZE_MAX_AGE:
        return {}
    return metrics


def _logical_sizes(previous: dict) -> dict:
    cached = previous.get("logical") or {}
    cached_at = previous.get("logical_computed_at")
    fresh = False
    if cached_at:
        try:
            computed = datetime.fromisoformat(cached_at)
            fresh = (timezone.now() - computed).total_seconds() <= LOGICAL_SIZE_MAX_AGE
        except (TypeError, ValueError):
            fresh = False
    if fresh and cached:
        return {**cached, "cached": True}

    media_bytes, media_files = _tree_size(Path(settings.MEDIA_ROOT))
    backup_bytes, backup_files = _tree_size(
        Path(settings.CODEAXIS_BACKUP_STORAGE_PATH)
    )
    return {
        "media_bytes": media_bytes,
        "media_files": media_files,
        "backup_bytes": backup_bytes,
        "backup_files": backup_files,
        "cached": False,
        "computed_at": timezone.now().isoformat(),
    }


def _thresholds(previous: dict) -> dict:
    thresholds = dict(DEFAULT_STORAGE_THRESHOLDS)
    configured = (previous.get("thresholds") if previous else None) or {}
    for key in ("warning", "critical", "emergency"):
        if key in configured:
            thresholds[key] = configured[key]
    return thresholds


def check_storage(*, force_logical: bool = False) -> CheckOutcome:
    started = time.monotonic()
    previous = {} if force_logical else _previous_logical_snapshot()
    paths = {name: _disk_entry(path) for name, path in _paths().items()}

    primary = paths.get("application", {})
    if not primary.get("exists"):
        return CheckOutcome(
            service_name=STORAGE,
            status="UNAVAILABLE",
            message=_("Application storage path is missing: {path}").format(
                path=primary.get("path", "")
            ),
            metrics={"paths": paths},
            duration_ms=int((time.monotonic() - started) * 1000),
            alert_key="disk_usage",
            alert_title="Application storage path missing",
        )

    logical = (
        {**(previous.get("logical") or {}), "cached": True}
        if previous.get("logical") and not force_logical
        else _logical_sizes(previous)
    )
    thresholds = _thresholds(previous)
    used_pct = primary.get("used_pct", 0.0)

    metrics = {
        "paths": paths,
        "logical": logical,
        "thresholds": thresholds,
        "primary_used_pct": used_pct,
        "logical_computed_at": logical.get("computed_at"),
        "thresholds_source": "configuration" if previous.get("thresholds") else "default",
    }

    duration = int((time.monotonic() - started) * 1000)

    if used_pct >= thresholds["emergency"]:
        return CheckOutcome(
            service_name=STORAGE,
            status="CRITICAL",
            message=_(
                "Storage emergency: {pct}% of the application volume is in use."
            ).format(pct=used_pct),
            metrics=metrics,
            duration_ms=duration,
            alert_key="disk_usage",
            alert_title="Storage emergency",
            alert_severity="EMERGENCY",
        )
    if used_pct >= thresholds["critical"]:
        return CheckOutcome(
            service_name=STORAGE,
            status="CRITICAL",
            message=_(
                "Storage critical: {pct}% of the application volume is in use."
            ).format(pct=used_pct),
            metrics=metrics,
            duration_ms=duration,
            alert_key="disk_usage",
            alert_title="Storage usage critical",
        )
    if used_pct >= thresholds["warning"]:
        return CheckOutcome(
            service_name=STORAGE,
            status="WARNING",
            message=_(
                "Storage warning: {pct}% of the application volume is in use."
            ).format(pct=used_pct),
            metrics=metrics,
            duration_ms=duration,
            alert_key="disk_usage",
            alert_title="Storage usage elevated",
        )

    return CheckOutcome(
        service_name=STORAGE,
        status="HEALTHY",
        message=_("Storage healthy: {pct}% of the application volume in use.").format(
            pct=used_pct
        ),
        metrics=metrics,
        duration_ms=duration,
    )
