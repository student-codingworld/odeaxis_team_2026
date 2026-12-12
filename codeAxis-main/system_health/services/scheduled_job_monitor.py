"""Scheduled job monitoring backed by observed execution evidence.

CodeAxis has no in-process scheduler: backups and maintenance run through
external cron / systemd timers invoking management commands. This monitor
therefore *observes* existing records (scheduled backup rows, verification
timestamps, retention run times, transfer activity) and never claims a job
is running merely because it is configured. Jobs themselves are never
modified; observations are written to ``ScheduledJobExecution``.
"""
from __future__ import annotations

import time
from datetime import datetime, time as dt_time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Max
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .constants import SCHEDULED_JOBS
from .outcome import CheckOutcome

# Grace period after a due time before a missing run counts as missed.
MISSED_GRACE = timedelta(minutes=30)


def _tz() -> ZoneInfo:
    return ZoneInfo(getattr(settings, "CODEAXIS_BACKUP_TIMEZONE", None) or settings.TIME_ZONE)


def _parse_hhmm(value: str) -> dt_time:
    try:
        hour, minute = (int(part) for part in str(value).split(":")[:2])
        return dt_time(hour=hour, minute=minute)
    except (ValueError, TypeError):
        return dt_time(2, 0)


def _period_daily(now) -> str:
    return now.astimezone(_tz()).date().isoformat()


def _period_of(moment) -> str:
    """ISO week string for an aware datetime."""
    iso = moment.astimezone(_tz()).isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _daily_due_datetime(now):
    local = now.astimezone(_tz())
    due = datetime.combine(local.date(), _parse_hhmm(settings.CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME), tzinfo=_tz())
    return due


def _scheduled_backup_job(name: str, description: str, schedule: str, backup_type: str,
                          period: str, due_at, now,
                          next_delta: timedelta | None = None) -> dict:
    from backup_management.models import BackupRecord

    record = (
        BackupRecord.objects.filter(backup_type=backup_type, schedule_period=period)
        .order_by("-created_at")
        .first()
    )
    job = {
        "name": name,
        "description": description,
        "schedule": schedule,
        "execution_reference": f"{name}:{period}",
        "next_expected_at": None,
        "evidence": "",
        "error_summary": "",
        "started_at": None,
        "finished_at": None,
    }
    if record is not None:
        job["started_at"] = record.started_at.isoformat() if record.started_at else None
        job["finished_at"] = record.completed_at.isoformat() if record.completed_at else None
        if record.creation_status == BackupRecord.CreationStatus.FAILED:
            job["status"] = "FAILED"
            job["evidence"] = f"Scheduled backup {record.backup_id} failed."
            job["error_summary"] = (record.failure_reason or "")[:500]
        elif record.creation_status == BackupRecord.CreationStatus.COMPLETED:
            job["status"] = "SUCCESS"
            job["evidence"] = f"Scheduled backup {record.backup_id} completed."
        else:
            job["status"] = "RUNNING"
            job["evidence"] = (
                f"Scheduled backup {record.backup_id} is {record.get_creation_status_display().lower()}."
            )
        job["next_expected_at"] = _next_expected(due_at, next_delta)
        return job

    if due_at is None or now < due_at + MISSED_GRACE:
        job["status"] = "PENDING"
        job["evidence"] = "Not yet due for this period."
        job["next_expected_at"] = due_at.isoformat() if due_at else None
    else:
        job["status"] = "MISSED"
        job["evidence"] = (
            f"No scheduled backup record exists for period {period} "
            f"after the due time ({due_at.isoformat()})."
        )
        job["error_summary"] = "Scheduled run not observed."
        job["next_expected_at"] = _next_expected(due_at, next_delta)
    return job


def _next_expected(due_at, next_delta: timedelta | None):
    """Return ISO and human-readable next-expected timestamps."""
    if due_at is None:
        return None
    moment = due_at if next_delta is None else due_at + next_delta
    return moment.isoformat()


def _due_weekly(now):
    local = now.astimezone(_tz())
    target_day = int(settings.CODEAXIS_BACKUP_SCHEDULE_WEEKLY_DAY)
    due_day_date = local.date() - timedelta(days=(local.weekday() - target_day) % 7)
    return datetime.combine(due_day_date, _parse_hhmm(settings.CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME), tzinfo=_tz())


def _due_monthly(now):
    local = now.astimezone(_tz())
    target_day = min(int(settings.CODEAXIS_BACKUP_SCHEDULE_MONTHLY_DAY), 28)
    if local.day >= target_day:
        base = local.date().replace(day=target_day)
    else:
        prev_month = (local.date().replace(day=1) - timedelta(days=1))
        base = prev_month.replace(day=min(target_day, prev_month.day))
    return datetime.combine(base, _parse_hhmm(settings.CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME), tzinfo=_tz())


def _queue_worker_job(now) -> dict:
    from backup_management.models import BackupRecord

    recent = BackupRecord.objects.filter(created_at__gte=now - timedelta(minutes=20)).exists()
    stale_queued = BackupRecord.objects.filter(
        creation_status=BackupRecord.CreationStatus.QUEUED,
        created_at__lte=now - timedelta(minutes=30),
    ).order_by("-created_at").first()
    job = {
        "name": "process_pending_backups",
        "description": "Claims queued backup jobs and runs them (external cron, every 15 min).",
        "schedule": "*/15 * * * * (host cron)",
        "execution_reference": f"process_pending_backups:{_period_daily(now)}",
        "next_expected_at": None,
        "error_summary": "",
        "started_at": None,
        "finished_at": None,
    }
    if stale_queued is not None:
        job["status"] = "FAILED"
        job["evidence"] = (
            f"Backup {stale_queued.backup_id} has been queued for over 30 minutes without pickup."
        )
        job["error_summary"] = "Queued job not picked up by the worker."
        return job
    if recent:
        job["status"] = "SUCCESS"
        job["evidence"] = "Queued backup jobs were created/processed in the last 20 minutes."
        return job
    job["status"] = "UNKNOWN"
    job["evidence"] = (
        "No observable activity; the worker only acts when backup work is due or queued."
    )
    return job


def _verify_job(now) -> dict:
    from backup_management.models import BackupRecord

    completed_exists = BackupRecord.objects.filter(
        creation_status=BackupRecord.CreationStatus.COMPLETED
    ).exists()
    last_verified = BackupRecord.objects.aggregate(
        v=Max("last_verified_at")
    )["v"]
    job = {
        "name": "verify_backups",
        "description": "Re-verifies stored backup artifacts (external cron, daily 03:10).",
        "schedule": "10 3 * * * (host cron)",
        "execution_reference": f"verify_backups:{_period_daily(now)}",
        "next_expected_at": None,
        "error_summary": "",
        "started_at": last_verified.isoformat() if last_verified else None,
        "finished_at": last_verified.isoformat() if last_verified else None,
    }
    if not completed_exists:
        job["status"] = "UNKNOWN"
        job["evidence"] = "No completed backups exist to verify."
        return job
    if last_verified and now - last_verified <= timedelta(hours=26):
        job["status"] = "SUCCESS"
        job["evidence"] = f"Artifacts verified at {last_verified.isoformat()}."
        return job
    job["status"] = "MISSED"
    job["evidence"] = "Completed backups exist but none has been verified in the last 26 hours."
    job["error_summary"] = "Verification run not observed."
    return job


def _retention_job(now) -> dict:
    from backup_management.models import BackupRetentionPolicy

    policy = BackupRetentionPolicy.get_solo()
    last_run = policy.last_run_at
    job = {
        "name": "apply_retention",
        "description": "Applies the retention policy to expired backups (external cron, weekly).",
        "schedule": "30 3 * * 0 (host cron)",
        "execution_reference": f"apply_retention:{_period_of(now)}",
        "next_expected_at": None,
        "error_summary": "",
        "started_at": last_run.isoformat() if last_run else None,
        "finished_at": last_run.isoformat() if last_run else None,
    }
    if last_run is None:
        job["status"] = "UNKNOWN"
        job["evidence"] = "Retention has never run (no last_run_at recorded)."
        return job
    if now - last_run <= timedelta(days=8):
        job["status"] = "SUCCESS"
        job["evidence"] = f"Retention last ran at {last_run.isoformat()}."
        return job
    job["status"] = "MISSED"
    job["evidence"] = f"Retention last ran at {last_run.isoformat()} (older than 8 days)."
    job["error_summary"] = "Weekly retention run not observed."
    return job


def _simple_unknown_job(name: str, description: str, schedule: str, now) -> dict:
    return {
        "name": name,
        "description": description,
        "schedule": schedule,
        "status": "UNKNOWN",
        "evidence": "No execution output is recorded for this job; status cannot be observed.",
        "execution_reference": f"{name}:{_period_of(now)}",
        "next_expected_at": None,
        "error_summary": "",
        "started_at": None,
        "finished_at": None,
    }


def _gdrive_worker_job(now) -> dict | None:
    from backup_management.models import BackupDestination, BackupTransfer

    destination = BackupDestination.objects.filter(
        destination_type=BackupDestination.DestinationType.GOOGLE_DRIVE, is_enabled=True
    ).first()
    if destination is None:
        return None
    transfers = BackupTransfer.objects.filter(destination=destination)
    pending = transfers.filter(status=BackupTransfer.TransferStatus.PENDING).count()
    activity = transfers.aggregate(
        a=Max("started_at"), b=Max("completed_at"), c=Max("verified_at")
    )
    latest = max(filter(None, [activity["a"], activity["b"], activity["c"]]), default=None)
    job = {
        "name": "process_google_drive_uploads",
        "description": "Uploads completed backups to Google Drive (external cron, every 15 min).",
        "schedule": "*/15 * * * * (host cron)",
        "execution_reference": f"process_google_drive_uploads:{_period_daily(now)}",
        "next_expected_at": None,
        "error_summary": "",
        "started_at": latest.isoformat() if latest else None,
        "finished_at": latest.isoformat() if latest else None,
    }
    if pending == 0:
        job["status"] = "SUCCESS"
        job["evidence"] = "No uploads pending; nothing for the worker to do."
        return job
    if latest is None or now - latest > timedelta(hours=2):
        job["status"] = "FAILED"
        job["evidence"] = f"{pending} upload(s) pending with no transfer activity for over 2 hours."
        job["error_summary"] = "Pending Google Drive uploads are not progressing."
        return job
    job["status"] = "RUNNING"
    job["evidence"] = f"{pending} upload(s) pending; transfer activity observed recently."
    return job


def _consecutive_failures(job_name: str, current_reference: str) -> int:
    from ..models import ScheduledJobExecution

    rows = list(
        ScheduledJobExecution.objects.filter(
            job_name=job_name,
            execution_status=ScheduledJobExecution.ExecutionStatus.FAILED,
        )
        .exclude(execution_reference=current_reference)
        .order_by("-observed_at")
        .values_list("execution_reference", flat=True)[:10]
    )
    return len(rows)


def collect_jobs(now=None) -> list[dict]:
    """Build the observed state of every known scheduled job."""
    now = now or timezone.now()
    jobs: list[dict] = []

    due_daily = _daily_due_datetime(now)
    jobs.append(
        _scheduled_backup_job(
            "scheduled_backup_daily",
            "Daily database + media backup queued by the backup scheduler.",
            f"Daily at {settings.CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME} (queue worker)",
            "DAILY",
            due_daily.date().isoformat(),
            due_daily,
            now,
            next_delta=timedelta(days=1),
        )
    )
    due_weekly = _due_weekly(now)
    jobs.append(
        _scheduled_backup_job(
            "scheduled_backup_weekly",
            "Weekly backup queued by the backup scheduler.",
            "Weekly (queue worker)",
            "WEEKLY",
            _period_of(due_weekly),
            due_weekly,
            now,
            next_delta=timedelta(days=7),
        )
    )
    due_monthly = _due_monthly(now)
    jobs.append(
        _scheduled_backup_job(
            "scheduled_backup_monthly",
            "Monthly backup queued by the backup scheduler.",
            "Monthly (queue worker)",
            "MONTHLY",
            due_monthly.strftime("%Y-%m"),
            due_monthly,
            now,
        )
    )
    jobs.append(_queue_worker_job(now))
    jobs.append(_verify_job(now))
    jobs.append(_retention_job(now))
    jobs.append(
        _simple_unknown_job(
            "check_backup_health",
            "Weekly backup health report (external cron, Monday 03:20).",
            "20 3 * * 1 (host cron)",
            now,
        )
    )
    jobs.append(
        _simple_unknown_job(
            "synchronize_destinations",
            "Backfills transfer rows for enabled destinations (external cron, daily 03:40).",
            "40 3 * * * (host cron)",
            now,
        )
    )
    gdrive_job = _gdrive_worker_job(now)
    if gdrive_job is not None:
        jobs.append(gdrive_job)

    for job in jobs:
        nxt = job.get("next_expected_at")
        job["next_expected_display"] = (
            _humanize_moment(nxt) if nxt else "—"
        )
    return jobs


def _humanize_moment(value: str) -> str:
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return str(value)
    local = moment.astimezone(_tz())
    return local.strftime("%d %b %Y, %H:%M")


def _persist(jobs: list[dict], now) -> None:
    from ..models import ScheduledJobExecution

    for job in jobs:
        ScheduledJobExecution.objects.update_or_create(
            job_name=job["name"],
            execution_reference=job["execution_reference"],
            defaults={
                "execution_status": job["status"],
                "started_at": _parse_iso(job.get("started_at")),
                "finished_at": _parse_iso(job.get("finished_at")),
                "duration_ms": None,
                "error_summary": job.get("error_summary", "")[:1000],
                "observed_at": now,
            },
        )


def _parse_iso(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def check_scheduled_jobs() -> CheckOutcome:
    started = time.monotonic()
    now = timezone.now()
    try:
        jobs = collect_jobs(now)
        _persist(jobs, now)
    except Exception as exc:  # noqa: BLE001
        return CheckOutcome(
            service_name=SCHEDULED_JOBS,
            status="UNAVAILABLE",
            message=_("Could not observe scheduled jobs: {error}").format(error=str(exc)[:200]),
            metrics={},
            duration_ms=int((time.monotonic() - started) * 1000),
            alert_key="observation",
            alert_title="Scheduled job observation failed",
        )

    failed = [j for j in jobs if j["status"] == "FAILED"]
    missed = [j for j in jobs if j["status"] == "MISSED"]
    running = [j for j in jobs if j["status"] == "RUNNING"]
    for job in jobs:
        job["consecutive_failures"] = _consecutive_failures(
            job["name"], job["execution_reference"]
        )

    metrics = {
        "jobs": jobs,
        "counts": {
            "success": sum(1 for j in jobs if j["status"] == "SUCCESS"),
            "running": len(running),
            "failed": len(failed),
            "pending": sum(1 for j in jobs if j["status"] == "PENDING"),
            "missed": len(missed),
            "unknown": sum(1 for j in jobs if j["status"] == "UNKNOWN"),
        },
        "scheduler": "external (cron / systemd; managed outside Django)",
    }
    duration = int((time.monotonic() - started) * 1000)

    if failed:
        names = ", ".join(j["name"] for j in failed)
        return CheckOutcome(
            service_name=SCHEDULED_JOBS,
            status="CRITICAL",
            message=_("{count} scheduled job(s) failing: {names}").format(
                count=len(failed), names=names
            ),
            metrics=metrics,
            duration_ms=duration,
            alert_key="job_failures",
            alert_title="Scheduled jobs failing",
        )
    if missed:
        names = ", ".join(j["name"] for j in missed)
        return CheckOutcome(
            service_name=SCHEDULED_JOBS,
            status="WARNING",
            message=_("{count} scheduled run(s) missed: {names}").format(
                count=len(missed), names=names
            ),
            metrics=metrics,
            duration_ms=duration,
            alert_key="job_missed",
            alert_title="Scheduled runs missed",
        )

    return CheckOutcome(
        service_name=SCHEDULED_JOBS,
        status="HEALTHY",
        message=_("All observable scheduled jobs are within expectations ({success} healthy, {unknown} unobservable).").format(
            success=metrics["counts"]["success"], unknown=metrics["counts"]["unknown"]
        ),
        metrics=metrics,
        duration_ms=duration,
    )

