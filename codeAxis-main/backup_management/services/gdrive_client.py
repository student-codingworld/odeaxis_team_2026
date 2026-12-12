"""Low-level Google Drive API + OAuth 2.0 client (stdlib only).

Design constraints:

- Uses ``urllib.request`` only - no new third-party dependencies
  (consistent with ``payments.services`` and the backup agent).
- Never loads a whole backup file into memory: resumable uploads send
  bounded chunks read from disk; deep verification streams the remote
  file through SHA-256.
- Never logs or embeds tokens/client secrets in exception messages.
- All network calls carry explicit timeouts so a hung Google endpoint
  can never block a worker indefinitely.

Public entry points raise :class:`GDriveError` with safe messages and
boolean markers (``auth_error`` / ``quota_error`` / ``retryable``) so
the service layer can react without string matching.
"""
from __future__ import annotations

import base64
import hashlib
import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
DRIVE_API = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD_API = "https://www.googleapis.com/upload/drive/v3"

USER_AGENT = "CodeAxis-Backup/1.0"
DEFAULT_TIMEOUT = 30
UPLOAD_TIMEOUT = 120

BACKUP_ID_PROPERTY = "codeaxis_backup_id"


class GDriveError(RuntimeError):
    """A Google API/OAuth failure; message never contains secrets."""

    def __init__(
        self,
        message: str,
        *,
        auth_error: bool = False,
        quota_error: bool = False,
        retryable: bool = False,
        status: int = 0,
    ) -> None:
        super().__init__(message)
        self.auth_error = auth_error
        self.quota_error = quota_error
        self.retryable = retryable
        self.status = status


@dataclass(frozen=True)
class DriveFile:
    id: str
    name: str = ""
    size: int = 0
    md5_checksum: str = ""
    mime_type: str = ""


def _scrub(text: str) -> str:
    """Best-effort removal of token-like material from upstream messages."""
    out = text
    for marker in ("access_token=", "refresh_token=", "client_secret=", "code="):
        while marker in out:
            head, _, tail = out.partition(marker)
            value, sep, rest = tail.partition("&")
            del value
            out = f"{head}{marker}[redacted]{sep}{rest}"
    return out


def _parse_error_body(raw: bytes) -> str:
    try:
        payload = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return ""
    err = payload.get("error", {})
    if isinstance(err, dict):
        parts = [str(err.get("status", "")), str(err.get("message", ""))]
        return ": ".join(p for p in parts if p)
    if isinstance(err, str):
        desc = str(payload.get("error_description", ""))
        return f"{err}: {desc}" if desc else err
    return ""


def _http(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> tuple[int, dict[str, str], bytes]:
    """Perform one HTTP request. Returns ``(status, headers, body)``.

    308 (resumable "resume incomplete") is returned as a normal
    response; every other non-2xx status raises :class:`GDriveError`
    with classification flags. Network/timeout failures raise
    retryable errors.
    """
    request_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed Google endpoints
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:  # 4xx / 5xx / 308
        raw = exc.read() if hasattr(exc, "read") else b""
        status = exc.code
        hdrs = dict(exc.headers.items()) if exc.headers else {}
        if status == 308:
            return status, hdrs, raw
        detail = _scrub(_parse_error_body(raw) or str(exc.reason or ""))
        lowered = detail.lower()
        quota_error = status in (403, 429) and any(
            token in lowered
            for token in ("quota", "ratelimit", "rate limit", "userratelimit")
        )
        auth_error = not quota_error and (
            status == 401
            or (status == 403 and any(t in lowered for t in ("invalid", "unauthorized", "permission")))
        )
        retryable = status == 429 or 500 <= status <= 599
        raise GDriveError(
            f"Google API request failed (HTTP {status}): {detail[:400]}",
            auth_error=auth_error,
            quota_error=quota_error,
            retryable=retryable,
            status=status,
        ) from None
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        raise GDriveError(
            f"Could not reach Google: {type(exc).__name__}.",
            retryable=True,
        ) from None


def _json(data: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(data.decode("utf-8") or "{}")
    except ValueError as exc:
        raise GDriveError("Google returned an unreadable response.") from exc
    if not isinstance(payload, dict):
        raise GDriveError("Google returned an unexpected response.")
    return payload


def _bearer(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


# --- OAuth 2.0 --------------------------------------------------------------


def build_authorization_url(
    *,
    client_id: str,
    redirect_uri: str,
    scopes: list[str] | tuple[str, ...],
    state: str,
    code_challenge: str,
) -> str:
    """Authorization-code URL with PKCE (S256) and offline access."""
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes),
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "consent select_account",
    }
    return f"{AUTHORIZE_URL}?{urllib.parse.urlencode(params)}"


def pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def exchange_code(
    *,
    code: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    code_verifier: str,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Exchange the authorization code for tokens (includes id_token claims)."""
    body = urllib.parse.urlencode(
        {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        }
    ).encode("ascii")
    _, _, raw = _http(
        "POST", TOKEN_URL,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data=body, timeout=timeout,
    )
    payload = _json(raw)
    if not payload.get("access_token"):
        raise GDriveError("Google did not return an access token.", auth_error=True)
    payload.setdefault("claims", _decode_id_token(payload.get("id_token", "")))
    return payload


def refresh_access_token(
    *,
    refresh_token: str,
    client_id: str,
    client_secret: str,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    body = urllib.parse.urlencode(
        {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "client_secret": client_secret,
        }
    ).encode("ascii")
    try:
        _, _, raw = _http(
            "POST", TOKEN_URL,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data=body, timeout=timeout,
        )
    except GDriveError as exc:
        if exc.status in (400, 401, 403):
            raise GDriveError(
                "Google rejected the stored credentials; the connection "
                "must be re-authorized.",
                auth_error=True, status=exc.status,
            ) from None
        raise
    payload = _json(raw)
    if not payload.get("access_token"):
        raise GDriveError(
            "Google did not return a refreshed access token.", auth_error=True,
        )
    return payload


def revoke_token(token: str, *, timeout: int = DEFAULT_TIMEOUT) -> bool:
    """Best-effort token revocation; never raises."""
    if not token:
        return False
    try:
        body = urllib.parse.urlencode({"token": token}).encode("ascii")
        status, _, _ = _http(
            "POST", REVOKE_URL,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data=body, timeout=timeout,
        )
        return 200 <= status < 300
    except GDriveError:
        return False


def _decode_id_token(id_token: str) -> dict[str, str]:
    """Decode claims from a token received directly over TLS from Google."""
    if not id_token or id_token.count(".") < 2:
        return {}
    try:
        payload_b64 = id_token.split(".")[1]
        payload_b64 += "=" * (-len(payload_b64) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload_b64))
    except (ValueError, TypeError):
        return {}
    if not isinstance(claims, dict):
        return {}
    return {
        "email": str(claims.get("email", "")),
        "name": str(claims.get("name", "")),
    }


# --- Drive API --------------------------------------------------------------


def _file_from_resource(resource: dict[str, Any]) -> DriveFile:
    try:
        size = int(resource.get("size") or 0)
    except (TypeError, ValueError):
        size = 0
    return DriveFile(
        id=str(resource.get("id") or ""),
        name=str(resource.get("name") or ""),
        size=size,
        md5_checksum=str(resource.get("md5Checksum") or ""),
        mime_type=str(resource.get("mimeType") or ""),
    )


def list_files(
    access_token: str, *, query: str = "", fields: str = "", page_size: int = 100,
    timeout: int = DEFAULT_TIMEOUT,
) -> list[DriveFile]:
    params: dict[str, str] = {"pageSize": str(page_size)}
    if query:
        params["q"] = query
    params["fields"] = fields or (
        "files(id,name,size,md5Checksum,mimeType,appProperties),nextPageToken"
    )
    url = f"{DRIVE_API}/files?{urllib.parse.urlencode(params)}"
    _, _, raw = _http("GET", url, headers=_bearer(access_token), timeout=timeout)
    payload = _json(raw)
    files = payload.get("files") or []
    return [_file_from_resource(f) for f in files if isinstance(f, dict)]


def get_file(
    access_token: str, file_id: str, *, fields: str = "", timeout: int = DEFAULT_TIMEOUT,
) -> DriveFile:
    fields = fields or "id,name,size,md5Checksum,mimeType,appProperties"
    url = (
        f"{DRIVE_API}/files/{urllib.parse.quote(file_id, safe='')}"
        f"?{urllib.parse.urlencode({'fields': fields})}"
    )
    _, _, raw = _http("GET", url, headers=_bearer(access_token), timeout=timeout)
    return _file_from_resource(_json(raw))


def delete_file(access_token: str, file_id: str, *, timeout: int = DEFAULT_TIMEOUT) -> None:
    url = f"{DRIVE_API}/files/{urllib.parse.quote(file_id, safe='')}"
    _http("DELETE", url, headers=_bearer(access_token), timeout=timeout)


def create_folder(
    access_token: str, name: str, *, parent_id: str = "", timeout: int = DEFAULT_TIMEOUT,
) -> DriveFile:
    body: dict[str, Any] = {
        "name": name,
        "mimeType": "application/vnd.google-apps.folder",
    }
    if parent_id:
        body["parents"] = [parent_id]
    _, _, raw = _http(
        "POST", f"{DRIVE_API}/files?{urllib.parse.urlencode({'fields': 'id,name'})}",
        headers={**_bearer(access_token), "Content-Type": "application/json"},
        data=json.dumps(body).encode("utf-8"),
        timeout=timeout,
    )
    resource = _json(raw)
    return DriveFile(id=str(resource.get("id") or ""), name=str(resource.get("name") or name))


def find_folder(access_token: str, name: str, *, timeout: int = DEFAULT_TIMEOUT) -> DriveFile | None:
    query = (
        f"name = '{_escape_query(name)}' and mimeType = "
        "'application/vnd.google-apps.folder' and trashed = false"
    )
    files = list_files(access_token, query=query, page_size=5, timeout=timeout)
    return files[0] if files else None


def find_backup_file(
    access_token: str, *, folder_id: str, backup_id: str, filename: str,
    timeout: int = DEFAULT_TIMEOUT,
) -> DriveFile | None:
    """Locate a previously uploaded copy of this backup (idempotency)."""
    query = (
        f"'{_escape_query(folder_id)}' in parents and trashed = false and "
        f"(name = '{_escape_query(filename)}' or "
        f"properties has {{ key='{BACKUP_ID_PROPERTY}' and "
        f"value='{_escape_query(backup_id)}' }})"
    )
    files = list_files(
        access_token, query=query,
        fields="files(id,name,size,md5Checksum,appProperties)",
        page_size=10, timeout=timeout,
    )
    for candidate in files:
        if candidate.name == filename:
            return candidate
    return files[0] if files else None


def _escape_query(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def start_resumable_upload(
    access_token: str,
    *,
    filename: str,
    size_bytes: int,
    folder_id: str,
    backup_id: str,
    content_type: str = "application/octet-stream",
    timeout: int = DEFAULT_TIMEOUT,
) -> str:
    """Open a resumable session; returns the session URL (not a secret)."""
    metadata: dict[str, Any] = {
        "name": filename,
        "appProperties": {BACKUP_ID_PROPERTY: backup_id},
    }
    if folder_id:
        metadata["parents"] = [folder_id]
    url = (
        f"{DRIVE_UPLOAD_API}/files?"
        + urllib.parse.urlencode(
            {"uploadType": "resumable", "fields": "id,name,size,md5Checksum"},
        )
    )
    headers = {
        **_bearer(access_token),
        "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Type": content_type,
        "X-Upload-Content-Length": str(size_bytes),
    }
    status, resp_headers, _ = _http(
        "POST", url, headers=headers,
        data=json.dumps(metadata).encode("utf-8"), timeout=timeout,
    )
    session = resp_headers.get("Location") or resp_headers.get("location") or ""
    if not (200 <= status < 300) or not session:
        raise GDriveError(
            "Google did not start a resumable upload session.", retryable=True,
        )
    return session


def upload_offset(
    session_url: str, *, size_bytes: int, access_token: str, timeout: int = UPLOAD_TIMEOUT,
) -> int:
    """Query how many bytes Google already has for this session.

    Returns 0 when the session is unknown/expired (caller restarts) and
    ``size_bytes`` when the upload already completed.
    """
    status, resp_headers, _ = _http(
        "PUT", session_url,
        headers={
            **_bearer(access_token),
            "Content-Range": f"bytes */{size_bytes}",
            "Content-Length": "0",
        },
        data=b"", timeout=timeout,
    )
    if status == 308:
        content_range = resp_headers.get("Content-Range") or ""
        # Format: "bytes start-end/total"
        try:
            received = content_range.split("/", 1)[0].split("-", 1)[1]
            return int(received) + 1
        except (IndexError, ValueError):
            return 0
    if status in (200, 201):
        return size_bytes
    return 0


def put_upload_chunk(
    session_url: str,
    *,
    chunk: bytes,
    start: int,
    total: int,
    access_token: str,
    timeout: int = UPLOAD_TIMEOUT,
) -> tuple[int, dict[str, str], bytes]:
    """Send one chunk. Returns ``(status, headers, body)``.

    308 means "more to send"; 200/201 means the upload completed and
    the body carries the finished file resource.
    """
    end = start + len(chunk) - 1
    headers = {
        **_bearer(access_token),
        "Content-Length": str(len(chunk)),
        "Content-Range": f"bytes {start}-{end}/{total}",
        "Content-Type": "application/octet-stream",
    }
    return _http("PUT", session_url, headers=headers, data=chunk, timeout=timeout)


def download_stream(
    access_token: str, file_id: str, *, chunk_size: int = 1024 * 1024,
    timeout: int = UPLOAD_TIMEOUT,
) -> Iterator[bytes]:
    """Stream a remote file body in chunks (for deep SHA-256 verification)."""
    url = f"{DRIVE_API}/files/{urllib.parse.quote(file_id, safe='')}?alt=media"
    req = urllib.request.Request(
        url, headers={**_bearer(access_token), "User-Agent": USER_AGENT}, method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            while True:
                block = resp.read(chunk_size)
                if not block:
                    break
                yield block
    except urllib.error.HTTPError as exc:
        raw = exc.read() if hasattr(exc, "read") else b""
        detail = _scrub(_parse_error_body(raw))
        raise GDriveError(
            f"Remote download failed (HTTP {exc.code}): {detail[:300]}",
            auth_error=exc.code == 401,
            retryable=exc.code == 429 or 500 <= exc.code <= 599,
            status=exc.code,
        ) from None
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        raise GDriveError(
            f"Remote download interrupted: {type(exc).__name__}.", retryable=True,
        ) from None


def sha256_of_remote(
    access_token: str, file_id: str, *, on_bytes: Callable[[int], None] | None = None,
) -> str:
    digest = hashlib.sha256()
    for block in download_stream(access_token, file_id):
        digest.update(block)
        if on_bytes:
            on_bytes(len(block))
    return digest.hexdigest()


def test_ping(access_token: str, *, timeout: int = DEFAULT_TIMEOUT) -> str:
    """Cheap authenticated call proving the connection works."""
    files = list_files(
        access_token, query="trashed = false", page_size=1, timeout=timeout,
    )
    return f"OK ({len(files)} file(s) visible to this app)"


def local_md5(path: Path, *, on_bytes: Callable[[int], None] | None = None) -> str:
    digest = hashlib.md5()  # noqa: S324 - compared against Google's md5Checksum
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
            if on_bytes:
                on_bytes(len(block))
    return digest.hexdigest()
