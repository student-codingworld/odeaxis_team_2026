"""Backup & Recovery Management models.

State model (independent concerns are never merged into one status field):

- ``BackupRecord.creation_status``  - generation lifecycle only.
- ``BackupTransfer.status``         - per-destination transfer lifecycle.
- ``BackupRecord.is_protected``     - protection flag (never expires).
- ``BackupTransfer.verified_at``    - checksum verification per destination.

A backup can be COMPLETED while transfer is PENDING; TRANSFERRED but not
VERIFIED; VERIFIED and protected. File deletion additionally requires the
server-copy safety gate in ``retention_service.can_delete``.
"""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class BackupRecord(models.Model):
    """One generated backup artifact (database or application media)."""

    class BackupType(models.TextChoices):
        DAILY = "DAILY", "Daily"
        WEEKLY = "WEEKLY", "Weekly"
        MONTHLY = "MONTHLY", "Monthly"
        MANUAL = "MANUAL", "Manual"

    class ContentKind(models.TextChoices):
        DATABASE = "DATABASE", "PostgreSQL database"
        MEDIA = "MEDIA", "Application files & media"

    class CreationStatus(models.TextChoices):
        QUEUED = "QUEUED", "Queued"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    backup_id = models.CharField(max_length=40, unique=True, db_index=True)
    backup_type = models.CharField(max_length=16, choices=BackupType.choices)
    content_kind = models.CharField(
        max_length=16, choices=ContentKind.choices, default=ContentKind.DATABASE
    )
    # Scheduled runs record their period so duplicates are prevented
    # (e.g. "2026-11-22", "2026-W47", "2026-11"); manual runs leave it blank.
    schedule_period = models.CharField(max_length=32, blank=True, db_index=True)

    database_name = models.CharField(max_length=100, blank=True)
    filename = models.CharField(max_length=255)
    storage_path = models.CharField(
        max_length=500,
        help_text="Internal path relative to the backup storage root.",
    )

    original_size = models.BigIntegerField(null=True, blank=True)
    final_size = models.BigIntegerField(null=True, blank=True)
    compression_method = models.CharField(max_length=80, blank=True)
    encryption_method = models.CharField(max_length=80, blank=True)
    encryption_key_id = models.CharField(max_length=80, blank=True)

    sha256_encrypted = models.CharField(
        max_length=64, blank=True, db_index=True,
        help_text="SHA-256 of the stored (possibly encrypted) file.",
    )
    sha256_archive = models.CharField(
        max_length=64, blank=True,
        help_text="SHA-256 of the plaintext archive before encryption.",
    )

    creation_status = models.CharField(
        max_length=16, choices=CreationStatus.choices,
        default=CreationStatus.QUEUED, db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    expiry = models.DateTimeField(
        null=True, blank=True, db_index=True,
        help_text="Retention expiry for this backup type; null when protected or manual.",
    )

    is_protected = models.BooleanField(default=False, db_index=True)
    protected_at = models.DateTimeField(null=True, blank=True)
    protected_reason = models.TextField(blank=True)
    protected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="protected_backups",
    )

    metadata = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="created_backups",
    )
    failure_reason = models.TextField(blank=True)
    last_verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["backup_type", "content_kind", "schedule_period"],
                condition=~models.Q(schedule_period=""),
                name="bm_unique_scheduled_period",
            ),
        ]
        indexes = [
            models.Index(fields=["backup_type", "created_at"]),
            models.Index(fields=["creation_status", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.backup_id} ({self.get_backup_type_display()})"

    @property
    def size_display(self) -> str:
        size = self.final_size or self.original_size or 0
        value = float(size)
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if value < 1024 or unit == "TB":
                return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
            value /= 1024
        return f"{size} B"

    @property
    def is_generation_complete(self) -> bool:
        return self.creation_status == self.CreationStatus.COMPLETED

    @property
    def is_usable(self) -> bool:
        """A completed generation with a stored file."""
        return self.is_generation_complete and bool(self.storage_path)

    def mark_protected(self, *, reason: str, user=None) -> None:
        self.is_protected = True
        self.protected_at = timezone.now()
        self.protected_reason = reason or ""
        self.protected_by = user
        self.save(update_fields=[
            "is_protected", "protected_at", "protected_reason", "protected_by",
        ])

    def unprotect(self) -> None:
        """Unprotecting only makes the backup eligible for future retention."""
        self.is_protected = False
        self.protected_at = None
        self.protected_reason = ""
        self.protected_by = None
        self.save(update_fields=[
            "is_protected", "protected_at", "protected_reason", "protected_by",
        ])


class BackupDestination(models.Model):
    """A registered external (or local) recovery destination."""

    class DestinationType(models.TextChoices):
        SFTP = "SFTP", "Ubuntu/Linux (SFTP pull)"
        LOCAL = "LOCAL", "Local directory"
        GOOGLE_DRIVE = "GOOGLE_DRIVE", "Google Drive Backup"

    class ConnectionStatus(models.TextChoices):
        UNKNOWN = "UNKNOWN", "Unknown"
        ONLINE = "ONLINE", "Online"
        OFFLINE = "OFFLINE", "Offline"
        ERROR = "ERROR", "Error"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, unique=True)
    destination_type = models.CharField(
        max_length=16, choices=DestinationType.choices, default=DestinationType.SFTP
    )
    is_enabled = models.BooleanField(default=True, db_index=True)

    # Non-secret configuration only (host, port, remote directory, ...).
    # Secrets live in BackupDeviceCredential, never here.
    config = models.JSONField(default=dict, blank=True)
    credential_ref = models.CharField(
        max_length=120, blank=True,
        help_text="Label referencing the credential used for this destination.",
    )

    registered_at = models.DateTimeField(auto_now_add=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    last_successful_transfer_at = models.DateTimeField(null=True, blank=True)
    connection_status = models.CharField(
        max_length=16, choices=ConnectionStatus.choices,
        default=ConnectionStatus.UNKNOWN, db_index=True,
    )
    last_connection_error = models.TextField(blank=True)

    device_identity = models.CharField(max_length=200, blank=True)
    last_heartbeat = models.DateTimeField(null=True, blank=True, db_index=True)
    agent_version = models.CharField(max_length=40, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="backup_destinations_created",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.get_destination_type_display()})"

    def heartbeat_age_seconds(self) -> float | None:
        if not self.last_heartbeat:
            return None
        return (timezone.now() - self.last_heartbeat).total_seconds()


class BackupDeviceCredential(models.Model):
    """Restricted machine identity for an external agent device.

    Secrets are never exposed through admin, templates or representations:
    the bearer token is stored only as a salted hash, and the HMAC shared
    secret is stored encrypted at rest (Fernet, key derived from
    SECRET_KEY). The SSH private key never leaves the external device.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    destination = models.OneToOneField(
        BackupDestination, on_delete=models.CASCADE, related_name="device_credential",
    )
    device_label = models.CharField(max_length=120, blank=True)

    token_hash = models.CharField(max_length=128, db_index=True)
    token_prefix = models.CharField(
        max_length=12, help_text="Non-secret prefix for identification."
    )
    secret_encrypted = models.TextField(
        blank=True, help_text="Encrypted HMAC secret; never stored in plaintext."
    )
    public_key = models.TextField(
        blank=True, help_text="SSH public key authorized for restricted SFTP pull."
    )

    is_active = models.BooleanField(default=True, db_index=True)
    enrolled_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Device credential for {self.destination_id} ({self.token_prefix}…)"

    @property
    def is_usable(self) -> bool:
        return self.is_active and self.revoked_at is None


class BackupTransfer(models.Model):
    """Independent transfer state for one backup on one destination."""

    class TransferStatus(models.TextChoices):
        PENDING = "PENDING", "Pending transfer"
        TRANSFERRING = "TRANSFERRING", "Transferring"
        TRANSFERRED = "TRANSFERRED", "Transferred"
        VERIFIED = "VERIFIED", "Verified"
        FAILED = "FAILED", "Failed"

    backup = models.ForeignKey(
        BackupRecord, on_delete=models.CASCADE, related_name="transfers",
    )
    destination = models.ForeignKey(
        BackupDestination, on_delete=models.PROTECT, related_name="transfers",
    )
    status = models.CharField(
        max_length=16, choices=TransferStatus.choices,
        default=TransferStatus.PENDING, db_index=True,
    )
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True, db_index=True)
    transferred_bytes = models.BigIntegerField(default=0)
    checksum_match = models.BooleanField(null=True, blank=True)
    failure_reason = models.TextField(blank=True)
    remote_identifier = models.CharField(max_length=255, blank=True)
    agent_receipt_reference = models.CharField(max_length=255, blank=True, db_index=True)
    receipt_nonce = models.CharField(
        max_length=64, blank=True, unique=True, null=True,
        help_text="Single-use receipt nonce (replay protection).",
    )
    # Destination-specific transfer metadata (additive, never secret).
    # Google Drive stores resumable-session state here so an interrupted
    # upload can resume without creating duplicate remote files.
    transfer_metadata = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["backup", "destination"], name="bm_unique_backup_destination",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "next_attempt_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.backup_id} -> {self.destination_id}: {self.status}"


class BackupRetentionPolicy(models.Model):
    """Configurable retention settings (single policy row)."""

    daily_retention_days = models.PositiveIntegerField(default=7)
    weekly_retention_weeks = models.PositiveIntegerField(default=4)
    monthly_retention_months = models.PositiveIntegerField(default=3)
    protected_policy = models.CharField(
        max_length=40, default="INDEFINITE",
        help_text="Protected backups never expire automatically.",
    )
    is_enabled = models.BooleanField(default=True)
    execution_schedule_time = models.CharField(
        max_length=5, default="03:00",
        help_text="Local time (HH:MM) for the daily retention run.",
    )
    last_run_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="retention_policies_updated",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Backup retention policy"

    def __str__(self) -> str:
        return (
            f"daily={self.daily_retention_days}d "
            f"weekly={self.weekly_retention_weeks}w "
            f"monthly={self.monthly_retention_months}m"
        )

    @classmethod
    def get_solo(cls) -> "BackupRetentionPolicy":
        policy, _ = cls.objects.get_or_create(pk=1)
        return policy


class BackupAlert(models.Model):
    """Backup/transfer/device alert with deduplication support."""

    class AlertType(models.TextChoices):
        BACKUP_FAILED = "BACKUP_FAILED", "Backup failed"
        TRANSFER_FAILED = "TRANSFER_FAILED", "Transfer failed"
        VERIFICATION_FAILED = "VERIFICATION_FAILED", "Verification failed"
        DEVICE_OFFLINE = "DEVICE_OFFLINE", "Device offline"
        SYNC_DELAYED = "SYNC_DELAYED", "Synchronization delayed"
        LOW_STORAGE = "LOW_STORAGE", "Low disk space"
        RETENTION_BLOCKED = "RETENTION_BLOCKED", "Retention blocked"
        KEY_UNAVAILABLE = "KEY_UNAVAILABLE", "Encryption key unavailable"
        RESTORE_FAILED = "RESTORE_FAILED", "Restore failed"
        DESTINATION_AUTH_FAILED = "DESTINATION_AUTH_FAILED", "Destination authorization failed"
        DESTINATION_QUOTA = "DESTINATION_QUOTA", "Destination storage quota exceeded"

    class Severity(models.TextChoices):
        INFO = "INFO", "Info"
        WARNING = "WARNING", "Warning"
        CRITICAL = "CRITICAL", "Critical"

    alert_type = models.CharField(max_length=32, choices=AlertType.choices, db_index=True)
    severity = models.CharField(
        max_length=16, choices=Severity.choices, default=Severity.WARNING
    )
    message = models.TextField()
    backup = models.ForeignKey(
        BackupRecord, null=True, blank=True,
        on_delete=models.CASCADE, related_name="alerts",
    )
    destination = models.ForeignKey(
        BackupDestination, null=True, blank=True,
        on_delete=models.CASCADE, related_name="alerts",
    )
    dedup_key = models.CharField(max_length=200, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    last_notified_at = models.DateTimeField(null=True, blank=True)
    is_resolved = models.BooleanField(default=False, db_index=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="backup_alerts_resolved",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"[{self.severity}] {self.alert_type}: {self.message[:60]}"


class BackupRestoreJob(models.Model):
    """Manual-only disaster recovery job. Automatic restore is prohibited."""

    class Status(models.TextChoices):
        INITIATED = "INITIATED", "Initiated"
        PRE_BACKUP = "PRE_BACKUP", "Pre-restoration backup"
        RESTORING = "RESTORING", "Restoring"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"
        CANCELLED = "CANCELLED", "Cancelled"

    class TargetMode(models.TextChoices):
        RECOVERY_DB = "RECOVERY_DB", "Separate recovery database"
        PRODUCTION = "PRODUCTION", "Production database"

    backup = models.ForeignKey(
        BackupRecord, on_delete=models.PROTECT, related_name="restore_jobs",
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.INITIATED, db_index=True
    )
    target_mode = models.CharField(
        max_length=16, choices=TargetMode.choices, default=TargetMode.RECOVERY_DB
    )
    initiated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="backup_restore_jobs",
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    target_database = models.CharField(max_length=100, blank=True)
    result_status = models.CharField(max_length=16, blank=True)
    failure_details = models.TextField(blank=True)
    pre_restore_backup = models.ForeignKey(
        BackupRecord, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="pre_restore_jobs",
    )
    audit_reference = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Restore {self.backup_id} ({self.status})"


class BackupJobLock(models.Model):
    """Database-level lock preventing concurrent duplicate jobs."""

    name = models.CharField(max_length=100, unique=True)
    locked_at = models.DateTimeField(auto_now_add=True)
    locked_by = models.CharField(max_length=200, blank=True)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} (expires {self.expires_at:%Y-%m-%d %H:%M:%S})"


class GoogleDriveConnection(models.Model):
    """OAuth 2.0 connection for the optional Google Drive destination.

    Security rules:

    - Access and refresh tokens are encrypted at rest with a Fernet key
      derived from SECRET_KEY (same mechanism as device HMAC secrets) and
      are never exposed through admin, templates, APIs or logs.
    - The row only exists for the singleton ``GOOGLE_DRIVE`` destination.
    - Disconnecting clears tokens and marks the row disconnected; it never
      deletes remote backup files and never touches other destinations.
    """

    destination = models.OneToOneField(
        BackupDestination, on_delete=models.CASCADE,
        related_name="google_drive_connection",
    )

    access_token_encrypted = models.TextField(blank=True)
    refresh_token_encrypted = models.TextField(blank=True)
    token_expires_at = models.DateTimeField(null=True, blank=True)
    scope = models.CharField(max_length=500, blank=True)

    account_email = models.CharField(max_length=254, blank=True)
    account_name = models.CharField(max_length=200, blank=True)

    folder_id = models.CharField(max_length=128, blank=True)
    folder_name = models.CharField(max_length=200, blank=True)

    is_connected = models.BooleanField(default=False, db_index=True)
    connected_at = models.DateTimeField(null=True, blank=True)
    disconnected_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)

    last_test_at = models.DateTimeField(null=True, blank=True)
    last_test_ok = models.BooleanField(null=True, blank=True)
    last_test_detail = models.CharField(max_length=500, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        state = "connected" if self.is_connected else "disconnected"
        return f"Google Drive ({self.account_email or 'no account'}, {state})"

    @property
    def has_tokens(self) -> bool:
        return bool(self.refresh_token_encrypted)
