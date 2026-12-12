"""Local-directory destination (staging/off-box copy on the same host).

Useful for development and as an additional on-host recovery copy. The
directory must live outside Django media/static trees and be reachable
only by the application user.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from ..destinations.base import (
    BackupDestinationBackend,
    DestinationError,
    DestinationHealth,
    RemoteBackupInfo,
)


class LocalDirectoryBackend(BackupDestinationBackend):
    """Stores artifacts in a configured local directory.

    Required config key: ``path`` (absolute directory path).
    """

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._root: Path | None = None

    def _resolve_root(self) -> Path:
        raw = str(self.config.get("path") or "").strip()
        if not raw:
            raise DestinationError("Local destination path is not configured.")
        root = Path(raw).expanduser().resolve()
        return root

    def connect(self) -> None:
        root = self._resolve_root()
        try:
            root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise DestinationError(f"Cannot prepare local destination: {exc}") from exc
        self._root = root

    def authenticate(self) -> None:
        if self._root is None:
            raise DestinationError("Connect before authenticating.")
        if not self._root.is_dir():
            raise DestinationError("Local destination directory is missing.")

    def upload(self, local_path: Path, remote_name: str) -> str:
        if self._root is None:
            raise DestinationError("Connect before uploading.")
        if not local_path.is_file():
            raise DestinationError(f"Backup file not found: {local_path.name}")
        target = self._root / remote_name
        # Copy with a temporary name then rename for atomicity.
        tmp = target.with_name(target.name + ".part")
        try:
            with local_path.open("rb") as src, tmp.open("wb") as dst:
                for chunk in iter(lambda: src.read(1024 * 1024), b""):
                    dst.write(chunk)
            tmp.replace(target)
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            raise DestinationError(f"Local copy failed: {exc}") from exc
        return remote_name

    def download(self, remote_identifier: str, local_path: Path) -> None:
        source = self._safe_path(remote_identifier)
        if not source.is_file():
            raise DestinationError(f"Remote artifact not found: {remote_identifier}")
        local_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = local_path.with_name(local_path.name + ".part")
        try:
            with source.open("rb") as src, tmp.open("wb") as dst:
                for chunk in iter(lambda: src.read(1024 * 1024), b""):
                    dst.write(chunk)
            tmp.replace(local_path)
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            raise DestinationError(f"Local download failed: {exc}") from exc

    def list_backups(self) -> list[RemoteBackupInfo]:
        if self._root is None or not self._root.is_dir():
            return []
        return [
            RemoteBackupInfo(
                identifier=p.name, size_bytes=p.stat().st_size, checksum=""
            )
            for p in sorted(self._root.iterdir())
            if p.is_file() and not p.name.startswith(".")
        ]

    def check_exists(self, remote_identifier: str) -> bool:
        try:
            return self._safe_path(remote_identifier).is_file()
        except DestinationError:
            return False

    def verify_checksum(self, remote_identifier: str, expected_sha256: str) -> bool:
        path = self._safe_path(remote_identifier)
        if not path.is_file() or not expected_sha256:
            return False
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest() == expected_sha256.lower()

    def delete_backup(self, remote_identifier: str) -> None:
        path = self._safe_path(remote_identifier)
        try:
            path.unlink()
        except FileNotFoundError:
            return
        except OSError as exc:
            raise DestinationError(f"Local delete failed: {exc}") from exc

    def disconnect(self) -> None:
        self._root = None

    def health_check(self) -> DestinationHealth:
        try:
            root = self._resolve_root()
        except DestinationError as exc:
            return DestinationHealth(reachable=False, detail=str(exc))
        if not root.is_dir():
            return DestinationHealth(reachable=False, detail="Directory missing.")
        return DestinationHealth(reachable=True, detail="Local directory available.")

    def _safe_path(self, remote_identifier: str) -> Path:
        if self._root is None:
            raise DestinationError("Connect before file operations.")
        candidate = (self._root / remote_identifier).resolve()
        try:
            candidate.relative_to(self._root)
        except ValueError as exc:
            raise DestinationError("Path traversal detected.") from exc
        return candidate
