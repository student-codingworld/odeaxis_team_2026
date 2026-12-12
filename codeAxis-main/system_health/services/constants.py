"""Shared constants and helpers for the System Health Center."""
from __future__ import annotations

from django.utils.text import slugify

# Monitored service names (stable keys used across results, alerts, config).
DATABASE = "database"
EMAIL = "email"
STORAGE = "storage"
BACKUPS = "backups"
GOOGLE_DRIVE = "google_drive"
SCHEDULED_JOBS = "scheduled_jobs"
BACKGROUND_TASKS = "background_tasks"
PERFORMANCE = "performance"
SECURITY = "security"

SERVICE_NAMES = (
    DATABASE,
    EMAIL,
    STORAGE,
    BACKUPS,
    GOOGLE_DRIVE,
    SCHEDULED_JOBS,
    BACKGROUND_TASKS,
    PERFORMANCE,
    SECURITY,
)

SERVICE_LABELS = {
    DATABASE: "PostgreSQL Database",
    EMAIL: "Email System",
    STORAGE: "Storage",
    BACKUPS: "Backup System",
    GOOGLE_DRIVE: "Google Drive",
    SCHEDULED_JOBS: "Scheduled Jobs",
    BACKGROUND_TASKS: "Background Tasks",
    PERFORMANCE: "Application Performance",
    SECURITY: "Security Monitoring",
}

SERVICE_ICONS = {
    DATABASE: "bi-database",
    EMAIL: "bi-envelope-at",
    STORAGE: "bi-hdd-stack",
    BACKUPS: "bi-database-down",
    GOOGLE_DRIVE: "bi-cloud-arrow-up",
    SCHEDULED_JOBS: "bi-clock-history",
    BACKGROUND_TASKS: "bi-gear",
    PERFORMANCE: "bi-speedometer2",
    SECURITY: "bi-shield-check",
}

# Default check intervals (seconds) per service.
DEFAULT_INTERVALS = {
    DATABASE: 60,
    EMAIL: 300,
    STORAGE: 300,
    BACKUPS: 300,
    GOOGLE_DRIVE: 600,
    SCHEDULED_JOBS: 300,
    BACKGROUND_TASKS: 900,
    PERFORMANCE: 60,
    SECURITY: 300,
}

# Default storage utilisation thresholds (percent).
DEFAULT_STORAGE_THRESHOLDS = {
    "warning": 70,
    "critical": 85,
    "emergency": 95,
}

# Keep this many historical rows per series (pruned after each full run).
RESULT_HISTORY_LIMIT = 500
SNAPSHOT_HISTORY_LIMIT = 300
JOB_HISTORY_LIMIT = 400

# Alert notification cooldown (seconds) between notices for one incident.
ALERT_NOTIFY_COOLDOWN_SECONDS = 6 * 3600

# Explicit backup checksum verification skips files above this size so a
# diagnostic can never pin the worker for minutes on a huge artifact.
MAX_CHECKSUM_VERIFY_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB

# Test-email cooldown (seconds) enforced between "send test email" actions.
TEST_EMAIL_COOLDOWN_SECONDS = 5 * 60

# Cache key used to prevent concurrent duplicate check runs.
CHECK_LOCK_KEY = "system_health:check_running"
CHECK_LOCK_TIMEOUT = 120

# Overall dashboard auto-refresh interval (seconds); 0 disables.
DEFAULT_AUTO_REFRESH_SECONDS = 60


def service_label(name: str) -> str:
    return SERVICE_LABELS.get(name, name.replace("_", " ").title())


def alert_fingerprint(service_name: str, alert_key: str) -> str:
    """Stable dedup key for an incident within a service."""
    return f"{service_name}:{slugify(alert_key or service_name)}"[:200]
