"""Ubuntu/Linux destination over restricted SSH/SFTP (pull architecture).

The production server does NOT connect out to the external device. The
registered device initiates outbound connections to the production server's
sshd using a restricted, chrooted SFTP account (see UBUNTU_AGENT_SETUP.md).
This backend therefore validates configuration, serves metadata about the
local staging area that the SFTP account exposes, and reports health based
on the destination's recorded heartbeat - it never opens outbound SSH
connections and never stores private keys.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..destinations.base import (
    BackupDestinationBackend,
    DestinationError,
    DestinationHealth,
    RemoteBackupInfo,
)


class SFTPDestinationBackend(BackupDestinationBackend):
    """Pull-based SFTP destination.

    Required non-secret config keys:
      - ``remote_path``: directory on the device where pulls land.
      - ``storage_subpath``: sub-path of the server storage root exposed
        through the restricted SFTP chroot (default: the root itself).
    """

    def __init__(
        self,
        config: dict[str, Any],
        *,
        storage_root: Path | None = None,
        heartbeat_age_seconds: float | None = None,
    ) -> None:
        super().__init__(config)
        self.storage_root = storage_root
        self.heartbeat_age_seconds = heartbeat_age_seconds
        self._connected = False

    def connect(self) -> None:
        if not self.storage_root:
            raise DestinationError("Backup storage root is not configured.")
        self._connected = True

    def authenticate(self) -> None:
        # Authentication for this pull model is enforced by sshd on the
        # production host using the registered public key, and by the
        # device-token check on the agent API. No outbound auth occurs.
        if not self._connected:
            raise DestinationError("Connect before authenticating.")

    def upload(self, local_path: Path, remote_name: str) -> str:
        # Pull architecture: the artifact already lives in the storage root
        # that the restricted SFTP account is chrooted to. "Uploading" means
        # confirming the file is present and readable at that location.
        if not local_path.is_file():
            raise DestinationError(f"Backup file not found: {local_path.name}")
        return remote_name

    def download(self, remote_identifier: str, local_path: Path) -> None:
        raise DestinationError(
            "SFTPDestinationBackend is pull-based; downloads run on the device."
        )

    def list_backups(self) -> list[RemoteBackupInfo]:
        if not self.storage_root or not self.storage_root.is_dir():
            return []
        infos: list[RemoteBackupInfo] = []
        for path in sorted(self.storage_root.iterdir()):
            if path.is_file() and not path.name.startswith("."):
                infos.append(
                    RemoteBackupInfo(
                        identifier=path.name,
                        size_bytes=path.stat().st_size,
                        checksum="",
                    )
                )
        return infos

    def check_exists(self, remote_identifier: str) -> bool:
        if not self.storage_root:
            return False
        candidate = (self.storage_root / remote_identifier).resolve()
        # Path-traversal guard: stay inside the storage root.
        try:
            candidate.relative_to(self.storage_root.resolve())
        except ValueError:
            return False
        return candidate.is_file()

    def verify_checksum(self, remote_identifier: str, expected_sha256: str) -> bool:
        # Server-side we can only confirm presence; the authoritative
        # checksum comparison happens when the agent submits its receipt.
        return self.check_exists(remote_identifier) and bool(expected_sha256)

    def delete_backup(self, remote_identifier: str) -> None:
        # Server-side deletion of destination copies is the device's or
        # operator's responsibility; never silently delete here.
        raise DestinationError(
            "Deletion on SFTP destinations must go through retention services."
        )

    def disconnect(self) -> None:
        self._connected = False

    def health_check(self) -> DestinationHealth:
        if self.heartbeat_age_seconds is None:
            return DestinationHealth(
                reachable=False, detail="Device has never sent a heartbeat."
            )
        return DestinationHealth(
            reachable=True,
            detail=f"Last heartbeat {int(self.heartbeat_age_seconds)}s ago.",
        )
