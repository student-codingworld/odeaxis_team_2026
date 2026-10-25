"""Core models: shared public-site primitives."""
from django.db import models


class ContactMessage(models.Model):
    """Message submitted through the public contact form.

    Contact submissions come from visitors, so no user FK is attached.
    Super administrators handle the inbox in Query Management.
    """

    name = models.CharField(max_length=120)
    email = models.EmailField()
    subject = models.CharField(max_length=200)
    message = models.TextField()
    handled = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["-created_at"])]

    def __str__(self):
        return f"{self.subject} - {self.email}"


class BackupRecord(models.Model):
    """Outcome of one database or media backup run (Phase 14).

    Metadata only - filenames, sizes, hashes and scrubbed errors.
    Credentials and tokens are never stored here or in status output.
    """

    class Kind(models.TextChoices):
        DATABASE = "database", "Database"
        MEDIA = "media", "Media files"

    class Status(models.TextChoices):
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"

    kind = models.CharField(max_length=20, choices=Kind.choices, db_index=True)
    status = models.CharField(max_length=20, choices=Status.choices, db_index=True)
    filename = models.CharField(max_length=255, blank=True)
    size_bytes = models.BigIntegerField(null=True, blank=True)
    sha256 = models.CharField(max_length=64, blank=True)
    destination = models.CharField(max_length=255, blank=True)
    error = models.TextField(blank=True)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "backup record"
        verbose_name_plural = "backup records"
        indexes = [
            models.Index(fields=["kind", "status", "-created_at"]),
        ]

    @property
    def size_display(self) -> str:
        if self.size_bytes is None:
            return "-"
        value = float(self.size_bytes)
        for unit in ("B", "KB", "MB", "GB"):
            if value < 1024 or unit == "GB":
                return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
            value /= 1024
        return f"{value:.1f} GB"

    def __str__(self):
        return f"{self.kind} {self.status} {self.filename} @ {self.finished_at:%Y-%m-%d %H:%M:%S}"
