"""Destination backend registry."""
from __future__ import annotations

from typing import Any

from .base import (
    BackupDestinationBackend,
    DestinationError,
    DestinationHealth,
    RemoteBackupInfo,
)
from .google_drive import GoogleDriveDestinationBackend
from .local import LocalDirectoryBackend
from .sftp import SFTPDestinationBackend

__all__ = [
    "BackupDestinationBackend",
    "DestinationError",
    "DestinationHealth",
    "RemoteBackupInfo",
    "LocalDirectoryBackend",
    "SFTPDestinationBackend",
    "GoogleDriveDestinationBackend",
    "get_backend",
]


def get_backend(
    destination_type: str,
    config: dict[str, Any],
    **kwargs: Any,
) -> BackupDestinationBackend:
    """Instantiate the backend for a destination type."""
    if destination_type == "SFTP":
        return SFTPDestinationBackend(config, **kwargs)
    if destination_type == "LOCAL":
        return LocalDirectoryBackend(config)
    if destination_type == "GOOGLE_DRIVE":
        return GoogleDriveDestinationBackend(config, **kwargs)
    raise DestinationError(f"Unsupported destination type: {destination_type}")
