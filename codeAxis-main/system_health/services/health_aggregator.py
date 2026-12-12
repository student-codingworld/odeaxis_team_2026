"""Health check orchestration.

Runs each enabled monitor at most once per configured interval, persists
``HealthCheckResult`` rows, evaluates alert lifecycle, prunes history and
stores an aggregate ``SystemHealthSnapshot``. Dashboard pages read stored
rows only - checks never run during template rendering. A cache lock plus
the freshness gate prevents concurrent duplicate runs.
"""
from __future__ import annotations

import logging
import time

from django.core.cache import cache
from django.db.models import Max
from django.utils import timezone

from .constants import (
    CHECK_LOCK_KEY,
    CHECK_LOCK_TIMEOUT,
    DEFAULT_INTERVALS,
    JOB_HISTORY_LIMIT,
    RESULT_HISTORY_LIMIT,
    SERVICE_LABELS,
    SERVICE_NAMES,
    SNAPSHOT_HISTORY_LIMIT,
)
from ..models import (
    HealthCheckConfiguration,
    HealthCheckResult,
    ScheduledJobExecution,
    SystemHealthSnapshot,
)
from .outcome import CheckOutcome

logger = logging.getLogger(__name__)

# Service name -> monitor callable (imported lazily so a broken optional
# integration can never prevent the rest of the checks from running).
def _registry() -> dict:
    from . import (
        background_task_monitor,
        backup_monitor,
        database_monitor,
        email_monitor,
        google_drive_monitor,
        performance_monitor,
        scheduled_job_monitor,
        security_monitor,
        storage_monitor,
    )

    return {
        "database": database_monitor.check_database,
        "email": email_monitor.check_email,
        "storage": storage_monitor.check_storage,
        "backups": backup_monitor.check_backups,
        "google_drive": google_drive_monitor.check_google_drive,
        "scheduled_jobs": scheduled_job_monitor.check_scheduled_jobs,
        "background_tasks": background_task_monitor.check_background_tasks,
        "performance": performance_monitor.check_performance,
        "security": security_monitor.check_security,
    }


def get_config(service_name: str) -> HealthCheckConfiguration:
    config, _created = HealthCheckConfiguration.objects.get_or_create(
        service_name=service_name,
        defaults={
            "enabled": True,
            "check_interval": DEFAULT_INTERVALS.get(service_name, 300),
        },
    )
    return config


def latest_results() -> dict[str, HealthCheckResult]:
    """Most recent result per service in two queries (no N+1)."""
    ids = (
        HealthCheckResult.objects.values("service_name")
        .annotate(latest=Max("id"))
        .values_list("latest", flat=True)
    )
    results = HealthCheckResult.objects.filter(id__in=list(ids))
    return {row.service_name: row for row in results}


def _is_fresh(result: HealthCheckResult | None, interval_seconds: int) -> bool:
    if result is None:
        return False
    age = (timezone.now() - result.checked_at).total_seconds()
    return age < interval_seconds


def run_check(service_name: str, *, force: bool = False) -> CheckOutcome | None:
    """Run (or reuse) a single service check and persist the result."""
    registry = _registry()
    check = registry.get(service_name)
    if check is None:
        return None

    config = get_config(service_name)
    previous = (
        HealthCheckResult.objects.filter(service_name=service_name)
        .order_by("-checked_at")
        .first()
    )

    if not config.enabled:
        outcome = CheckOutcome(
            service_name=service_name,
            status="NOT_CONFIGURED",
            message="Monitoring for this service is disabled in health configuration.",
            metrics={},
        )
        _persist(outcome)
        return outcome

    if not force and _is_fresh(previous, config.check_interval):
        # Reuse the stored result instead of re-running the check.
        return _outcome_from_result(previous)

    started = time.monotonic()
    try:
        outcome = check()
    except Exception as exc:  # noqa: BLE001 - monitoring must never propagate
        logger.exception("Health check for %s crashed", service_name)
        outcome = CheckOutcome(
            service_name=service_name,
            status="UNAVAILABLE",
            message=f"Health check failed unexpectedly: {str(exc)[:300]}",
            metrics={},
            duration_ms=int((time.monotonic() - started) * 1000),
            alert_key="check_failure",
            alert_title=f"{SERVICE_LABELS.get(service_name, service_name)} check failure",
        )
    if outcome.duration_ms == 0:
        outcome.duration_ms = int((time.monotonic() - started) * 1000)
    try:
        _persist(outcome)
    except Exception:  # noqa: BLE001 - persistence failure must not crash runs
        logger.exception("Could not persist health result for %s", service_name)
    return outcome


def _outcome_from_result(result: HealthCheckResult) -> CheckOutcome:
    return CheckOutcome(
        service_name=result.service_name,
        status=result.status,
        message=result.message,
        metrics=result.metrics or {},
        duration_ms=result.duration_ms,
    )


def _persist(outcome: CheckOutcome) -> HealthCheckResult:
    return HealthCheckResult.objects.create(
        service_name=outcome.service_name,
        status=outcome.status,
        message=outcome.message[:4000],
        metrics=outcome.metrics or {},
        duration_ms=max(0, int(outcome.duration_ms)),
        checked_at=timezone.now(),
    )


def run_all_checks(
    *, force: bool = False, services: list[str] | None = None
) -> tuple[SystemHealthSnapshot | None, bool]:
    """Run all (or selected) enabled checks and store a fresh snapshot.

    Returns ``(snapshot, ran)`` where ``ran`` is False when another run
    held the lock. Freshness still applies unless ``force`` is set.
    """
    acquired = cache.add(
        CHECK_LOCK_KEY, timezone.now().isoformat(), CHECK_LOCK_TIMEOUT
    )
    if not acquired:
        # Another run is in progress - never execute checks concurrently.
        return SystemHealthSnapshot.objects.first(), False

    try:
        from . import alerting

        names = [n for n in (services or SERVICE_NAMES) if n in _registry()]
        outcomes: list[CheckOutcome] = []
        for name in names:
            outcome = run_check(name, force=force)
            if outcome is not None:
                outcomes.append(outcome)

        for outcome in outcomes:
            try:
                alerting.evaluate_outcome(outcome)
            except Exception:  # noqa: BLE001
                logger.exception("Alert evaluation failed for %s", outcome.service_name)

        # Alerts for services whose stored (reused) result is unhealthy but
        # whose check was skipped by freshness are handled by re-evaluating
        # only freshly run outcomes - stored alerts remain open until a
        # healthy outcome resolves them.

        snapshot = _build_snapshot(outcomes, names)
        _prune_history()
        return snapshot, True
    finally:
        cache.delete(CHECK_LOCK_KEY)


def _build_snapshot(
    outcomes: list[CheckOutcome], requested: list[str]
) -> SystemHealthSnapshot:
    latest = latest_results()
    counts = {
        "HEALTHY": 0,
        "WARNING": 0,
        "CRITICAL": 0,
        "UNAVAILABLE": 0,
        "UNKNOWN": 0,
        "NOT_CONFIGURED": 0,
    }
    per_service = {}
    for name in requested:
        result = latest.get(name)
        status = result.status if result else "UNKNOWN"
        counts[status] = counts.get(status, 0) + 1
        per_service[name] = {
            "status": status,
            "message": (result.message[:300] if result else "No check result yet."),
            "checked_at": result.checked_at.isoformat() if result else None,
        }

    attention = counts["CRITICAL"] + counts["UNAVAILABLE"]
    if attention:
        overall = SystemHealthSnapshot.OverallStatus.CRITICAL
    elif counts["WARNING"]:
        overall = SystemHealthSnapshot.OverallStatus.WARNING
    elif counts["UNKNOWN"] and not counts["HEALTHY"]:
        overall = SystemHealthSnapshot.OverallStatus.UNKNOWN
    else:
        overall = SystemHealthSnapshot.OverallStatus.HEALTHY

    from ..models import SystemAlert

    open_alerts = SystemAlert.objects.filter(
        status__in=[
            SystemAlert.Status.DETECTED,
            SystemAlert.Status.ACTIVE,
            SystemAlert.Status.ACKNOWLEDGED,
        ]
    ).count()

    return SystemHealthSnapshot.objects.create(
        overall_status=overall,
        healthy_services=counts["HEALTHY"],
        warning_services=counts["WARNING"],
        critical_services=counts["CRITICAL"],
        unavailable_services=counts["UNAVAILABLE"],
        unknown_services=counts["UNKNOWN"],
        not_configured_services=counts["NOT_CONFIGURED"],
        metrics={
            "services": per_service,
            "open_alerts": open_alerts,
            "monitored_services": len(requested),
        },
        created_at=timezone.now(),
    )


def _prune_history() -> None:
    """Keep history tables bounded (cheap id-based deletes)."""
    _prune_model(
        HealthCheckResult, RESULT_HISTORY_LIMIT,
        order_field="-checked_at", per_service=True,
    )
    _prune_model(SystemHealthSnapshot, SNAPSHOT_HISTORY_LIMIT, order_field="-created_at")
    _prune_model(ScheduledJobExecution, JOB_HISTORY_LIMIT, order_field="-observed_at")


def _prune_model(model, limit: int, *, order_field: str, per_service: bool = False) -> None:
    if per_service:
        for service_name in SERVICE_NAMES:
            ids = list(
                model.objects.filter(service_name=service_name)
                .order_by(order_field)
                .values_list("id", flat=True)[limit:]
            )
            if ids:
                model.objects.filter(id__in=ids).delete()
        return
    ids = list(model.objects.order_by(order_field).values_list("id", flat=True)[limit:])
    if ids:
        model.objects.filter(id__in=ids).delete()


def health_counts() -> dict:
    """Aggregate counts for the overview from stored results only."""
    latest = latest_results()
    counts = {
        "monitored": len(SERVICE_NAMES),
        "HEALTHY": 0,
        "WARNING": 0,
        "CRITICAL": 0,
        "UNAVAILABLE": 0,
        "UNKNOWN": 0,
        "NOT_CONFIGURED": 0,
        "missing": 0,
    }
    for name in SERVICE_NAMES:
        result = latest.get(name)
        if result is None:
            counts["missing"] += 1
        else:
            counts[result.status] = counts.get(result.status, 0) + 1
    return counts
