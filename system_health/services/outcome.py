"""Check outcome value object shared by every monitor."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .constants import service_label


@dataclass
class CheckOutcome:
    """Result of a single service health check."""

    service_name: str
    status: str  # one of HealthCheckResult.Status values
    message: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)
    duration_ms: int = 0
    # Optional stable key identifying *which* issue this is (drives the
    # alert fingerprint so different problems do not collapse together).
    alert_key: str | None = None
    # Optional explicit alert severity override (e.g. storage EMERGENCY).
    alert_severity: str | None = None
    # Optional explicit alert title; defaults to a service-level title.
    alert_title: str | None = None

    @property
    def label(self) -> str:
        return service_label(self.service_name)

    @property
    def alert_title_or_default(self) -> str:
        if self.alert_title:
            return self.alert_title
        return f"{self.label}: {self.status.replace('_', ' ').title()}"

    @property
    def needs_attention(self) -> bool:
        return self.status in ("WARNING", "CRITICAL", "UNAVAILABLE")
