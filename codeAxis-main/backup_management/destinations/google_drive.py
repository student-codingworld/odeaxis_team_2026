"""Google Drive destination backend (push architecture).

Implements the provider-independent interface so the registry can
instantiate Google Drive like any other destination. Uploads are
performed by the background worker through ``gdrive_service`` (which
adds transfer lifecycle, resume state and audit); this adapter exposes
the raw provider operations for callers that already hold a connection.

Security: tokens are resolved server-side from the encrypted
``GoogleDriveConnection`` row and never appear in config, logs or
exception messages.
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


class GoogleDriveDestinationBackend(BackupDestinationBackend):
    """Push-based Google Drive destination.

    No non-secret config keys are required; connection state lives on
    the ``GoogleDriveConnection`` row of the singleton destination.
    """

    def __init__(self, config: dict[str, Any], **kwargs: Any) -> None:
        super().__init__(config)
        self._destination = kwargs.get("destination")
        self._connection = None
        self._token = ""

    # --- lifecycle ---------------------------------------------------------

    def _resolve(self):
        from ..services import gdrive_service

        destination = self._destination or gdrive_service.get_drive_destination()
        if destination is None:
            raise DestinationError("Google Drive destination is not set up.")
        connection = gdrive_service.get_connection(destination)
        if connection is None or not connection.is_connected:
            raise DestinationError("Google Drive is not connected.")
        return destination, connection

    def connect(self) -> None:
        from ..services import gdrive_service

        if not gdrive_service.settings_ready():
            raise DestinationError("Google Drive environment is not configured.")
        self._destination, self._connection = self._resolve()

    def authenticate(self) -> None:
        from ..services import gdrive_service

        if self._connection is None:
            raise DestinationError("Connect before authenticating.")
        try:
            self._token = gdrive_service.get_valid_access_token(self._connection)
        except Exception as exc:  # noqa: BLE001 - mapped to DestinationError
            raise DestinationError(
                "Google Drive authentication failed; reconnect the account."
            ) from exc

    # --- artifact operations ------------------------------------------------

    def upload(self, local_path: Path, remote_name: str) -> str:
        from ..services import gdrive_client

        if not self._token:
            raise DestinationError("Authenticate before uploading.")
        if not local_path.is_file():
            raise DestinationError(f"Backup file not found: {local_path.name}")
        size = local_path.stat().st_size
        folder_id = self._connection.folder_id if self._connection else ""
        session = gdrive_client.start_resumable_upload(
            self._token,
            filename=remote_name,
            size_bytes=size,
            folder_id=folder_id,
            backup_id=Path(remote_name).stem,
        )
        chunk = 8 * 1024 * 1024
        offset = 0
        with local_path.open("rb") as handle:
            while offset < size:
                block = handle.read(min(chunk, size - offset))
                if not block:
                    raise DestinationError("Local file ended before upload completed.")
                status, _headers, body = gdrive_client.put_upload_chunk(
                    session, chunk=block, start=offset, total=size,
                    access_token=self._token,
                )
                if status in (200, 201):
                    import json as json_lib

                    try:
                        resource = json_lib.loads(body.decode("utf-8") or "{}")
                    except ValueError:
                        resource = {}
                    file_id = str(resource.get("id") or "")
                    if not file_id:
                        raise DestinationError("Google returned no file id.")
                    return file_id
                offset += len(block)
        raise DestinationError("Upload session ended without completion.")

    def download(self, remote_identifier: str, local_path: Path) -> None:
        from ..services import gdrive_client

        if not self._token:
            raise DestinationError("Authenticate before downloading.")
        local_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = local_path.with_name(local_path.name + ".part")
        try:
            with tmp.open("wb") as handle:
                for block in gdrive_client.download_stream(
                    self._token, remote_identifier,
                ):
                    handle.write(block)
            tmp.replace(local_path)
        except Exception as exc:  # noqa: BLE001
            tmp.unlink(missing_ok=True)
            raise DestinationError(f"Download failed: {type(exc).__name__}.") from exc

    def list_backups(self) -> list[RemoteBackupInfo]:
        from ..services import gdrive_client

        if not self._token:
            raise DestinationError("Authenticate before listing.")
        folder_id = self._connection.folder_id if self._connection else ""
        query = f"'{folder_id}' in parents and trashed = false" if folder_id else "trashed = false"
        files = gdrive_client.list_files(self._token, query=query, page_size=100)
        return [
            RemoteBackupInfo(
                identifier=f.id, size_bytes=f.size, checksum=f.md5_checksum,
            )
            for f in files
        ]

    def check_exists(self, remote_identifier: str) -> bool:
        from ..services import gdrive_client

        if not self._token:
            raise DestinationError("Authenticate before checking existence.")
        try:
            return bool(gdrive_client.get_file(self._token, remote_identifier).id)
        except gdrive_client.GDriveError:
            return False

    def verify_checksum(self, remote_identifier: str, expected_sha256: str) -> bool:
        """Full remote SHA-256 via controlled streaming download."""
        from ..services import gdrive_client

        if not self._token:
            raise DestinationError("Authenticate before verifying.")
        if not expected_sha256:
            return False
        digest = gdrive_client.sha256_of_remote(self._token, remote_identifier)
        return digest.lower() == expected_sha256.lower()

    def delete_backup(self, remote_identifier: str) -> None:
        from ..services import gdrive_client

        if not self._token:
            raise DestinationError("Authenticate before deleting.")
        try:
            gdrive_client.delete_file(self._token, remote_identifier)
        except gdrive_client.GDriveError as exc:
            raise DestinationError("Could not remove the remote file.") from exc

    def disconnect(self) -> None:
        self._token = ""
        self._connection = None

    def health_check(self) -> DestinationHealth:
        from ..services import gdrive_client

        if not self._token:
            return DestinationHealth(reachable=False, detail="Not authenticated.")
        try:
            detail = gdrive_client.test_ping(self._token)
        except gdrive_client.GDriveError as exc:
            return DestinationHealth(reachable=False, detail=str(exc)[:200])
        return DestinationHealth(reachable=True, detail=detail)
