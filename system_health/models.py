"""System Health Center persistence.

The dashboard renders *stored* health snapshots and results only -
infrastructure checks never run during template rendering. All timestamps
are timezone-aware and no credential material is ever stored here.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone


class HealthCheckResult(models.Model):
    """One executed (or reused) health check for a single service."""

    class Status(models.TextChoices):
        HEALTHY = "HEALTHY", "Healthy"
        WARNING = "WARNING", "Warning"
        CRITICAL = "CRITICAL", "Critical"
        UNAVAILABLE = "UNAVAILABLE", "Unavailable"
        UNKNOWN = "UNKNOWN", "Unknown"
        NOT_CONFIGURED = "NOT_CONFIGURED", "Not Configured"

    service_name = models.CharField(max_length=64, db_index=True)
    status = models.CharField(max_length=24, choices=Status.choices, db_index=True)
    message = models.TextField(blank=True)
    metrics = models.JSONField(default=dict, blank=True)
    checked_at = models.DateTimeField(default=timezone.now, db_index=True)
    duration_ms = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-checked_at"]
        indexes = [
            models.Index(fields=["service_name", "-checked_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.service_name}: {self.status} @ {self.checked_at:%Y-%m-%d %H:%M:%S}"


class SystemHealthSnapshot(models.Model):
    """Aggregated roll-up of every monitored service at one point in time."""

    class OverallStatus(models.TextChoices):
        HEALTHY = "HEALTHY", "Healthy"
        WARNING = "WARNING", "Warning"
        CRITICAL = "CRITICAL", "Critical"
        UNKNOWN = "UNKNOWN", "Unknown"

    overall_status = models.CharField(
        max_length=24, choices=OverallStatus.choices, default=OverallStatus.UNKNOWN
    )
    healthy_services = models.PositiveIntegerField(default=0)
    warning_services = models.PositiveIntegerField(default=0)
    critical_services = models.PositiveIntegerField(default=0)
    unavailable_services = models.PositiveIntegerField(default=0)
    unknown_services = models.PositiveIntegerField(default=0)
    not_configured_services = models.PositiveIntegerField(default=0)
    metrics = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["-created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.overall_status} @ {self.created_at:%Y-%m-%d %H:%M:%S}"


class SystemAlert(models.Model):
    """Incident raised by a failing health check, deduplicated by fingerprint."""

    class Severity(models.TextChoices):
        INFORMATIONAL = "INFORMATIONAL", "Informational"
        WARNING = "WARNING", "Warning"
        CRITICAL = "CRITICAL", "Critical"
        EMERGENCY = "EMERGENCY", "Emergency"

    class Status(models.TextChoices):
        DETECTED = "DETECTED", "Detected"
        ACTIVE = "ACTIVE", "Active"
        ACKNOWLEDGED = "ACKNOWLEDGED", "Acknowledged"
        RESOLVED = "RESOLVED", "Resolved"

    fingerprint = models.CharField(max_length=200, db_index=True)
    service_name = models.CharField(max_length=64, db_index=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    severity = models.CharField(max_length=24, choices=Severity.choices, db_index=True)
    status = models.CharField(
        max_length=24, choices=Status.choices, default=Status.DETECTED, db_index=True
    )
    occurrence_count = models.PositiveIntegerField(default=1)
    first_detected_at = models.DateTimeField(default=timezone.now)
    last_detected_at = models.DateTimeField(default=timezone.now)
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="system_health_alerts_acknowledged",
    )
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_details = models.TextField(blank=True)
    last_notified_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-last_detected_at"]
        indexes = [
            models.Index(fields=["fingerprint", "status"]),
            models.Index(fields=["status", "-last_detected_at"]),
        ]

    def __str__(self) -> str:
        return f"[{self.severity}] {self.title} ({self.status})"

    @property
    def is_open(self) -> bool:
        return self.status in (
            self.Status.DETECTED,
            self.Status.ACTIVE,
            self.Status.ACKNOWLEDGED,
        )


class HealthCheckConfiguration(models.Model):
    """Per-service monitoring configuration (interval, thresholds, alerts)."""

    service_name = models.CharField(max_length=64, unique=True)
    enabled = models.BooleanField(default=True)
    check_interval = models.PositiveIntegerField(
        default=300,
        help_text="Seconds between automatic re-checks of this service.",
    )
    warning_thresholds = models.JSONField(default=dict, blank=True)
    critical_thresholds = models.JSONField(default=dict, blank=True)
    notification_enabled = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["service_name"]

    def __str__(self) -> str:
        return self.service_name


class ScheduledJobExecution(models.Model):
    """Observed execution state of an externally scheduled job.

    Rows are written by the health checker from evidence found in existing
    records - jobs themselves are never modified.
    """

    class ExecutionStatus(models.TextChoices):
        SUCCESS = "SUCCESS", "Success"
        RUNNING = "RUNNING", "Running"
        FAILED = "FAILED", "Failed"
        PENDING = "PENDING", "Pending"
        MISSED = "MISSED", "Missed"
        UNKNOWN = "UNKNOWN", "Unknown"

    job_name = models.CharField(max_length=100, db_index=True)
    execution_status = models.CharField(
        max_length=24, choices=ExecutionStatus.choices, db_index=True
    )
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    duration_ms = models.PositiveIntegerField(null=True, blank=True)
    error_summary = models.TextField(blank=True)
    execution_reference = models.CharField(max_length=120, db_index=True)
    observed_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-observed_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["job_name", "execution_reference"],
                name="sh_unique_job_observation",
            ),
        ]
        indexes = [
            models.Index(fields=["job_name", "-observed_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.job_name}: {self.execution_status} ({self.execution_reference})"


class DiagnosticExecution(models.Model):
    """History of on-demand diagnostic actions run by the super administrator."""

    class Status(models.TextChoices):
        RUNNING = "RUNNING", "Running"
        SUCCESS = "SUCCESS", "Success"
        FAILED = "FAILED", "Failed"

    diagnostic_name = models.CharField(max_length=100, db_index=True)
    initiated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="system_health_diagnostics",
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.RUNNING
    )
    started_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)
    result_summary = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-started_at"]
        indexes = [
            models.Index(fields=["diagnostic_name", "-started_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.diagnostic_name}: {self.status} @ {self.started_at:%Y-%m-%d %H:%M:%S}"
