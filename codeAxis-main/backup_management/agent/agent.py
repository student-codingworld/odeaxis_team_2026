#!/usr/bin/env python3
"""CodeAxis Backup Synchronization Agent (standalone - no Django required).

Runs on the registered Ubuntu/Linux destination device. Periodically:

  1. authenticates to the CodeAxis agent API with its device token (HTTPS),
  2. discovers pending backups for its destination,
  3. downloads each artifact over restricted SFTP (pull model),
  4. resumes interrupted downloads from local ``.part`` files,
  5. verifies SHA-256 + size against server metadata,
  6. stores the file atomically,
  7. submits an authenticated verification receipt (single-use nonce),
  8. heartbeats so the server can monitor device health.

The agent is idempotent: already-verified local copies are never
re-downloaded. The SSH private key and device token live only in the
local config/key files (mode 0600) and are never printed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import socket
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

import paramiko

AGENT_VERSION = "1.0.0"
CHUNK = 1024 * 1024


class AgentError(RuntimeError):
    """Agent failure; message never contains tokens or keys."""


# --- configuration ----------------------------------------------------------


def load_config(path: Path) -> dict:
    if not path.is_file():
        raise AgentError(f"Config file not found: {path}")
    text = path.read_text(encoding="utf-8")
    if yaml is not None:
        data = yaml.safe_load(text) or {}
    else:
        # Minimal fallback: KEY=value lines (no nested structures).
        data = {}
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or ":" not in line:
                continue
            key, _, value = line.partition(":")
            data[key.strip()] = value.strip().strip("\"'")
    if not isinstance(data, dict):
        raise AgentError("Config root must be a mapping.")
    for required in ("server_base_url", "device_token", "local_store_path"):
        if not data.get(required):
            raise AgentError(f"Config missing required key: {required}")
    data["sftp"] = data.get("sftp") or {}
    data.setdefault("interval_seconds", 300)
    data.setdefault("request_timeout", 60)
    return data


def config_permissions_ok(path: Path) -> bool:
    if os.name != "posix":
        return True
    mode = path.stat().st_mode & 0o777
    return mode <= 0o600


# --- server API (HTTPS + bearer token) --------------------------------------


def api_request(config: dict, method: str, path: str, payload: dict | None = None):
    base = config["server_base_url"].rstrip("/")
    url = f"{base}{path}"
    body = None
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, method=method)
    request.add_header("Authorization", f"Bearer {config['device_token']}")
    request.add_header("Content-Type", "application/json")
    request.add_header("User-Agent", f"codeaxis-backup-agent/{AGENT_VERSION}")
    timeout = int(config.get("request_timeout", 60))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8")[:300]
        except Exception:  # noqa: BLE001
            pass
        raise AgentError(f"API {method} {path} failed: HTTP {exc.code} {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AgentError(f"API {method} {path} unreachable: {exc}") from exc


# --- SFTP download ----------------------------------------------------------


def sftp_client(config: dict) -> paramiko.SFTPClient:
    sftp_cfg = config["sftp"]
    host = sftp_cfg.get("host")
    if not host:
        raise AgentError("sftp.host is not configured.")
    port = int(sftp_cfg.get("port", 22))
    username = sftp_cfg.get("username")
    if not username:
        raise AgentError("sftp.username is not configured.")
    key_path = Path(sftp_cfg.get("key_path", str(Path.home() / ".ssh" / "id_ed25519")))
    if not key_path.is_file():
        raise AgentError(f"SSH private key not found: {key_path}")
    key = None
    for loader in (paramiko.Ed25519Key, paramiko.RSAKey, paramiko.ECDSAKey):
        try:
            key = loader.from_private_key_file(str(key_path))
            break
        except paramiko.SSHException:
            continue
    if key is None:
        raise AgentError("Unsupported or unreadable SSH private key.")
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(
            host, port=port, username=username, pkey=key,
            timeout=int(config.get("request_timeout", 60)),
            allow_agent=False, look_for_keys=False,
        )
    except (paramiko.SSHException, OSError) as exc:
        raise AgentError(f"SFTP connection to {host} failed: {exc}") from exc
    return client.open_sftp()


def download_resumable(sftp: paramiko.SFTPClient, remote: str, local: Path) -> None:
    """Download ``remote`` to ``local`` resuming any existing ``.part`` file."""
    local.parent.mkdir(parents=True, exist_ok=True)
    part = local.with_name(local.name + ".part")
    remote_size = None
    try:
        remote_size = sftp.stat(remote).st_size
    except IOError as exc:
        raise AgentError(f"Remote backup not found over SFTP: {Path(remote).name}") from exc

    offset = part.stat().st_size if part.is_file() else 0
    if remote_size is not None and offset > remote_size:
        offset = 0  # stale partial; restart
    if remote_size is not None and offset == remote_size and remote_size > 0:
        part.replace(local)
        return

    mode = "ab" if offset else "wb"
    with sftp.open(remote, "rb") as src, part.open(mode) as dst:
        if offset:
            src.seek(offset)
        while True:
            chunk = src.read(CHUNK)
            if not chunk:
                break
            dst.write(chunk)
    part.replace(local)


# --- verification & receipt -------------------------------------------------


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def submit_receipt(config: dict, transfer_id: str, checksum: str, size: int) -> dict:
    nonce = secrets.token_urlsafe(24)
    return api_request(
        config, "POST",
        f"/system/backups/api/agent/transfers/{transfer_id}/receipt/",
        {
            "checksum": checksum,
            "size_bytes": size,
            "nonce": nonce,
            "received_at": datetime.now(timezone.utc).isoformat(),
        },
    )


def already_have(config: dict, item: dict) -> bool:
    """Idempotency: skip when the local verified copy already exists."""
    store = Path(config["local_store_path"])
    target = store / item["filename"]
    if not target.is_file():
        return False
    if target.stat().st_size != int(item.get("size_bytes") or -1):
        return False
    expected = (item.get("sha256") or "").lower()
    if not expected:
        return True
    return sha256_of(target) == expected


# --- one synchronization pass ----------------------------------------------


def sync_once(config: dict) -> dict:
    summary = {"pending": 0, "downloaded": 0, "skipped": 0, "failed": 0}
    api_request(config, "POST", "/system/backups/api/agent/heartbeat/", {
        "agent_version": AGENT_VERSION,
        "device_identity": socket.gethostname(),
    })
    listing = api_request(config, "GET", "/system/backups/api/agent/backups/pending/")
    items = listing.get("pending") or []
    summary["pending"] = len(items)
    if not items:
        return summary

    store = Path(config["local_store_path"])
    store.mkdir(parents=True, exist_ok=True)
    sftp = None
    try:
        for item in items:
            transfer_id = item.get("transfer_id")
            try:
                if already_have(config, item):
                    # Submit the receipt without re-downloading (idempotent).
                    submit_receipt(
                        config, transfer_id,
                        item.get("sha256") or sha256_of(store / item["filename"]),
                        int(item["size_bytes"]),
                    )
                    summary["skipped"] += 1
                    continue

                if sftp is None:
                    sftp = sftp_client(config)
                remote_path = item.get("storage_path") or item["filename"]
                target = store / item["filename"]
                download_resumable(sftp, remote_path, target)

                expected = (item.get("sha256") or "").lower()
                actual = sha256_of(target)
                size = target.stat().st_size
                if expected and actual != expected:
                    target.unlink(missing_ok=True)
                    raise AgentError(
                        f"Checksum mismatch for {item['filename']}; file discarded."
                    )
                if item.get("size_bytes") and size != int(item["size_bytes"]):
                    target.unlink(missing_ok=True)
                    raise AgentError(
                        f"Size mismatch for {item['filename']}; file discarded."
                    )
                submit_receipt(config, transfer_id, actual, size)
                summary["downloaded"] += 1
            except AgentError as exc:
                summary["failed"] += 1
                try:
                    api_request(
                        config, "POST",
                        f"/system/backups/api/agent/transfers/{transfer_id}/failure/",
                        {"reason": str(exc)[:400]},
                    )
                except AgentError:
                    pass  # server unreachable; retried next pass
                print(f"[agent] transfer {transfer_id} failed: {exc}", file=sys.stderr)
    finally:
        if sftp is not None:
            sftp.close()
    return summary


# --- enrollment -------------------------------------------------------------


def enroll(config: dict, public_key: str) -> None:
    result = api_request(config, "POST", "/system/backups/api/agent/enroll/", {
        "public_key": public_key.strip(),
        "device_identity": socket.gethostname(),
        "agent_version": AGENT_VERSION,
    })
    print(f"[agent] enrolled: destination {result.get('destination', '?')}")


# --- entry point ------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CodeAxis backup sync agent")
    parser.add_argument(
        "--config", default=str(Path.home() / ".config" / "codeaxis-backup-agent.yaml"),
        help="Path to the agent config file (mode 0600).",
    )
    parser.add_argument("--once", action="store_true", help="Run one sync pass and exit.")
    parser.add_argument("--daemon", action="store_true", help="Run forever (interval from config).")
    parser.add_argument("--enroll", action="store_true", help="Enroll this device's public key, then exit.")
    parser.add_argument("--public-key-file", default="", help="Public key file for --enroll.")
    args = parser.parse_args(argv)

    config_path = Path(args.config).expanduser()
    try:
        config = load_config(config_path)
        if not config_permissions_ok(config_path):
            raise AgentError(
                f"Config {config_path} is group/world readable; run: chmod 600 {config_path}"
            )

        if args.enroll:
            key_file = Path(
                args.public_key_file
                or config["sftp"].get("public_key_path", str(Path.home() / ".ssh" / "id_ed25519.pub"))
            ).expanduser()
            if not key_file.is_file():
                raise AgentError(f"Public key not found: {key_file}")
            enroll(config, key_file.read_text(encoding="utf-8"))
            return 0

        if args.daemon and not args.once:
            interval = int(config.get("interval_seconds", 300))
            while True:
                try:
                    summary = sync_once(config)
                    print(f"[agent] {datetime.now(timezone.utc).isoformat()} {summary}")
                except AgentError as exc:
                    print(f"[agent] pass failed: {exc}", file=sys.stderr)
                time.sleep(interval)

        summary = sync_once(config)
        print(json.dumps(summary))
        return 0 if summary["failed"] == 0 else 1
    except AgentError as exc:
        print(f"[agent] error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
