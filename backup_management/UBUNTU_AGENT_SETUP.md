# Ubuntu Agent Setup - Restricted SFTP Pull Destination

The destination device **pulls** backups from CodeAxis. Nothing is ever
pushed to the device by the server, and the device never receives the
SSH private key of the production host.

```
Production server                          Ubuntu device
────────────────                           ─────────────
backup storage (var/backup_management)  ◄── SFTP download (restricted user)
metadata API /system/backups/api/agent/* ◄── HTTPS + Bearer device token
```

---

## 1. Register the device (Super Administrator)

1. Sign in → **Backup & Recovery** → **Destinations** → **Add destination**.
2. Type: `Ubuntu/Linux (SFTP pull)`.
3. Config (JSON, non-secret only):

```json
{"host": "dr.example.internal", "port": 22, "username": "codeaxis-backup",
 "storage_subpath": "codeaxis", "interval_seconds": 300}
```

4. Submit. The **device token is shown exactly once** - copy it into a
   password manager; only its hash is stored server-side.
5. Note the destination UUID shown on the list page.

---

## 2. Create the restricted SFTP account (server side)

Run on the **production host** (or a dedicated SFTP relay). The account
has **no shell, no home outside the chroot, and read-only access** to
the backup staging directory.

```bash
# dedicated group + user, shell nologin
sudo groupadd -r codeaxis-sftp
sudo useradd -r -g codeaxis-sftp -s /usr/sbin/nologin \
    -d /var/lib/codeaxis-sftp codeaxis-sftp

# chroot jail: writable ONLY inside the pull area
sudo mkdir -p /var/lib/codeaxis-sftp/codeaxis
sudo chown root:root /var/lib/codeaxis-sftp
sudo chmod 755 /var/lib/codeaxis-sftp
sudo chown -R codeaxis-sftp:codeaxis-sftp /var/lib/codeaxis-sftp/codeaxis
sudo chmod 700 /var/lib/codeaxis-sftp/codeaxis
```

`/etc/ssh/sshd_config.d/90-codeaxis-sftp.conf`:

```
Match User codeaxis-sftp
    ForceCommand internal-sftp
    ChrootDirectory /var/lib/codeaxis-sftp
    AllowTcpForwarding no
    X11Forwarding no
    PermitTunnel no
    PasswordAuthentication no
    PubkeyAuthentication yes
```

```bash
sudo sshd -t && sudo systemctl reload ssh
```

> The **agent** reads from this account with its own key; the server
> copies new backup files into `/var/lib/codeaxis-sftp/codeaxis/` (or
> the agent fetches them via the documented sync step in
> `agent/agent.py`). The production `SECRET_KEY`, database password and
> encryption key never live on this account.

---

## 3. Prepare the device

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv openssh-client rsync
```

Create the unprivileged agent user (installer does this too):

```bash
sudo useradd -r -m -d /var/lib/codeaxis-backup-agent \
    -s /usr/sbin/nologin codeaxis-backup
```

---

## 4. Generate the device SSH key pair

Generated **on the device**; only the public key leaves it.

```bash
sudo install -d -o codeaxis-backup -g codeaxis-backup -m 700 \
    /var/lib/codeaxis-backup-agent/.ssh
sudo -u codeaxis-backup ssh-keygen -t ed25519 -N "" \
    -f /var/lib/codeaxis-backup-agent/.ssh/id_ed25519 \
    -C "codeaxis-backup-agent"
sudo cat /var/lib/codeaxis-backup-agent/.ssh/id_ed25519.pub
```

Add the printed public key to the restricted account on the server:

```bash
sudo mkdir -p /var/lib/codeaxis-sftp/.ssh      # if using authorized_keys
# ... or add it to the codeaxis-backup user's authorized_keys with
# command="internal-sftp",no-agent-forwarding,no-port-forwarding,
# no-X11-forwarding,no-pty restrictions.
```

**Enroll the public key with CodeAxis** (stores it for audit, never a
private key):

```bash
sudo -u codeaxis-backup /opt/codeaxis-backup-agent/venv/bin/python \
  /opt/codeaxis-backup-agent/agent.py \
  --config /etc/codeaxis-backup-agent.yaml --enroll
```

---

## 5. Install the agent

```bash
cd /path/to/certify/backup_management/agent
sudo ./install.sh
sudo nano /etc/codeaxis-backup-agent.yaml
```

`config.example.yaml` keys:

| Key | Purpose |
| --- | --- |
| `server_base_url` | HTTPS base URL of CodeAxis |
| `device_token` | One-time token from registration (mode `0600`) |
| `local_store_path` | Where verified copies land, e.g. `/var/backups/codeaxis` |
| `interval_seconds` | Keep equal to the timer (`300`) |
| `sftp.host/port/user/key_path` | Restricted account details |

```bash
sudo chown root:root /etc/codeaxis-backup-agent.yaml
sudo chmod 600 /etc/codeaxis-backup-agent.yaml
sudo systemctl restart codeaxis-backup-agent.service
```

---

## 6. systemd service + timer (automatic synchronization)

Installed by `install.sh`:

- `codeaxis-backup-agent.service` - oneshot: one sync pass
- `codeaxis-backup-agent.timer` - `OnUnitActiveSec=300s`,
  `OnBootSec=2min`, `Persistent=true`

```bash
sudo systemctl enable --now codeaxis-backup-agent.timer
systemctl list-timers codeaxis-backup-agent.timer
journalctl -u codeaxis-backup-agent.service -n 50 --no-pager
```

Manual pass:

```bash
sudo -u codeaxis-backup /opt/codeaxis-backup-agent/venv/bin/python \
  /opt/codeaxis-backup-agent/agent.py \
  --config /etc/codeaxis-backup-agent.yaml --once
```

### What one pass does

1. `POST /api/agent/heartbeat/` (Bearer token).
2. `GET /api/agent/backups/pending/` - metadata only (filename,
   size, SHA-256), never secrets.
3. For each pending transfer: `POST .../claim/`, SFTP-download to a
   `.part` file, resume if interrupted, verify SHA-256 + size locally.
4. Atomic rename into `local_store_path`; skip files already verified
   (idempotent - a receipt is re-submitted instead of re-downloading).
5. `POST .../receipt/` with checksum, size, single-use nonce and
   freshness timestamp; the server re-verifies independently.
6. On error: `POST .../failure/` - server applies exponential backoff
   (60s → 120s → … capped at 1h, max `CODEAXIS_BACKUP_MAX_RETRIES`).

---

## 7. Monitoring the device

Dashboard → **Destinations**: online/offline state from heartbeats
(timeout `CODEAXIS_BACKUP_DEVICE_HEARTBEAT_TIMEOUT`, default 900 s),
pending/failed/verified counts, agent version.

CLI: `python manage.py check_backup_health` flags destinations with no
recent heartbeat.

Logs: `/var/log/codeaxis-backup-agent/agent.log` (never contains the
bearer token - the agent does not log credentials).

---

## 8. Credential rotation

**Token rotation** (dashboard → Destinations → Rotate):

```bash
# server issues a new token (shown once); old token dies immediately
# then on the device:
sudo nano /etc/codeaxis-backup-agent.yaml    # paste new token
sudo systemctl restart codeaxis-backup-agent.service
```

**SSH key rotation**:

```bash
sudo -u codeaxis-backup ssh-keygen -t ed25519 -N "" -f .../id_ed25519
# replace authorized_keys entry on the server, then:
sudo -u codeaxis-backup .../agent.py --config ... --enroll
```

**Revoke** (dashboard): credential stops working at once; existing
backup files are never deleted.

---

## 9. Failure matrix

| Situation | Behavior |
| --- | --- |
| Device offline / reboot | Timer resumes (`Persistent=true`); nothing lost |
| Server unreachable | Pass fails, retried next interval |
| Interrupted download | Resumes from local `.part` |
| Checksum mismatch | File discarded, failure reported, retried |
| Already downloaded | Skipped; receipt re-submitted (idempotent) |
| Token rotated server-side | `401` → update config, restart service |
| Local disk full | Failure reported; server keeps its copy (retention gate protects it) |

---

## 10. Uninstall

```bash
sudo ./uninstall.sh            # keeps local backup copies
sudo ./uninstall.sh --purge    # deletes them too
```

Then **revoke the device credential** in the dashboard so the token and
enrolled public key stop working server-side.

---

## 11. Security checklist

- [ ] `/etc/codeaxis-backup-agent.yaml` is `0600`, root-owned
- [ ] Private key `0600`, never copied off the device
- [ ] Restricted account: `nologin` shell, chroot, no password auth
- [ ] Only the **public** key is enrolled with the server
- [ ] Token rotated after any staff change or suspected exposure
- [ ] `journalctl`/logs show no bearer tokens (grep to confirm)
- [ ] Dashboard shows the device online after install
