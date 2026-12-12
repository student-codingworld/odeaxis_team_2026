"""Agent-facing JSON API for the external Ubuntu synchronization agent.

Authentication: ``Authorization: Bearer <device token>`` on every call.
These endpoints are NOT cookie/session authenticated (hence CSRF-exempt
by design - the bearer token cannot be sent cross-site by a browser).

Security properties:
- token verified with a timing-safe password check against the stored hash;
- revoked/inactive credentials are rejected immediately;
- destination identity comes from the credential, never from the client;
- receipts are validated server-side (checksum, size, timestamp, nonce);
- responses never contain secrets, only backup metadata.
"""
from __future__ import annotations

import json

from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import BackupDestination, BackupRecord, BackupTransfer
from .services import destination_service, transfer_service
from .services.transfer_service import TransferError


class _BadRequest(Exception):
    """Request body failed validation; mapped to HTTP 400."""


def _json_body(request) -> dict:
    raw = request.body.decode("utf-8") if request.body else "{}"
    try:
        data = json.loads(raw or "{}")
    except (ValueError, UnicodeDecodeError) as exc:
        raise _BadRequest("Request body must be valid JSON.") from exc
    if not isinstance(data, dict):
        raise _BadRequest("Request body must be a JSON object.")
    return data


def _bearer(request) -> str:
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return ""


def _auth(request):
    """Return the active device credential or None."""
    token = _bearer(request)
    if not token:
        return None
    return destination_service.find_credential_by_token(token)


def _unauthorized(message: str = "Invalid or missing device credentials.") -> JsonResponse:
    return JsonResponse({"detail": message}, status=401)


def _forbidden(message: str) -> JsonResponse:
    return JsonResponse({"detail": message}, status=403)


@csrf_exempt
@require_http_methods(["POST"])
def agent_enroll(request):
    """Enroll the device: store its SSH public key + first heartbeat."""
    credential = _auth(request)
    if credential is None:
        return _unauthorized()
    try:
        body = _json_body(request)
    except _BadRequest as exc:
        return JsonResponse({"detail": str(exc)}, status=400)
    destination = credential.destination
    if not destination.is_enabled:
        return _forbidden("Destination is disabled.")
    public_key = str(body.get("public_key", "")).strip()
    if public_key:
        try:
            destination_service.set_public_key(destination, public_key)
        except destination_service.DestinationError as exc:
            return JsonResponse({"detail": str(exc)}, status=400)
    destination_service.record_heartbeat(
        destination,
        agent_version=str(body.get("agent_version", "")),
        device_identity=str(body.get("device_identity", "")),
    )
    return JsonResponse({
        "detail": "Enrolled.",
        "destination": str(destination.pk),
        "storage_subpath": destination.config.get("storage_subpath", ""),
        "server_time": timezone.now().isoformat(),
    })


@csrf_exempt
@require_http_methods(["POST"])
def agent_heartbeat(request):
    credential = _auth(request)
    if credential is None:
        return _unauthorized()
    destination = credential.destination
    if not destination.is_enabled:
        return _forbidden("Destination is disabled.")
    try:
        body = _json_body(request)
    except _BadRequest as exc:
        return JsonResponse({"detail": str(exc)}, status=400)
    destination_service.record_heartbeat(
        destination,
        agent_version=str(body.get("agent_version", "")),
        device_identity=str(body.get("device_identity", "")),
    )
    pending = transfer_service.pending_transfers(destination).count()
    return JsonResponse({
        "detail": "ok",
        "pending": pending,
        "server_time": timezone.now().isoformat(),
        "interval_seconds": destination.config.get(
            "interval_seconds", 300
        ),
    })


@csrf_exempt
@require_http_methods(["GET"])
def agent_pending_backups(request):
    """List backups this device should download (metadata only)."""
    credential = _auth(request)
    if credential is None:
        return _unauthorized()
    destination = credential.destination
    if not destination.is_enabled:
        return _forbidden("Destination is disabled.")

    transfers = transfer_service.pending_transfers(destination)
    items = []
    for transfer in transfers:
        record = transfer.backup
        items.append({
            "transfer_id": str(transfer.pk),
            "backup_id": str(record.pk),
            "backup_code": record.backup_id,
            "filename": record.filename,
            "storage_path": record.storage_path,
            "size_bytes": record.final_size,
            "sha256": record.sha256_encrypted,
            "content_kind": record.content_kind,
            "encryption_method": record.encryption_method,
            "created_at": record.created_at.isoformat(),
            "attempts": transfer.attempts,
        })
    return JsonResponse({
        "destination": str(destination.pk),
        "pending": items,
        "count": len(items),
        "server_time": timezone.now().isoformat(),
    })


@csrf_exempt
@require_http_methods(["POST"])
def agent_claim_transfer(request, transfer_id):
    """Mark a transfer as TRANSFERRING (single-worker claim)."""
    credential = _auth(request)
    if credential is None:
        return _unauthorized()
    destination = credential.destination
    transfer = get_object_or_404(
        BackupTransfer, pk=transfer_id, destination=destination,
    )
    try:
        transfer = transfer_service.claim_transfer(transfer)
    except TransferError as exc:
        return JsonResponse({"detail": str(exc)}, status=409)
    return JsonResponse({
        "detail": "claimed",
        "transfer_id": str(transfer.pk),
        "backup_code": transfer.backup.backup_id,
        "filename": transfer.backup.filename,
        "size_bytes": transfer.backup.final_size,
        "sha256": transfer.backup.sha256_encrypted,
    })


@csrf_exempt
@require_http_methods(["POST"])
def agent_submit_receipt(request, transfer_id):
    """Submit a verification receipt; server validates independently."""
    credential = _auth(request)
    if credential is None:
        return _unauthorized()
    destination = credential.destination
    transfer = get_object_or_404(
        BackupTransfer, pk=transfer_id, destination=destination,
    )
    try:
        body = _json_body(request)
    except _BadRequest as exc:
        return JsonResponse({"detail": str(exc)}, status=400)
    try:
        transfer = transfer_service.apply_agent_receipt(
            transfer,
            checksum=str(body.get("checksum", "")),
            size_bytes=int(body.get("size_bytes", -1)),
            nonce=str(body.get("nonce", "")),
            received_at=str(body.get("received_at", "")) or None,
        )
    except TransferError as exc:
        status = 400
        return JsonResponse({"detail": str(exc)}, status=status)
    except (TypeError, ValueError):
        return JsonResponse({"detail": "Invalid receipt payload."}, status=400)
    return JsonResponse({
        "detail": "verified",
        "transfer_id": str(transfer.pk),
        "status": transfer.status,
        "verified_at": transfer.verified_at.isoformat() if transfer.verified_at else None,
    })


@csrf_exempt
@require_http_methods(["POST"])
def agent_report_failure(request, transfer_id):
    """Agent-reported failure (network drop, local disk, etc.)."""
    credential = _auth(request)
    if credential is None:
        return _unauthorized()
    destination = credential.destination
    transfer = get_object_or_404(
        BackupTransfer, pk=transfer_id, destination=destination,
    )
    try:
        body = _json_body(request)
    except _BadRequest as exc:
        return JsonResponse({"detail": str(exc)}, status=400)
    reason = str(body.get("reason", "Agent reported failure."))[:500]
    if transfer.status in (
        BackupTransfer.TransferStatus.PENDING,
        BackupTransfer.TransferStatus.TRANSFERRING,
        BackupTransfer.TransferStatus.FAILED,
    ):
        if transfer.status != BackupTransfer.TransferStatus.TRANSFERRING:
            transfer.attempts += 1
            transfer.save(update_fields=["attempts"])
        transfer_service.handle_failure(transfer, reason)
    return JsonResponse({"detail": "failure recorded."})
