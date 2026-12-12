# CodeAxis Backup Synchronization Agent

Standalone Python agent that runs on the registered Ubuntu/Linux
destination device and **pulls** backups from the CodeAxis production
server. It is completely independent of the Django application runtime.

## Architecture

```
Production server (CodeAxis)                 Ubuntu device (destination)
────────────────────────────                 ────────────────────────────
Backup files in restricted storage  <──SFTP── sshd (chrooted, no shell)
Agent API (HTTPS + bearer token)    <──HTTPS─ agent.py
  - heartbeat / pending / receipt
```

- The device initiates **all** connections (outbound only).
- The SSH **private key never leaves the device**; only the public key is
  enrolled with the server.
- Files are downloaded over restricted SFTP, verified (SHA-256 + size),
  stored atomically, then an authenticated receipt marks the transfer
  VERIFIED server-side.
- The agent is **idempotent**: verified local copies are never
  re-downloaded (a receipt is re-submitted instead).

## Requirements

- Ubuntu 22.04+ (or any Linux with systemd + OpenSSH client)
- Python 3.10+
- Network access to the production server (HTTPS 443 + SSH 22)

## Install

```bash
sudo apt-get update && sudo apt-get install -y python3 python3-venv openssh-client
sudo ./install.sh
sudo nano /etc/codeaxis-backup-agent.yaml   # server URL, token, SFTP host
sudo systemctl restart codeaxis-backup-agent.service
```

`install.sh` will:

1. create the unprivileged `codeaxis-backup` user (no shell),
2. install the agent under `/opt/codeaxis-backup-agent`,
3. copy `config.example.yaml` to `/etc/codeaxis-backup-agent.yaml` (0600),
4. generate an Ed25519 key pair under `/var/lib/codeaxis-backup-agent/.ssh/`,
5. enroll the public key with the server (`agent.py --enroll`),
6. install and start the systemd timer (every 5 minutes).

## Configuration

See `config.example.yaml`. Never commit a filled-in config. Keep it at
mode `0600`; the agent refuses to run otherwise.

| Key | Purpose |
| --- | --- |
| `server_base_url` | HTTPS base URL of CodeAxis |
| `device_token` | One-time token from destination registration |
| `local_store_path` | Where verified backup copies land |
| `interval_seconds` | Sync cadence (timer uses 5 min; keep in sync) |
| `sftp.*` | Host, restricted username, key paths |

## Manual operation

```bash
# one synchronization pass
sudo -u codeaxis-backup /opt/codeaxis-backup-agent/venv/bin/python \
  /opt/codeaxis-backup-agent/agent.py --config /etc/codeaxis-backup-agent.yaml --once

# continuous mode (foreground)
... --daemon

# enroll/refresh the public key after rotation
... --enroll
```

## systemd

- `codeaxis-backup-agent.service` — oneshot run of one pass
- `codeaxis-backup-agent.timer` — every 5 minutes (`OnUnitActiveSec=300s`),
  plus `OnBootSec=2min` so a reboot recovers automatically

Adjust both the timer and `interval_seconds` together if you change the
cadence.

## Failure behavior

| Situation | Behavior |
| --- | --- |
| Device offline | Timer simply runs later; no state lost |
| Server unreachable | Pass fails, retried next interval |
| Interrupted download | Resumes from the local `.part` file |
| Checksum mismatch | File discarded, failure reported, retried |
| Already downloaded | Skipped; receipt re-submitted (idempotent) |
| Token rotated server-side | 401 → update config, restart service |
| System reboot | `Persistent=true` catches up missed runs |

## Uninstall

```bash
sudo ./uninstall.sh          # keeps local backup copies
sudo ./uninstall.sh --purge  # deletes them too
```

After uninstalling, **revoke the device credential** in the CodeAxis
dashboard (Destinations → Revoke) so the token and enrolled public key
stop working server-side.

## Security notes

- Config file: `0600`, owned by `codeaxis-backup`.
- Private key: `0600`, never copied off the device.
- All API calls use HTTPS with `Authorization: Bearer` (never logged).
- The service runs with systemd hardening (`ProtectSystem=strict`,
  `NoNewPrivileges`, explicit `ReadWritePaths`).
- Receipts carry a single-use nonce and a freshness timestamp; the
  server independently re-verifies checksum and size.
