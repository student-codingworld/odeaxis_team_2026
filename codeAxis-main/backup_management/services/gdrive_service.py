"""Google Drive destination orchestration (optional second destination).

Layering:

    view -> gdrive_service -> gdrive_client (urllib) -> Google APIs
         -> transfer_service / destination_service / alert_service / audit

Rules enforced here:

- Google Drive is a ``GOOGLE_DRIVE`` ``BackupDestination`` singleton whose
  transfers use the EXISTING ``BackupTransfer`` lifecycle. Nothing in the
  SFTP/agent path is modified.
- No Google API call ever happens during dashboard rendering; every
  function that talks to Google is invoked only from explicit admin
  actions or the background worker command.
- Enabling without a valid connection never silently activates the
  destination (Scenario B).
- Disable/disconnect never delete remote files, never touch SFTP, and
  never destroy saved credentials on disable (Scenario D).
- Only backups generated after the destination was enabled are eligible
  (``config["upload_after"]``); historical backups are not back-filled.
"""
from __future__ import annotations

import json
import secrets
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from audit.services import log_audit

from ..models import (
    BackupDestination,
    BackupRecord,
    BackupTransfer,
    GoogleDriveConnection,
)
from . import backup_verification, destination_service, gdrive_client, transfer_service
from .gdrive_client import GDriveError
from .gdrive_crypto import decrypt_secret, encrypt_secret
from .alert_service import raise_alert
from .locking_service import LockUnavailable, job_lock

DEFAULT_FOLDER_NAME = "CodeAxis_Backups"
OAUTH_SESSION_KEY = "gdrive_oauth"
TOKEN_REFRESH_SKEW = timedelta(seconds=120)
ACCESS_TOKEN_DEFAULT_TTL = timedelta(hours=1)


class GDriveServiceError(RuntimeError):
    """User-facing configuration/flow failure (safe to display)."""


# --- configuration ----------------------------------------------------------


def settings_ready() -> bool:
    """True when OAuth client credentials are present in the environment."""
    return bool(
        settings.GOOGLE_DRIVE_CLIENT_ID
        and settings.GOOGLE_DRIVE_CLIENT_SECRET
        and settings.GOOGLE_DRIVE_REDIRECT_URI
    )


def _creds() -> tuple[str, str, str]:
    if not settings_ready():
        raise GDriveServiceError(
            "Google Drive API credentials are not configured on this server. "
            "Set GOOGLE_DRIVE_CLIENT_ID, GOOGLE_DRIVE_CLIENT_SECRET and "
            "GOOGLE_DRIVE_REDIRECT_URI in the environment."
        )
    return (
        settings.GOOGLE_DRIVE_CLIENT_ID,
        settings.GOOGLE_DRIVE_CLIENT_SECRET,
        settings.GOOGLE_DRIVE_REDIRECT_URI,
    )


# --- destination / connection ----------------------------------------------


def get_drive_destination() -> BackupDestination | None:
    return BackupDestination.objects.filter(
        destination_type=BackupDestination.DestinationType.GOOGLE_DRIVE,
    ).first()


def ensure_destination() -> BackupDestination:
    """Get or create the singleton Google Drive destination (disabled)."""
    destination = get_drive_destination()
    if destination is not None:
        return destination
    with transaction.atomic():
        destination, _created = BackupDestination.objects.get_or_create(
            name="Google Drive Backup",
            destination_type=BackupDestination.DestinationType.GOOGLE_DRIVE,
            defaults={
                "is_enabled": False,
                "config": {},
                "connection_status": BackupDestination.ConnectionStatus.UNKNOWN,
            },
        )
    return destination


def get_connection(destination: BackupDestination) -> GoogleDriveConnection | None:
    return GoogleDriveConnection.objects.filter(destination=destination).first()


def ensure_connection(destination: BackupDestination) -> GoogleDriveConnection:
    connection = get_connection(destination)
    if connection is None:
        connection = GoogleDriveConnection.objects.create(destination=destination)
    return connection


def upload_after(destination: BackupDestination) -> timezone.datetime | None:
    raw = str(destination.config.get("upload_after", "") or "")
    if not raw:
        return None
    from django.utils.dateparse import parse_datetime

    stamp = parse_datetime(raw)
    if stamp is None:
        return None
    if timezone.is_naive(stamp):
        stamp = timezone.make_aware(stamp)
    return stamp


def enable_destination(
    destination: BackupDestination, *, request=None, user=None,
) -> dict[str, Any]:
    """Scenario B gate: enabling requires configured credentials + connection."""
    if not settings_ready():
        return {
            "ok": False,
            "message": (
                "Google Drive API credentials are not configured on this "
                "server. Set GOOGLE_DRIVE_CLIENT_ID, GOOGLE_DRIVE_CLIENT_SECRET "
                "and GOOGLE_DRIVE_REDIRECT_URI before enabling cloud backups."
            ),
        }
    connection = get_connection(destination)
    if connection is None or not connection.is_connected or not connection.has_tokens:
        return {
            "ok": False,
            "message": (
                "Google Drive is not configured. Please connect your Google "
                "account to enable cloud backups."
            ),
        }
    result = destination_service.set_destination_enabled(
        destination, True, request=request, user=user,
    )
    if not result["ok"]:
        return result
    if "upload_after" not in destination.config:
        config = dict(destination.config)
        config["upload_after"] = timezone.now().isoformat()
        destination.config = config
        destination.save(update_fields=["config", "updated_at"])
        log_audit(
            action="GDRIVE_ENABLED",
            request=request,
            user=user,
            entity=destination,
            description=(
                "Google Drive backup enabled; only backups generated from "
                "now on will be scheduled for cloud upload."
            ),
            new_value={"upload_after": config["upload_after"]},
        )
    return result


def disable_destination(
    destination: BackupDestination, *, request=None, user=None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Scenario D: stop scheduling; keep files, credentials and SFTP intact.

    When pending uploads exist the caller must pass ``confirm=True``
    (obtained through an explicit UI confirmation) to pause them.
    """
    result = destination_service.set_destination_enabled(
        destination, False, request=request, user=user,
    )
    if not result["ok"] and confirm and result.get("warning"):
        destination.is_enabled = False
        destination.save(update_fields=["is_enabled", "updated_at"])
        result = {
            "ok": True,
            "warning": "",
            "pending": result.get("pending", 0),
            "forced": True,
        }
    if result["ok"]:
        log_audit(
            action="GDRIVE_DISABLED",
            request=request,
            user=user,
            entity=destination,
            description=(
                "Google Drive backup disabled. Existing Drive files, the "
                "saved Google connection and all other destinations are "
                "untouched; already-running uploads finish and record "
                "their final state."
            ),
            new_value={"pending_paused": result.get("pending", 0)},
        )
    return result


# --- OAuth flow -------------------------------------------------------------


def start_connection(request) -> str:
    """Build the Google authorization URL and store state + PKCE verifier."""
    client_id, _secret, redirect_uri = _creds()
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    request.session[OAUTH_SESSION_KEY] = {
        "state": state,
        "verifier": verifier,
        "created_at": timezone.now().isoformat(),
    }
    return gdrive_client.build_authorization_url(
        client_id=client_id,
        redirect_uri=redirect_uri,
        scopes=list(settings.GOOGLE_DRIVE_SCOPES),
        state=state,
        code_challenge=gdrive_client.pkce_challenge(verifier),
    )


def finish_connection(request, *, code: str, state: str) -> GoogleDriveConnection:
    """Validate OAuth state, exchange the code, store encrypted tokens."""
    saved = request.session.pop(OAUTH_SESSION_KEY, None)
    if not saved or not state or not secrets.compare_digest(
        str(saved.get("state", "")), state,
    ):
        log_audit(
            action="GDRIVE_CONNECT_FAILED",
            request=request,
            description="Google Drive OAuth callback rejected (invalid state).",
            result_status="FAILURE",
        )
        raise GDriveServiceError(
            "Google Drive connection failed: invalid or expired OAuth state. "
            "Please try connecting again."
        )
    if not code:
        raise GDriveServiceError(
            "Google Drive connection failed: no authorization code was returned."
        )

    client_id, client_secret, redirect_uri = _creds()
    try:
        payload = gdrive_client.exchange_code(
            code=code,
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            code_verifier=str(saved.get("verifier", "")),
        )
    except GDriveError as exc:
        log_audit(
            action="GDRIVE_CONNECT_FAILED",
            request=request,
            description="Google Drive OAuth code exchange failed.",
            new_value={"error": str(exc)[:300]},
            result_status="FAILURE",
        )
        raise GDriveServiceError(
            f"Google Drive connection failed: {exc}"
        ) from exc

    destination = ensure_destination()
    connection = ensure_connection(destination)

    access_token = str(payload.get("access_token") or "")
    refresh_token = str(payload.get("refresh_token") or "")
    connection.access_token_encrypted = encrypt_secret(access_token)
    if refresh_token:
        # Re-consent may omit the refresh token; keep the previous one.
        connection.refresh_token_encrypted = encrypt_secret(refresh_token)
    try:
        expires_in = int(payload.get("expires_in") or 3600)
    except (TypeError, ValueError):
        expires_in = 3600
    connection.token_expires_at = timezone.now() + timedelta(seconds=expires_in)
    connection.scope = str(payload.get("scope") or " ".join(settings.GOOGLE_DRIVE_SCOPES))
    claims = payload.get("claims") or {}
    connection.account_email = str(claims.get("email") or "")[:254]
    connection.account_name = str(claims.get("name") or "")[:200]
    connection.is_connected = True
    connection.connected_at = connection.connected_at or timezone.now()
    connection.disconnected_at = None
    connection.last_error = ""
    connection.save()

    # Dedicated backup folder (created once, reused across reconnects).
    try:
        _ensure_folder(connection, access_token)
    except GDriveError as exc:
        # Connection still succeeds; folder can be created later.
        connection.last_error = f"Folder setup pending: {exc}"[:500]
        connection.save(update_fields=["last_error", "updated_at"])

    destination.connection_status = BackupDestination.ConnectionStatus.ONLINE
    destination.last_connection_error = ""
    destination.save(update_fields=["connection_status", "last_connection_error", "updated_at"])

    log_audit(
        action="GDRIVE_CONNECTED",
        request=request,
        entity=destination,
        description=(
            "Google Drive OAuth connection established"
            + (f" for {connection.account_email}" if connection.account_email else "")
            + "."
        ),
        new_value={
            "account_email": connection.account_email,
            "folder": connection.folder_name,
        },
    )
    return connection


def disconnect(
    destination: BackupDestination, *, request=None, user=None,
) -> dict[str, Any]:
    """Revoke and clear tokens; never deletes remote files or other destinations."""
    connection = get_connection(destination)
    revoked = False
    if connection is not None:
        for field in ("refresh_token_encrypted", "access_token_encrypted"):
            token = decrypt_secret(getattr(connection, field) or "")
            if token and gdrive_client.revoke_token(token):
                revoked = True
                break  # revoking the grant invalidates both tokens
        connection.access_token_encrypted = ""
        connection.refresh_token_encrypted = ""
        connection.token_expires_at = None
        connection.is_connected = False
        connection.disconnected_at = timezone.now()
        connection.last_error = ""
        connection.save()

    if destination.is_enabled:
        destination_service.set_destination_enabled(
            destination, False, request=request, user=user,
        )

    destination.connection_status = BackupDestination.ConnectionStatus.UNKNOWN
    destination.last_connection_error = ""
    destination.save(update_fields=["connection_status", "last_connection_error", "updated_at"])

    log_audit(
        action="GDRIVE_DISCONNECTED",
        request=request,
        user=user,
        entity=destination,
        description=(
            "Google Drive disconnected. Tokens revoked; uploaded backup "
            "files remain in Google Drive; other destinations unaffected."
        ),
        new_value={"token_revoked": revoked},
    )
    return {"ok": True, "revoked": revoked}


def get_valid_access_token(
    connection: GoogleDriveConnection, *, force_refresh: bool = False,
) -> str:
    """Return a usable access token, refreshing it when expired."""
    _creds()  # raises when the environment is not configured
    if not connection.is_connected:
        raise GDriveError(
            "Google Drive is not connected.", auth_error=True,
        )
    access = decrypt_secret(connection.access_token_encrypted or "")
    if (
        not force_refresh
        and access
        and connection.token_expires_at
        and connection.token_expires_at > timezone.now() + TOKEN_REFRESH_SKEW
    ):
        return access

    refresh = decrypt_secret(connection.refresh_token_encrypted or "")
    if not refresh:
        raise GDriveError(
            "Google Drive credentials are missing; reconnect the account.",
            auth_error=True,
        )
    client_id, client_secret, _redirect = _creds()
    payload = gdrive_client.refresh_access_token(
        refresh_token=refresh, client_id=client_id, client_secret=client_secret,
    )
    connection.access_token_encrypted = encrypt_secret(str(payload.get("access_token") or ""))
    try:
        expires_in = int(payload.get("expires_in") or 3600)
    except (TypeError, ValueError):
        expires_in = 3600
    connection.token_expires_at = timezone.now() + timedelta(seconds=expires_in)
    connection.save(update_fields=[
        "access_token_encrypted", "token_expires_at", "updated_at",
    ])
    return decrypt_secret(connection.access_token_encrypted)


def _ensure_folder(connection: GoogleDriveConnection, access_token: str) -> None:
    if connection.folder_id:
        try:
            existing = gdrive_client.get_file(access_token, connection.folder_id, fields="id,name")
            if existing.id:
                connection.folder_name = existing.name or connection.folder_name
                connection.save(update_fields=["folder_name", "updated_at"])
                return
        except GDriveError:
            pass  # folder gone; recreate below
    folder = gdrive_client.find_folder(access_token, DEFAULT_FOLDER_NAME)
    if folder is None:
        folder = gdrive_client.create_folder(access_token, DEFAULT_FOLDER_NAME)
    connection.folder_id = folder.id
    connection.folder_name = folder.name or DEFAULT_FOLDER_NAME
    connection.save(update_fields=["folder_id", "folder_name", "updated_at"])


def change_folder(
    destination: BackupDestination, *, folder_id: str = "",
    create_default: bool = False, request=None, user=None,
) -> GoogleDriveConnection:
    """Select or create the destination folder. Existing files are never moved."""
    connection = ensure_connection(destination)
    if not connection.is_connected:
        raise GDriveServiceError("Connect a Google account before changing the folder.")
    token = get_valid_access_token(connection)
    old_folder = connection.folder_name

    if create_default or not folder_id:
        _ensure_folder(connection, token)
    else:
        picked = gdrive_client.get_file(token, folder_id, fields="id,name,mimeType")
        if picked.mime_type != "application/vnd.google-apps.folder":
            raise GDriveServiceError("The selected item is not a folder.")
        connection.folder_id = picked.id
        connection.folder_name = picked.name
        connection.save(update_fields=["folder_id", "folder_name", "updated_at"])

    log_audit(
        action="GDRIVE_FOLDER_CHANGED",
        request=request,
        user=user,
        entity=destination,
        description=(
            "Google Drive destination folder changed to "
            f"'{connection.folder_name}'. Existing uploaded backups were "
            "not moved or deleted."
        ),
        old_value={"folder": old_folder},
        new_value={"folder": connection.folder_name},
    )
    return connection


def list_app_folders(connection: GoogleDriveConnection) -> list[dict[str, str]]:
    """Folders visible to this app (drive.file scope) for the picker page."""
    token = get_valid_access_token(connection)
    from .gdrive_client import list_files

    files = list_files(
        token,
        query="mimeType = 'application/vnd.google-apps.folder' and trashed = false",
        fields="files(id,name)",
        page_size=50,
    )
    return [{"id": f.id, "name": f.name} for f in files]


def test_connection(
    destination: BackupDestination, *, request=None, user=None,
) -> dict[str, Any]:
    """Explicit admin action - the ONLY ordinary place that pings Google."""
    connection = ensure_connection(destination)
    if not connection.is_connected:
        raise GDriveServiceError("Google Drive is not connected.")
    try:
        token = get_valid_access_token(connection)
        detail = gdrive_client.test_ping(token)
    except GDriveError as exc:
        connection.last_test_at = timezone.now()
        connection.last_test_ok = False
        connection.last_test_detail = str(exc)[:500]
        connection.save(update_fields=[
            "last_test_at", "last_test_ok", "last_test_detail", "updated_at",
        ])
        destination_service.mark_destination_error(destination, str(exc))
        log_audit(
            action="GDRIVE_CONNECTION_TESTED",
            request=request,
            user=user,
            entity=destination,
            description="Google Drive connection test failed.",
            new_value={"error": str(exc)[:300]},
            result_status="FAILURE",
        )
        raise GDriveServiceError(str(exc)) from exc

    connection.last_test_at = timezone.now()
    connection.last_test_ok = True
    connection.last_test_detail = detail[:500]
    connection.save(update_fields=[
        "last_test_at", "last_test_ok", "last_test_detail", "updated_at",
    ])
    destination.connection_status = BackupDestination.ConnectionStatus.ONLINE
    destination.last_connection_error = ""
    destination.save(update_fields=[
        "connection_status", "last_connection_error", "updated_at",
    ])
    log_audit(
        action="GDRIVE_CONNECTION_TESTED",
        request=request,
        user=user,
        entity=destination,
        description=f"Google Drive connection test succeeded: {detail[:200]}",
    )
    return {"ok": True, "detail": detail}


# --- dashboard summary (local metadata only - no Google API calls) ----------


def drive_stats(destination: BackupDestination | None) -> dict[str, Any]:
    """Everything the UI needs, computed purely from the database."""
    if destination is None:
        return {
            "exists": False,
            "env_configured": settings_ready(),
            "enabled": False,
            "connected": False,
        }
    connection = get_connection(destination)
    transfers = BackupTransfer.objects.filter(destination=destination)
    eligible = transfers
    after = upload_after(destination)
    if after is not None:
        eligible = transfers.filter(backup__completed_at__gte=after)

    pending = eligible.filter(
        status=BackupTransfer.TransferStatus.PENDING,
        backup__creation_status=BackupRecord.CreationStatus.COMPLETED,
    ).count()
    failed = transfers.filter(status=BackupTransfer.TransferStatus.FAILED).count()
    verified = transfers.filter(status=BackupTransfer.TransferStatus.VERIFIED).count()
    uploading = transfers.filter(status=BackupTransfer.TransferStatus.TRANSFERRING).count()

    last_success = (
        transfers.filter(status=BackupTransfer.TransferStatus.VERIFIED)
        .select_related("backup")
        .order_by("-verified_at")
        .first()
    )
    last_failed = (
        transfers.filter(status=BackupTransfer.TransferStatus.FAILED)
        .select_related("backup")
        .order_by("-updated_at")
        .first()
    )
    recent = list(
        transfers.select_related("backup").order_by("-updated_at")[:8]
    )
    paused = transfers.filter(
        status=BackupTransfer.TransferStatus.PENDING,
        backup__completed_at__lt=after,
    ).count() if after is not None else 0

    return {
        "exists": True,
        "destination": destination,
        "connection": connection,
        "env_configured": settings_ready(),
        "enabled": destination.is_enabled,
        "connected": bool(connection and connection.is_connected and connection.has_tokens),
        "account_email": connection.account_email if connection else "",
        "folder_name": connection.folder_name if connection else "",
        "folder_id": connection.folder_id if connection else "",
        "pending": pending,
        "failed": failed,
        "verified": verified,
        "uploading": uploading,
        "paused_historical": paused,
        "last_success": last_success,
        "last_failed": last_failed,
        "recent": recent,
        "last_test_at": connection.last_test_at if connection else None,
        "last_test_ok": connection.last_test_ok if connection else None,
        "last_test_detail": connection.last_test_detail if connection else "",
        "last_error": connection.last_error if connection else "",
        "destination_error": destination.last_connection_error,
        "connection_status": destination.connection_status,
        "upload_after": after,
    }


def dashboard_summary() -> dict[str, Any]:
    """One cheap lookup for the dashboard; never touches Google."""
    destination = get_drive_destination()
    if destination is None:
        return {"exists": False, "env_configured": settings_ready(), "enabled": False}
    return drive_stats(destination)


# --- background upload pipeline ---------------------------------------------


def _due_transfers(destination: BackupDestination, *, limit: int):
    from django.db.models import Q

    now = timezone.now()
    max_retries = settings.CODEAXIS_BACKUP_MAX_RETRIES
    qs = (
        BackupTransfer.objects.filter(
            destination=destination,
            backup__creation_status=BackupRecord.CreationStatus.COMPLETED,
        )
        .filter(
            Q(
                status=BackupTransfer.TransferStatus.PENDING,
                next_attempt_at__isnull=True,
            )
            | Q(
                status=BackupTransfer.TransferStatus.PENDING,
                next_attempt_at__lte=now,
            )
            | Q(
                status=BackupTransfer.TransferStatus.FAILED,
                next_attempt_at__lte=now,
                attempts__lt=max_retries,
            )
            # Uploaded but not yet verified (worker crashed in between):
            # always eligible for the verification-only pass.
            | Q(status=BackupTransfer.TransferStatus.TRANSFERRED),
        )
        .select_related("backup", "destination")
        .order_by("backup__completed_at")
    )
    after = upload_after(destination)
    if after is not None:
        qs = qs.filter(backup__completed_at__gte=after)
    return qs[:limit]


def _reclaim_stale(destination: BackupDestination, *, older_than_minutes: int = 60) -> int:
    """Return crashed mid-upload transfers to PENDING (Drive only).

    The worker holds the ``google-drive-upload`` job lock, so any
    TRANSFERRING row older than the threshold belongs to a dead run.
    The persisted resumable-session state lets the upload continue
    instead of restarting from zero.
    """
    cutoff = timezone.now() - timedelta(minutes=older_than_minutes)
    stale = list(
        BackupTransfer.objects.filter(
            destination=destination,
            status=BackupTransfer.TransferStatus.TRANSFERRING,
            started_at__lt=cutoff,
        )
    )
    for transfer in stale:
        transfer.status = BackupTransfer.TransferStatus.PENDING
        transfer.next_attempt_at = None
        transfer.save(update_fields=["status", "next_attempt_at", "updated_at"])
        log_audit(
            action="GDRIVE_UPLOAD_RESUMED",
            entity=transfer,
            description=(
                f"Reclaimed stalled Google Drive upload of "
                f"{transfer.backup.backup_id} for resume."
            ),
            new_value={"previous_status": "TRANSFERRING"},
        )
    return len(stale)


def _handle_auth_failure(
    destination: BackupDestination,
    connection: GoogleDriveConnection,
    exc: GDriveError,
) -> None:
    """Authorization revoked/expired: mark locally, alert, never delete."""
    connection.is_connected = False
    connection.last_error = str(exc)[:500]
    connection.save(update_fields=["is_connected", "last_error", "updated_at"])
    destination_service.mark_destination_error(
        destination, "Google Drive authorization failed or expired.",
    )
    raise_alert(
        alert_type="DESTINATION_AUTH_FAILED",
        severity="CRITICAL",
        message=(
            "Google Drive authorization failed or expired. Pending cloud "
            "uploads are paused; reconnect the Google account from "
            "Backup destinations. No backup files were deleted."
        ),
        destination=destination,
        dedup_key=f"GDRIVE_AUTH:{destination.pk}",
        notify=True,
    )
    log_audit(
        action="GDRIVE_AUTH_FAILED",
        entity=destination,
        description=(
            "Google Drive authorization failed or expired; cloud uploads "
            "paused until the administrator reconnects."
        ),
        new_value={"error": str(exc)[:300]},
        result_status="FAILURE",
    )


def _record_failure(
    transfer: BackupTransfer, exc: GDriveError | Exception, destination: BackupDestination,
) -> None:
    from core.backups import scrub_error

    reason = scrub_error(str(exc))
    if isinstance(exc, GDriveError) and exc.quota_error:
        raise_alert(
            alert_type="DESTINATION_QUOTA",
            severity="CRITICAL",
            message=(
                f"Google Drive storage quota or rate limit hit while "
                f"uploading {transfer.backup.backup_id}: {reason[:200]}"
            ),
            destination=destination,
            dedup_key=f"GDRIVE_QUOTA:{destination.pk}",
            notify=True,
        )
    transfer_service.handle_failure(transfer, reason)
    if transfer.attempts >= settings.CODEAXIS_BACKUP_MAX_RETRIES:
        raise_alert(
            alert_type="TRANSFER_FAILED",
            severity="CRITICAL",
            message=(
                f"Google Drive upload of {transfer.backup.backup_id} gave up "
                f"after {transfer.attempts} attempt(s): {reason[:200]}"
            ),
            backup=transfer.backup,
            destination=destination,
            dedup_key=f"GDRIVE_GIVE_UP:{transfer.pk}",
            notify=True,
        )


def _save_resume_state(transfer: BackupTransfer, session_url: str, offset: int) -> None:
    meta = dict(transfer.transfer_metadata or {})
    meta["gdrive_session_url"] = session_url
    meta["gdrive_uploaded_bytes"] = offset
    transfer.transfer_metadata = meta
    transfer.save(update_fields=["transfer_metadata", "updated_at"])


def _clear_resume_state(transfer: BackupTransfer) -> None:
    meta = {
        k: v for k, v in (transfer.transfer_metadata or {}).items()
        if not str(k).startswith("gdrive_")
    }
    if meta != (transfer.transfer_metadata or {}):
        transfer.transfer_metadata = meta
        transfer.save(update_fields=["transfer_metadata", "updated_at"])


def _resumable_upload(
    transfer: BackupTransfer,
    *,
    access_token: str,
    path,
    size_bytes: int,
    folder_id: str,
) -> str:
    """Stream the local file to Drive in bounded chunks; returns file id.

    Resumable sessions are persisted on the transfer so an interrupted
    upload continues instead of starting over; the pre-upload lookup in
    :func:`_process_one` guarantees retries never create duplicates.
    """
    chunk_size = int(settings.GOOGLE_DRIVE_UPLOAD_CHUNK_BYTES)
    if chunk_size < 256 * 1024:
        chunk_size = 8 * 1024 * 1024
    chunk_size -= chunk_size % (256 * 1024)

    session_url = str((transfer.transfer_metadata or {}).get("gdrive_session_url") or "")
    offset = 0
    if session_url:
        try:
            offset = gdrive_client.upload_offset(
                session_url, size_bytes=size_bytes, access_token=access_token,
            )
        except GDriveError:
            offset = 0
        if offset <= 0:
            session_url = ""
    if not session_url:
        session_url = gdrive_client.start_resumable_upload(
            access_token,
            filename=transfer.backup.filename,
            size_bytes=size_bytes,
            folder_id=folder_id,
            backup_id=transfer.backup.backup_id,
        )
        offset = 0
        _save_resume_state(transfer, session_url, 0)

    with path.open("rb") as handle:
        handle.seek(offset)
        while offset < size_bytes:
            block = handle.read(min(chunk_size, size_bytes - offset))
            if not block:
                raise GDriveError(
                    "Local backup file ended before the upload completed.",
                    retryable=True,
                )
            status, _headers, body = gdrive_client.put_upload_chunk(
                session_url,
                chunk=block,
                start=offset,
                total=size_bytes,
                access_token=access_token,
            )
            if status in (200, 201):
                try:
                    resource = json.loads(body.decode("utf-8") or "{}")
                except ValueError:
                    resource = {}
                file_id = str(resource.get("id") or "")
                if not file_id:
                    raise GDriveError(
                        "Google confirmed the upload without a file id.",
                        retryable=True,
                    )
                _clear_resume_state(transfer)
                return file_id
            # 308: chunk accepted (or partially) - advance from Google's Range.
            content_range = _headers.get("Content-Range") or ""
            next_offset = offset + len(block)
            if "/" in content_range and "-" in content_range.split("/", 1)[0]:
                try:
                    next_offset = int(content_range.split("/", 1)[0].split("-", 1)[1]) + 1
                except (IndexError, ValueError):
                    pass
            if next_offset <= offset:
                next_offset = offset + len(block)
            offset = next_offset
            handle.seek(offset)
            _save_resume_state(transfer, session_url, offset)

    raise GDriveError(
        "Resumable upload ended without completion.", retryable=True,
    )


def _mark_verified(transfer: BackupTransfer) -> BackupTransfer:
    """Drive-specific verification success (no agent receipt involved)."""
    with transaction.atomic():
        locked = BackupTransfer.objects.select_for_update().get(pk=transfer.pk)
        if locked.status != BackupTransfer.TransferStatus.VERIFIED:
            locked.status = BackupTransfer.TransferStatus.VERIFIED
            locked.verified_at = timezone.now()
            locked.completed_at = locked.completed_at or timezone.now()
            locked.checksum_match = True
            locked.failure_reason = ""
            meta = {
                k: v for k, v in (locked.transfer_metadata or {}).items()
                if not str(k).startswith("gdrive_")
            }
            locked.transfer_metadata = meta
            locked.save(update_fields=[
                "status", "verified_at", "completed_at", "checksum_match",
                "failure_reason", "transfer_metadata", "updated_at",
            ])

    destination = transfer.destination
    destination.last_successful_transfer_at = timezone.now()
    destination.last_sync_at = timezone.now()
    destination.connection_status = BackupDestination.ConnectionStatus.ONLINE
    destination.last_connection_error = ""
    destination.save(update_fields=[
        "last_successful_transfer_at", "last_sync_at",
        "connection_status", "last_connection_error", "updated_at",
    ])

    record = transfer.backup
    remaining = record.transfers.exclude(
        status=BackupTransfer.TransferStatus.VERIFIED,
    ).filter(destination__is_enabled=True).count()
    if remaining == 0:
        record.last_verified_at = timezone.now()
        record.save(update_fields=["last_verified_at"])

    log_audit(
        action="GDRIVE_UPLOAD_VERIFIED",
        entity=locked,
        description=(
            f"Google Drive copy of {record.backup_id} verified "
            "(size + MD5 match)."
        ),
        new_value={
            "file_id": (locked.remote_identifier or "")[:60],
            "size_bytes": locked.transferred_bytes,
        },
    )
    return locked


def _process_one(
    transfer: BackupTransfer,
    *,
    destination: BackupDestination,
    connection: GoogleDriveConnection,
    access_token: str,
    deep_verify: bool,
) -> str:
    """Claim -> upload -> verify one transfer. Returns a result label.

    Transfers already in TRANSFERRED (previous run crashed between
    upload and verification) skip the claim/upload and verify only.
    """
    verification_only = transfer.status == BackupTransfer.TransferStatus.TRANSFERRED
    if not verification_only:
        transfer = transfer_service.claim_transfer(transfer)
    record = transfer.backup
    path = backup_verification.record_path(record)
    if not path.is_file():
        raise GDriveError(f"Local backup file missing: {record.filename}")
    size_bytes = path.stat().st_size
    if record.final_size:
        size_bytes = int(record.final_size)

    if verification_only:
        file_id = transfer.remote_identifier
        if not file_id:
            raise GDriveError("Uploaded transfer has no remote file id.")
    else:
        log_audit(
            action="GDRIVE_UPLOAD_STARTED",
            entity=transfer,
            description=(
                f"Google Drive upload started for {record.backup_id} "
                f"({record.size_display})."
            ),
            new_value={"size_bytes": size_bytes},
        )
        file_id = ""

    local_digest = gdrive_client.local_md5(path)
    folder_id = connection.folder_id
    if not folder_id:
        _ensure_folder(connection, access_token)
        folder_id = connection.folder_id

    if not verification_only:
        # Idempotency: reuse an existing complete copy instead of duplicating.
        existing = gdrive_client.find_backup_file(
            access_token,
            folder_id=folder_id,
            backup_id=record.backup_id,
            filename=record.filename,
        )
        if existing is not None and existing.size == size_bytes:
            file_id = existing.id
        elif existing is not None:
            # Partial/stale app-created copy: remove it, then upload cleanly.
            try:
                gdrive_client.delete_file(access_token, existing.id)
                log_audit(
                    action="GDRIVE_STALE_COPY_REMOVED",
                    entity=transfer,
                    description=(
                        f"Removed incomplete Google Drive copy of "
                        f"{record.backup_id} before re-upload."
                    ),
                    new_value={"file_id": existing.id[:60]},
                )
            except GDriveError:
                pass

        if not file_id:
            file_id = _resumable_upload(
                transfer,
                access_token=access_token,
                path=path,
                size_bytes=size_bytes,
                folder_id=folder_id,
            )

        transfer.remote_identifier = file_id
        transfer_service.mark_transferred(
            transfer, remote_identifier=file_id, bytes_sent=size_bytes,
        )
        log_audit(
            action="GDRIVE_UPLOAD_COMPLETED",
            entity=transfer,
            description=f"Google Drive upload completed for {record.backup_id}.",
            new_value={"file_id": file_id[:60], "size_bytes": size_bytes},
        )

    # Verification: size + Google md5Checksum vs local MD5. The recorded
    # SHA-256 of the stored file remains the primary integrity reference;
    # full remote SHA-256 only via --deep-verify (controlled download).
    meta = gdrive_client.get_file(access_token, file_id)
    problems = []
    if meta.size != size_bytes:
        problems.append(f"size mismatch (remote {meta.size}, local {size_bytes})")
    remote_md5 = (meta.md5_checksum or "").lower()
    if not remote_md5:
        problems.append("Google did not report an md5Checksum")
    elif remote_md5 != local_digest.lower():
        problems.append("MD5 checksum mismatch")

    if not problems and deep_verify:
        remote_sha = gdrive_client.sha256_of_remote(access_token, file_id)
        expected = (record.sha256_encrypted or "").lower()
        if not expected:
            problems.append("no recorded SHA-256 for deep verification")
        elif remote_sha != expected:
            problems.append("remote SHA-256 mismatch after download")

    if problems:
        transfer.refresh_from_db()
        transfer.checksum_match = False
        transfer.save(update_fields=["checksum_match", "updated_at"])
        raise GDriveError(
            "Remote verification failed: " + "; ".join(problems),
            retryable=True,
        )

    _mark_verified(transfer)
    return "verified"


def process_drive_uploads(
    *, deep_verify: bool = False, limit: int = 10,
) -> dict[str, Any]:
    """Worker entry point: upload due Google Drive transfers asynchronously.

    Safe no-op when Google Drive is absent, disabled, unconfigured or
    disconnected - the existing backup system never depends on this.
    """
    summary: dict[str, Any] = {
        "skipped": True,
        "reason": "",
        "processed": 0,
        "verified": 0,
        "failed": 0,
        "deep_verify": deep_verify,
    }

    destination = get_drive_destination()
    if destination is None:
        summary["reason"] = "Google Drive destination is not set up."
        return summary
    if not destination.is_enabled:
        summary["reason"] = "Google Drive backup is disabled."
        return summary
    if not settings_ready():
        summary["reason"] = "Google Drive environment is not configured."
        return summary
    connection = get_connection(destination)
    if connection is None or not connection.is_connected or not connection.has_tokens:
        summary["reason"] = "Google Drive is not connected."
        return summary

    try:
        lock = job_lock("google-drive-upload", ttl_seconds=15 * 60)
    except LockUnavailable:
        summary["reason"] = "A Google Drive upload run is already in progress."
        return summary

    with lock:
        reclaimed = _reclaim_stale(destination)
        if reclaimed:
            summary["reclaimed"] = reclaimed
        try:
            access_token = get_valid_access_token(connection)
        except GDriveError as exc:
            _handle_auth_failure(destination, connection, exc)
            summary["reason"] = str(exc)
            return summary

        transfers = list(_due_transfers(destination, limit=limit))
        summary["skipped"] = False
        for transfer in transfers:
            summary["processed"] += 1
            try:
                result = _process_one(
                    transfer,
                    destination=destination,
                    connection=connection,
                    access_token=access_token,
                    deep_verify=deep_verify,
                )
                if result == "verified":
                    summary["verified"] += 1
            except transfer_service.TransferError as exc:
                summary["failed"] += 1
                summary.setdefault("errors", []).append(str(exc)[:200])
            except GDriveError as exc:
                if exc.auth_error:
                    _handle_auth_failure(destination, connection, exc)
                    summary["reason"] = str(exc)
                    break
                transfer.refresh_from_db()
                _record_failure(transfer, exc, destination)
                summary["failed"] += 1
            except Exception as exc:  # noqa: BLE001 - isolate one transfer from the rest
                from core.backups import scrub_error

                transfer.refresh_from_db()
                _record_failure(
                    transfer,
                    GDriveError(scrub_error(f"{type(exc).__name__}: {exc}"), retryable=True),
                    destination,
                )
                summary["failed"] += 1
    return summary
