"""Destination registration, device credentials and health monitoring.

Security rules:

- The device bearer token is generated once, displayed once, and stored
  only as a password hash (``make_password``/``check_password``).
- The HMAC shared secret is encrypted at rest with a Fernet key derived
  from SECRET_KEY - never stored in plaintext, never returned by any API.
- The SSH private key is generated ON THE DEVICE and never transmitted
  to or stored on the production server (only the public key is kept).
- Revoking a credential immediately prevents new authenticated agent
  operations; it never deletes existing backup files.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils import timezone

from audit.services import log_audit

from ..models import (
    BackupDestination,
    BackupDeviceCredential,
    BackupRecord,
    BackupTransfer,
)

TOKEN_PREFIX_LENGTH = 8


class DestinationError(RuntimeError):
    """Registration/credential failure; never contains secret material."""


def _fernet():
    from cryptography.fernet import Fernet

    digest = hashlib.sha256(
        ("codeaxis-backup-hmac:" + (settings.SECRET_KEY or "dev")).encode("utf-8")
    ).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def generate_device_token() -> tuple[str, str, str]:
    """Return ``(plaintext_token, token_hash, token_prefix)``.

    The plaintext token is returned exactly once for the operator to
    install on the device; only the hash is persisted.
    """
    token = secrets.token_urlsafe(32)
    return token, make_password(token), token[:TOKEN_PREFIX_LENGTH]


def verify_device_token(token: str, destination: BackupDestination) -> BackupDeviceCredential | None:
    """Timing-safe token check against the destination's credential."""
    if not token:
        return None
    credential = (
        BackupDeviceCredential.objects.filter(
            destination=destination, is_active=True, revoked_at__isnull=True,
        )
        .select_related("destination")
        .first()
    )
    if credential is None:
        return None
    if not check_password(token, credential.token_hash):
        return None
    return credential


def find_credential_by_token(token: str) -> BackupDeviceCredential | None:
    """Resolve any active credential from a bearer token (agent API)."""
    if not token:
        return None
    candidates = BackupDeviceCredential.objects.filter(
        is_active=True, revoked_at__isnull=True,
    ).select_related("destination")
    for credential in candidates:
        if check_password(token, credential.token_hash):
            return credential
    return None


def register_destination(
    *,
    name: str,
    destination_type: str = BackupDestination.DestinationType.SFTP,
    config: dict | None = None,
    created_by=None,
    request=None,
    device_label: str = "",
) -> tuple[BackupDestination, str]:
    """Register a destination and create its device credential.

    Returns ``(destination, plaintext_token)`` - the token is shown once.
    """
    if not name or not name.strip():
        raise DestinationError("Destination name is required.")
    config = dict(config or {})
    if destination_type == BackupDestination.DestinationType.LOCAL:
        if not str(config.get("path", "")).strip():
            raise DestinationError("Local destinations require a 'path' in config.")

    with transaction.atomic():
        destination = BackupDestination.objects.create(
            name=name.strip(),
            destination_type=destination_type,
            config=config,
            is_enabled=True,
            created_by=created_by,
            connection_status=BackupDestination.ConnectionStatus.UNKNOWN,
        )
        token, token_hash, prefix = generate_device_token()
        BackupDeviceCredential.objects.create(
            destination=destination,
            device_label=device_label or name.strip(),
            token_hash=token_hash,
            token_prefix=prefix,
            is_active=True,
        )
        destination.credential_ref = f"device-{destination.pk}"
        destination.save(update_fields=["credential_ref"])

    log_audit(
        action="BACKUP_DESTINATION_REGISTERED",
        request=request,
        user=created_by,
        entity=destination,
        description=(
            f"Backup destination '{destination.name}' registered "
            f"({destination.get_destination_type_display()})."
        ),
        new_value={
            "name": destination.name,
            "destination_type": destination_type,
            "device_label": device_label,
        },
    )
    return destination, token


def set_public_key(destination: BackupDestination, public_key: str) -> None:
    """Store the device SSH public key (enrollment step)."""
    key = (public_key or "").strip()
    if key and not (
        key.startswith("ssh-") or key.startswith("ecdsa-") or key.startswith("sk-")
    ):
        raise DestinationError("That does not look like an SSH public key.")
    if len(key) > 4096:
        raise DestinationError("SSH public key is too long.")
    credential = BackupDeviceCredential.objects.filter(
        destination=destination,
    ).first()
    if credential is None:
        raise DestinationError("No device credential for this destination.")
    credential.public_key = key
    if credential.enrolled_at is None:
        credential.enrolled_at = timezone.now()
    credential.save(update_fields=["public_key", "enrolled_at"])
    log_audit(
        action="BACKUP_DEVICE_ENROLLED",
        entity=destination,
        description=f"SSH public key enrolled for destination '{destination.name}'.",
        new_value={"key_type": key.split()[0] if key else ""},
    )


def rotate_token(destination: BackupDestination, *, request=None) -> str:
    """Issue a new device token; the old one stops working immediately."""
    token, token_hash, prefix = generate_device_token()
    credential = BackupDeviceCredential.objects.filter(
        destination=destination,
    ).first()
    if credential is None:
        raise DestinationError("No device credential for this destination.")
    credential.token_hash = token_hash
    credential.token_prefix = prefix
    credential.save(update_fields=["token_hash", "token_prefix"])
    log_audit(
        action="BACKUP_DEVICE_TOKEN_ROTATED",
        request=request,
        entity=destination,
        description=f"Device token rotated for destination '{destination.name}'.",
    )
    return token


def revoke_credential(destination: BackupDestination, *, request=None) -> None:
    """Revoke the device credential (blocks new authenticated transfers)."""
    credential = BackupDeviceCredential.objects.filter(
        destination=destination,
    ).first()
    if credential is None:
        raise DestinationError("No device credential for this destination.")
    credential.is_active = False
    credential.revoked_at = timezone.now()
    credential.save(update_fields=["is_active", "revoked_at"])
    log_audit(
        action="BACKUP_DEVICE_CREDENTIAL_REVOKED",
        request=request,
        entity=destination,
        description=f"Device credential revoked for '{destination.name}'.",
        new_value={"destination": destination.name},
    )


def set_destination_enabled(
    destination: BackupDestination, enabled: bool, *, request=None, user=None
) -> dict:
    """Enable/disable a destination with pending-transfer safeguards.

    Disabling never deletes files; when transfers are still pending the
    caller receives a ``warning`` the UI must confirm.
    """
    pending = destination.transfers.filter(
        status=BackupTransfer.TransferStatus.PENDING,
        backup__creation_status=BackupRecord.CreationStatus.COMPLETED,
    ).count()
    if not enabled and pending:
        return {
            "ok": False,
            "warning": (
                f"'{destination.name}' still has {pending} pending transfer(s). "
                "Disabling it now will pause those copies; existing verified "
                "recovery files are not deleted."
            ),
            "pending": pending,
        }
    destination.is_enabled = enabled
    destination.save(update_fields=["is_enabled", "updated_at"])
    log_audit(
        action="BACKUP_DESTINATION_ENABLED" if enabled else "BACKUP_DESTINATION_DISABLED",
        request=request,
        user=user,
        entity=destination,
        description=(
            f"Backup destination '{destination.name}' "
            f"{'enabled' if enabled else 'disabled'}."
        ),
        new_value={"is_enabled": enabled},
    )
    return {"ok": True, "warning": "", "pending": pending}


def record_heartbeat(
    destination: BackupDestination,
    *,
    agent_version: str = "",
    device_identity: str = "",
    pending_count: int | None = None,
) -> None:
    destination.last_heartbeat = timezone.now()
    destination.connection_status = BackupDestination.ConnectionStatus.ONLINE
    destination.last_connection_error = ""
    fields = ["last_heartbeat", "connection_status", "last_connection_error"]
    if agent_version:
        destination.agent_version = agent_version[:40]
        fields.append("agent_version")
    if device_identity:
        destination.device_identity = device_identity[:200]
        fields.append("device_identity")
    destination.save(update_fields=fields)

    credential = BackupDeviceCredential.objects.filter(
        destination=destination,
    ).first()
    if credential is not None:
        credential.last_seen_at = timezone.now()
        credential.save(update_fields=["last_seen_at"])


def mark_destination_error(destination: BackupDestination, error: str) -> None:
    from core.backups import scrub_error

    destination.connection_status = BackupDestination.ConnectionStatus.ERROR
    destination.last_connection_error = scrub_error(error)[:2000]
    destination.save(update_fields=[
        "connection_status", "last_connection_error",
    ])


def device_health(destination: BackupDestination) -> dict:
    """Dashboard health view for one destination (no secrets)."""
    timeout = settings.CODEAXIS_BACKUP_DEVICE_HEARTBEAT_TIMEOUT
    age = destination.heartbeat_age_seconds()
    if age is None:
        online = False
        state = "never_seen"
    elif age <= timeout:
        online = True
        state = "online"
    elif age <= timeout * 4:
        online = False
        state = "stale"
    else:
        online = False
        state = "offline"
    pending = destination.transfers.filter(
        status=BackupTransfer.TransferStatus.PENDING,
    ).count()
    failed = destination.transfers.filter(
        status=BackupTransfer.TransferStatus.FAILED,
    ).count()
    verified = destination.transfers.filter(
        status=BackupTransfer.TransferStatus.VERIFIED,
    ).count()
    return {
        "online": online,
        "state": state,
        "heartbeat_age_seconds": int(age) if age is not None else None,
        "pending": pending,
        "failed": failed,
        "verified": verified,
        "agent_version": destination.agent_version,
        "last_heartbeat": destination.last_heartbeat,
        "last_successful_transfer": destination.last_successful_transfer_at,
    }


def fleet_health() -> dict:
    """Aggregate device health for the dashboard.

    Agent-managed destinations only: the Google Drive destination has no
    device heartbeat and is reported separately by ``gdrive_service``.
    """
    destinations = list(
        BackupDestination.objects.exclude(
            destination_type=BackupDestination.DestinationType.GOOGLE_DRIVE,
        )
    )
    timeout = settings.CODEAXIS_BACKUP_DEVICE_HEARTBEAT_TIMEOUT
    online = 0
    for d in destinations:
        age = d.heartbeat_age_seconds()
        if age is not None and age <= timeout:
            online += 1
    return {
        "total": len(destinations),
        "online": online,
        "offline": max(len(destinations) - online, 0),
        "enabled": sum(1 for d in destinations if d.is_enabled),
        "heartbeat_timeout_seconds": timeout,
    }


def stale_destinations() -> list[BackupDestination]:
    """Enabled agent destinations whose heartbeat exceeded the threshold."""
    timeout = settings.CODEAXIS_BACKUP_DEVICE_HEARTBEAT_TIMEOUT
    cutoff = timezone.now() - timedelta(seconds=timeout)
    return [
        d
        for d in BackupDestination.objects.filter(is_enabled=True).exclude(
            destination_type=BackupDestination.DestinationType.GOOGLE_DRIVE,
        )
        if d.last_heartbeat is None or d.last_heartbeat < cutoff
    ]
