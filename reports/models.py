"""Reporting portal models: saved personal filters and export history."""
from urllib.parse import urlencode

from django.conf import settings
from django.db import models


class SavedFilter(models.Model):
    """A reporting user's named filter set for one report."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saved_report_filters",
    )
    report_key = models.CharField(max_length=50, db_index=True)
    report_title = models.CharField(max_length=150, blank=True)
    name = models.CharField(max_length=100)
    params = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["report_key", "name"]
        verbose_name = "saved report filter"
        verbose_name_plural = "saved report filters"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "report_key", "name"],
                name="unique_saved_filter_per_user_report",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.report_key})"

    @property
    def querystring(self) -> str:
        """URL query string that re-applies this filter set."""
        return urlencode(self.params or {})


class ExportHistory(models.Model):
    """One row per CSV export generated through the reporting portal."""

    FORMAT_CSV = "CSV"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="report_exports",
    )
    report_key = models.CharField(max_length=50, db_index=True)
    report_title = models.CharField(max_length=150, blank=True)
    format = models.CharField(max_length=10, default=FORMAT_CSV)
    row_count = models.PositiveIntegerField(default=0)
    params = models.JSONField(default=dict, blank=True)
    generated_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-generated_at"]
        verbose_name = "report export"
        verbose_name_plural = "report exports"

    def __str__(self):
        return f"{self.report_key} ({self.row_count} rows) @ {self.generated_at:%Y-%m-%d %H:%M}"

    @property
    def filter_summary(self) -> str:
        if not self.params:
            return "All data"
        return ", ".join(f"{key}={value}" for key, value in self.params.items())
