"""Scheduled backup creation (daily / weekly / monthly).

Runs via management command under systemd timer/cron (no Celery). Each
schedule is idempotent per period: a unique constraint on
(backup_type, content_kind, schedule_period) makes duplicate scheduled
backups for the same period impossible.
"""
from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from zoneinfo import ZoneInfo

from audit.services import log_audit

from ..models import BackupRecord
from .backup_service import queue_backup
from .locking_service import LockUnavailable, job_lock

LOCK_NAME = "backup-schedule"


def _local_now():
    tz = ZoneInfo(settings.CODEAXIS_BACKUP_TIMEZONE)
    return timezone.now().astimezone(tz)


def daily_period(now) -> str:
    return now.strftime("%Y-%m-%d")


def weekly_period(now) -> str:
    iso = now.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def monthly_period(now) -> str:
    return now.strftime("%Y-%m")


def due_backup_types(now=None) -> list[tuple[str, str]]:
    """Return ``[(backup_type, schedule_period), ...]`` due right now.

    Daily is due once per local day. Weekly is due on the configured
    weekday (0=Monday). Monthly is due on the configured day of month
    (clamped to the last day of short months).
    """
    now = now or _local_now()
    due: list[tuple[str, str]] = []

    day = daily_period(now)
    if not _exists(BackupRecord.BackupType.DAILY, day):
        due.append((BackupRecord.BackupType.DAILY, day))

    weekday = settings.CODEAXIS_BACKUP_SCHEDULE_WEEKLY_DAY
    if now.weekday() == weekday:
        period = weekly_period(now)
        if not _exists(BackupRecord.BackupType.WEEKLY, period):
            due.append((BackupRecord.BackupType.WEEKLY, period))

    monthly_day = settings.CODEAXIS_BACKUP_SCHEDULE_MONTHLY_DAY
    last_day = (
        (now.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    ).day
    if now.day == min(monthly_day, last_day):
        period = monthly_period(now)
        if not _exists(BackupRecord.BackupType.MONTHLY, period):
            due.append((BackupRecord.BackupType.MONTHLY, period))

    return due


def _exists(backup_type: str, period: str) -> bool:
    return BackupRecord.objects.filter(
        backup_type=backup_type,
        schedule_period=period,
        creation_status__in=[
            BackupRecord.CreationStatus.QUEUED,
            BackupRecord.CreationStatus.RUNNING,
            BackupRecord.CreationStatus.COMPLETED,
        ],
    ).exists()


def create_due_scheduled_backups(*, now=None) -> list[BackupRecord]:
    """Queue any due scheduled backups. Idempotent and lock-protected."""
    try:
        lock = job_lock(LOCK_NAME, ttl_seconds=300)
    except LockUnavailable:
        return []
    with lock:
        created: list[BackupRecord] = []
        for backup_type, period in due_backup_types(now):
            record = queue_backup(
                backup_type,
                BackupRecord.ContentKind.DATABASE,
                schedule_period=period,
                metadata={"scheduled": True, "timezone": settings.CODEAXIS_BACKUP_TIMEZONE},
            )
            created.append(record)
            log_audit(
                action="SCHEDULED_BACKUP_QUEUED",
                entity=record,
                description=(
                    f"Scheduled {backup_type} backup queued for period {period}."
                ),
                new_value={"backup_type": backup_type, "period": period},
            )
        return created


def next_scheduled_run(now=None) -> dict:
    """Human-readable next-run info for the dashboard (no side effects)."""
    now = now or _local_now()
    daily_time = settings.CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME
    hour, minute = (int(p) for p in daily_time.split(":", 1))
    from datetime import datetime

    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    return {
        "daily": candidate.isoformat(),
        "weekly_weekday": settings.CODEAXIS_BACKUP_SCHEDULE_WEEKLY_DAY,
        "monthly_day": settings.CODEAXIS_BACKUP_SCHEDULE_MONTHLY_DAY,
        "timezone": settings.CODEAXIS_BACKUP_TIMEZONE,
        "daily_time": daily_time,
    }
