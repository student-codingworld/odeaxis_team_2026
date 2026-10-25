"""Backup orchestration: PostgreSQL dumps, media archives, retention,
remote upload and integrity verification (Phase 14).

Design rules:

- configuration comes from settings/env only (see BACKUPS.md);
- credentials (PGPASSWORD, upload token) never appear in records,
  status output or error text - ``scrub_error`` strips them;
- when a remote upload is configured the artifact is staged locally,
  uploaded, and the staged file is removed ONLY after a successful
  upload; on failure it is preserved for retry and reporting;
- the schedule is computed timezone-aware (default 02:00
  Asia/Kolkata), so a UTC host still fires at the same local time
  (equivalent to 20:30 UTC of the previous day).

Injection points: ``run_backup`` accepts ``dumper``/``uploader``
callables so tests never shell out to pg_dump or the network.
"""
from __future__ import annotations

import gzip
import hashlib
import http.client
import hmac
import re
import shutil
import socket
import ssl
import subprocess
import tarfile
import zlib
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

from .models import BackupRecord


class BackupError(RuntimeError):
    """A backup step failed; message is already scrubbed of secrets."""


# --- configuration ----------------------------------------------------------


@dataclass(frozen=True)
class BackupConfig:
    enabled: bool
    staging_dir: Path
    upload_url: str
    upload_token: str
    allow_insecure_upload: bool
    delete_after_upload: bool
    db_retention_days: int
    media_retention_days: int
    timeout_seconds: int
    schedule_time: str
    timezone_name: str


def load_config() -> BackupConfig:
    return BackupConfig(
        enabled=settings.BACKUP_ENABLED,
        staging_dir=Path(settings.BACKUP_STAGING_DIR),
        upload_url=settings.BACKUP_UPLOAD_URL,
        upload_token=settings.BACKUP_UPLOAD_TOKEN,
        allow_insecure_upload=settings.BACKUP_ALLOW_INSECURE_UPLOAD,
        delete_after_upload=settings.BACKUP_DELETE_AFTER_UPLOAD,
        db_retention_days=settings.BACKUP_DB_RETENTION_DAYS,
        media_retention_days=settings.BACKUP_MEDIA_RETENTION_DAYS,
        timeout_seconds=settings.BACKUP_TIMEOUT_SECONDS,
        schedule_time=settings.BACKUP_SCHEDULE_TIME,
        timezone_name=settings.BACKUP_TIMEZONE,
    )


# --- secret scrubbing -------------------------------------------------------

_URL_CREDENTIALS = re.compile(r"://[^/@\s]+@")


def scrub_error(text: str, *, token: str = "") -> str:
    """Strip credentials and tokens from free-form error text."""
    cleaned = (text or "").strip()
    if token:
        cleaned = cleaned.replace(token, "***redacted***")
    cleaned = _URL_CREDENTIALS.sub("://***:***@", cleaned)
    cleaned = re.sub(
        r"(?i)(token|authorization|password|passwd|secret)\s*[=:]\s*(?:bearer\s+)?\S+",
        r"\1=***redacted***",
        cleaned,
    )
    return cleaned[:2000]


def upload_host_label(url: str) -> str:
    """Destination label without credentials, query string or token."""
    if not url:
        return "local"
    parts = urlsplit(url)
    if not parts.scheme or not parts.hostname:
        return "local"
    host = parts.hostname
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    try:
        port = f":{parts.port}" if parts.port else ""
    except ValueError:
        port = ""
    return f"{parts.scheme}://{host}{port}{parts.path}"


# --- schedule (timezone-aware) ---------------------------------------------


def parse_schedule_time(value: str) -> time:
    hour, minute = (int(part) for part in value.split(":", 1))
    return time(hour=hour, minute=minute)


def next_run_after(after: datetime, tz_name: str, schedule_time: str) -> datetime:
    """Next occurrence of ``schedule_time`` in ``tz_name`` strictly after ``after``.

    ``after`` may be aware in any timezone; the result is aware in
    ``tz_name``. This is what makes a UTC host fire at 02:00
    Asia/Kolkata (= 20:30 UTC the previous day).
    """
    tz = ZoneInfo(tz_name)
    local = after.astimezone(tz)
    target_date = local.date()
    candidate = datetime.combine(target_date, parse_schedule_time(schedule_time), tzinfo=tz)
    if candidate <= local:
        candidate = datetime.combine(
            target_date + timedelta(days=1), parse_schedule_time(schedule_time), tzinfo=tz
        )
    return candidate


def seconds_until_next_run(now: datetime, tz_name: str, schedule_time: str) -> float:
    return (next_run_after(now, tz_name, schedule_time) - now.astimezone(
        ZoneInfo(tz_name)
    )).total_seconds()


# --- artifact creation ------------------------------------------------------


def _pg_env(db: dict) -> dict:
    env = {
        "PGHOST": str(db.get("HOST") or ""),
        "PGPORT": str(db.get("PORT") or ""),
        "PGUSER": str(db.get("USER") or ""),
        "PGPASSWORD": str(db.get("PASSWORD") or ""),
        "PGDATABASE": str(db.get("NAME") or ""),
        "PGSSLMODE": str((db.get("OPTIONS") or {}).get("sslmode", "")),
    }
    return {k: v for k, v in env.items() if v}


def dump_database(dest_path: Path, *, timeout_seconds: int = 3600) -> None:
    """Stream ``pg_dump`` (plain SQL) into a gzip file at ``dest_path``."""
    db = settings.DATABASES["default"]
    if db.get("ENGINE") != "django.db.backends.postgresql":
        raise BackupError("Backups require the PostgreSQL engine.")
    cmd = ["pg_dump", "--no-owner", "--no-privileges"]
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={**__import__("os").environ, **_pg_env(db)},
        )
    except FileNotFoundError as exc:
        raise BackupError("pg_dump client tool is not installed.") from exc
    try:
        with gzip.open(dest_path, "wb") as gz:
            assert proc.stdout is not None
            shutil.copyfileobj(proc.stdout, gz)
        stderr = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
        returncode = proc.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        proc.wait()
        raise BackupError("pg_dump timed out.") from exc
    except Exception:
        proc.kill()
        proc.wait()
        raise
    if returncode != 0:
        try:
            dest_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise BackupError(scrub_error(stderr or f"pg_dump exited {returncode}"))


def archive_media(dest_path: Path, media_root: Path) -> None:
    """Create a tar.gz of the whole media tree (empty tree is fine)."""
    if not media_root.exists():
        raise BackupError(f"MEDIA_ROOT does not exist: {media_root}")
    with tarfile.open(dest_path, "w:gz") as tar:
        tar.add(media_root, arcname="media")


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


# --- upload -----------------------------------------------------------------


def http_upload(path: Path, config: BackupConfig) -> None:
    """PUT the artifact to ``BACKUP_UPLOAD_URL`` over HTTP(S).

    Streams the body; raises BackupError on any non-2xx response.
    Credentials travel only in headers and are never echoed back.
    """
    url = config.upload_url
    if not url:
        raise BackupError("BACKUP_UPLOAD_URL is not configured.")
    if not url.startswith("https://") and not config.allow_insecure_upload:
        raise BackupError("Refusing non-HTTPS backup upload URL.")
    parts = urlsplit(url)
    if parts.scheme == "https":
        connection = http.client.HTTPSConnection(
            parts.hostname,
            parts.port or 443,
            timeout=config.timeout_seconds,
            context=ssl.create_default_context(),
        )
    else:
        connection = http.client.HTTPConnection(
            parts.hostname, parts.port or 80, timeout=config.timeout_seconds
        )
    target = parts.path or "/"
    if parts.query:
        target = f"{target}?{parts.query}"
    try:
        connection.putrequest("PUT", target)
        connection.putheader("Content-Type", "application/octet-stream")
        connection.putheader("Content-Length", str(path.stat().st_size))
        connection.putheader("User-Agent", "codeaxis-backup/1.0")
        if config.upload_token:
            connection.putheader("Authorization", f"Bearer {config.upload_token}")
        connection.endheaders()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                connection.send(chunk)
        response = connection.getresponse()
        body = response.read(500).decode("utf-8", "replace")
        status = response.status
    except (OSError, socket.timeout, http.client.HTTPException) as exc:
        raise BackupError(scrub_error(str(exc), token=config.upload_token)) from exc
    finally:
        connection.close()
    if not 200 <= status < 300:
        raise BackupError(
            scrub_error(
                f"Upload failed with HTTP {status}: {body}", token=config.upload_token
            )
        )


# --- retention --------------------------------------------------------------


def apply_retention(kind: str, config: BackupConfig) -> list[Path]:
    """Delete local artifacts older than the configured retention.

    Records themselves are kept as metadata history; only files go.
    Returns the paths removed.
    """
    days = (
        config.db_retention_days
        if kind == BackupRecord.Kind.DATABASE
        else config.media_retention_days
    )
    if days < 0:
        return []
    cutoff = timezone.now() - timedelta(days=days)
    removed: list[Path] = []
    stale = BackupRecord.objects.filter(kind=kind, created_at__lt=cutoff)
    for record in stale:
        if not record.filename:
            continue
        path = config.staging_dir / record.filename
        try:
            if path.is_file():
                path.unlink()
                removed.append(path)
        except OSError:
            continue
    return removed


# --- orchestration ----------------------------------------------------------

Dumper = Callable[[Path], None]
Uploader = Callable[[Path, BackupConfig], None]


def _timestamp_slug() -> str:
    return timezone.localtime().strftime("%Y%m%d-%H%M%S-%f")


def _artifact_name(kind: str) -> str:
    suffix = "sql.gz" if kind == BackupRecord.Kind.DATABASE else "tar.gz"
    return f"codeaxis-{kind}-{_timestamp_slug()}.{suffix}"


def _create_artifact(kind: str, path: Path, config: BackupConfig) -> None:
    if kind == BackupRecord.Kind.DATABASE:
        dump_database(path, timeout_seconds=config.timeout_seconds)
    elif kind == BackupRecord.Kind.MEDIA:
        archive_media(path, Path(settings.MEDIA_ROOT))
    else:
        raise BackupError(f"Unknown backup kind: {kind}")


def run_backup(
    kind: str,
    *,
    dumper: Dumper | None = None,
    uploader: Uploader | None = None,
) -> BackupRecord:
    """Run one backup end to end and persist a BackupRecord.

    On failure a FAILED record is stored and ``BackupError`` raised;
    staged artifacts are preserved so the run can be retried.
    """
    config = load_config()
    started = timezone.now()
    config.staging_dir.mkdir(parents=True, exist_ok=True)
    name = _artifact_name(kind)
    path = config.staging_dir / name

    def _fail(message: str) -> BackupRecord:
        record = BackupRecord.objects.create(
            kind=kind,
            status=BackupRecord.Status.FAILED,
            filename=name,
            size_bytes=path.stat().st_size if path.exists() else None,
            sha256="",
            destination=upload_host_label(config.upload_url),
            error=scrub_error(message, token=config.upload_token),
            started_at=started,
            finished_at=timezone.now(),
        )
        raise BackupError(scrub_error(message, token=config.upload_token))

    try:
        if dumper is not None:
            if kind != BackupRecord.Kind.DATABASE:
                raise BackupError("Dumper injection only applies to database backups.")
            dumper(path)
        else:
            _create_artifact(kind, path, config)
        digest = sha256_of(path)
        size = path.stat().st_size
    except BackupError as exc:
        _fail(str(exc))
    except Exception as exc:  # unexpected - still recorded, still scrubbed
        _fail(f"{type(exc).__name__}: {exc}")

    destination = "local"
    if config.upload_url:
        do_upload = uploader or http_upload
        try:
            do_upload(path, config)
        except BackupError as exc:
            # Preserve the staged artifact; report the failure.
            _fail(f"Upload failed; staged file preserved at '{path}': {exc}")
        except Exception as exc:
            _fail(
                f"Upload failed; staged file preserved at '{path}': "
                f"{type(exc).__name__}: {exc}"
            )
        destination = upload_host_label(config.upload_url)
        if config.delete_after_upload:
            try:
                path.unlink()
            except OSError as exc:
                raise BackupError(
                    scrub_error(
                        f"Upload succeeded but staged file could not be removed: {exc}",
                        token=config.upload_token,
                    )
                ) from exc

    record = BackupRecord.objects.create(
        kind=kind,
        status=BackupRecord.Status.SUCCESS,
        filename=name,
        size_bytes=size,
        sha256=digest,
        destination=destination,
        error="",
        started_at=started,
        finished_at=timezone.now(),
    )
    apply_retention(kind, config)
    return record


# --- verification -----------------------------------------------------------


def verify_artifact(path: Path, kind: str) -> Iterable[str]:
    """Yield human-readable problems (empty means the file is intact)."""
    if not path.is_file():
        yield f"File not found: {path}"
        return
    if path.stat().st_size == 0:
        yield "File is empty."
        return
    try:
        if kind == BackupRecord.Kind.DATABASE:
            with gzip.open(path, "rb") as gz:
                while gz.read(1024 * 1024):
                    pass
        elif kind == BackupRecord.Kind.MEDIA:
            with tarfile.open(path, "r:gz") as tar:
                for member in tar.getmembers():
                    if member.isfile():
                        handle = tar.extractfile(member)
                        if handle is not None:
                            while handle.read(1024 * 1024):
                                pass
        else:
            yield f"Unknown backup kind: {kind}"
    except (OSError, EOFError, tarfile.TarError, zlib.error) as exc:
        yield f"Archive integrity check failed: {type(exc).__name__}: {exc}"


def verify_record(record: BackupRecord) -> list[str]:
    """Full verification: existence, size, sha256 and archive integrity."""
    problems: list[str] = []
    path = Path(settings.BACKUP_STAGING_DIR) / record.filename
    problems.extend(verify_artifact(path, record.kind))
    if problems:
        return problems
    size = path.stat().st_size
    if record.size_bytes is not None and size != record.size_bytes:
        problems.append(
            f"Size mismatch: recorded {record.size_bytes} bytes, file has {size}."
        )
    if record.sha256:
        digest = sha256_of(path)
        if not hmac.compare_digest(digest, record.sha256):
            problems.append("SHA-256 hash does not match the recorded value.")
    return problems


# --- status -----------------------------------------------------------------


def status_report() -> dict:
    """Last success/failure per kind - safe to display or JSON-encode.

    Contains only filename, timestamps, sizes and scrubbed errors;
    never hosts, tokens or connection details.
    """
    config = load_config()
    report: dict = {}
    for kind in (BackupRecord.Kind.DATABASE, BackupRecord.Kind.MEDIA):
        last_success = (
            BackupRecord.objects.filter(kind=kind, status=BackupRecord.Status.SUCCESS)
            .order_by("-finished_at")
            .first()
        )
        last_failed = (
            BackupRecord.objects.filter(kind=kind, status=BackupRecord.Status.FAILED)
            .order_by("-finished_at")
            .first()
        )

        def _entry(record: BackupRecord | None) -> dict | None:
            if record is None:
                return None
            local_finished = timezone.localtime(
                record.finished_at, ZoneInfo(config.timezone_name)
            )
            return {
                "filename": record.filename,
                "finished_at": local_finished.isoformat(),
                "size_bytes": record.size_bytes,
                "size_display": record.size_display,
                "error": record.error,
            }

        report[kind] = {
            "last_success": _entry(last_success),
            "last_failed": _entry(last_failed),
        }
    return report
