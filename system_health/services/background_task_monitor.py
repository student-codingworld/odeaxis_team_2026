"""Background task queue monitoring.

CodeAxis does not ship Celery/Redis/Django-Q/Huey. When no queue
framework is installed the service reports Not Configured / Not
Applicable - a queue system is never installed just for monitoring.
"""
from __future__ import annotations

import time

from django.conf import settings
from django.utils.translation import gettext_lazy as _

from .constants import BACKGROUND_TASKS
from .outcome import CheckOutcome

_QUEUE_APPS = ("celery", "django_q", "django_q2", "huey", "rq", "dramatiq")


def queue_framework() -> str | None:
    installed = {label.split(".")[-1] for label in settings.INSTALLED_APPS}
    for candidate in _QUEUE_APPS:
        if candidate in installed:
            return candidate
    if getattr(settings, "CELERY_BROKER_URL", ""):
        return "celery"
    return None


def check_background_tasks() -> CheckOutcome:
    started = time.monotonic()
    framework = queue_framework()
    metrics = {
        "framework": framework,
        "pending": None,
        "running": None,
        "succeeded": None,
        "failed": None,
        "retries": None,
        "queue_backlog": None,
        "stuck_tasks": None,
    }
    duration = int((time.monotonic() - started) * 1000)

    if framework is None:
        return CheckOutcome(
            service_name=BACKGROUND_TASKS,
            status="NOT_CONFIGURED",
            message=_(
                "No background task queue is configured (Not Applicable); "
                "long-running work runs via detached management commands."
            ),
            metrics=metrics,
            duration_ms=duration,
        )

    return CheckOutcome(
        service_name=BACKGROUND_TASKS,
        status="UNKNOWN",
        message=_(
            "Queue framework '{framework}' detected but no metrics collector is available."
        ).format(framework=framework),
        metrics=metrics,
        duration_ms=duration,
    )
