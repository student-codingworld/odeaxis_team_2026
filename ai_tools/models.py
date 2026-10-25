"""Optional persistence for authenticated users' saved roadmaps.

Guests never get a database row. Saved roadmaps store the generated
stage snapshot (not personal resume content) and are visible only to
their owner. Retention: owners can delete their own roadmaps at any time.
"""
from django.conf import settings
from django.db import models


class SavedRoadmap(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saved_roadmaps",
    )
    role_key = models.CharField(max_length=40)
    role_label = models.CharField(max_length=80)
    level = models.CharField(max_length=20)
    minutes_per_day = models.PositiveIntegerField()
    total_weeks = models.DecimalField(max_digits=6, decimal_places=1)
    total_hours = models.DecimalField(max_digits=7, decimal_places=1)
    payload = models.JSONField(default=dict)
    completed_stage_indexes = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "saved roadmap"
        verbose_name_plural = "saved roadmaps"
        indexes = [
            models.Index(fields=["user", "-updated_at"]),
        ]

    def __str__(self):
        return f"{self.role_label} ({self.level}) for user {self.user_id}"

    @property
    def progress_percent(self) -> float:
        stages = self.payload.get("stages") or []
        if not stages:
            return 0.0
        completed = len(self.completed_stage_indexes or [])
        return round(completed / len(stages) * 100, 1)
