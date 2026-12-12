"""Provider-independent destination backend interface.

The core backup engine never assumes SFTP, SSH or Linux specifics; it only
talks to this interface. The initial implementation ships
``SFTPDestinationBackend`` (pull-based: the external device downloads from
the production server over restricted SFTP) and ``LocalDirectoryBackend``.
Future providers (S3-compatible, etc.) implement the same interface.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class DestinationError(RuntimeError):
    """A destination operation failed; message must never contain secrets."""


@dataclass(frozen=True)
class DestinationHealth:
    reachable: bool
    detail: str = ""
    latency_ms: int | None = None


@dataclass(frozen=True)
class RemoteBackupInfo:
    identifier: str
    size_bytes: int
    checksum: str = ""


class BackupDestinationBackend(ABC):
    """Abstract storage-provider interface for backup destinations."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config or {}

    @abstractmethod
    def connect(self) -> None:
        """Establish any required session/state. Raise DestinationError on failure."""

    @abstractmethod
    def authenticate(self) -> None:
        """Validate credentials. Raise DestinationError when rejected."""

    @abstractmethod
    def upload(self, local_path: Path, remote_name: str) -> str:
        """Make ``local_path`` available at the destination; return remote id."""

    @abstractmethod
    def download(self, remote_identifier: str, local_path: Path) -> None:
        """Fetch a remote artifact into ``local_path``."""

    @abstractmethod
    def list_backups(self) -> list[RemoteBackupInfo]:
        """List artifacts currently present at the destination."""

    @abstractmethod
    def check_exists(self, remote_identifier: str) -> bool:
        """True when the artifact exists at the destination."""

    @abstractmethod
    def verify_checksum(self, remote_identifier: str, expected_sha256: str) -> bool:
        """Compare the remote artifact checksum with ``expected_sha256``."""

    @abstractmethod
    def delete_backup(self, remote_identifier: str) -> None:
        """Remove one artifact from the destination."""

    @abstractmethod
    def disconnect(self) -> None:
        """Release any session/state. Must be safe to call repeatedly."""

    @abstractmethod
    def health_check(self) -> DestinationHealth:
        """Report destination reachability without exposing credentials."""

    def __enter__(self) -> "BackupDestinationBackend":
        self.connect()
        self.authenticate()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.disconnect()
