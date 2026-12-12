# CodeAxis Backup & Recovery — Super Administrator User Manual

**Audience:** CodeAxis SUPER_ADMINISTRATOR (the only role that can open this feature)
**Version:** 1.0 — 23 November 2026
**Source of truth:** the implemented `backup_management` application (models, views, URLs, forms, templates, services, management commands, settings, Ubuntu agent). Every URL, button, command, environment variable and status name in this manual was read from the source code, not from a design document.
**Scope:** operation of Backup & Recovery only. No application code was changed to produce this manual.

> **Legend**
> ✅ Implemented and usable as described.
> ⚠️ Implemented but needs additional server-side configuration or manual work by you.
> ❌ Not implemented — stated explicitly, no workaround is invented.

**Table of contents**

- [A. Introduction](#a-introduction)
- [B. Complete system architecture](#b-complete-system-architecture)
- [C. Initial setup — first-time configuration](#c-initial-setup--first-time-configuration)
- [D. Ubuntu/Linux device registration](#d-ubuntulinux-device-registration)
- [E. Automatic backup workflow](#e-automatic-backup-workflow)
- [F. Understanding backup statuses](#f-understanding-backup-statuses)
- [G. Backup destination management](#g-backup-destination-management)
- [H. Retention policy management](#h-retention-policy-management)
- [I. Manual backup procedure](#i-manual-backup-procedure)
- [J. Complete restoration workflow](#j-complete-restoration-workflow)
- [K. Application files and certificate recovery](#k-application-files-and-certificate-recovery)
- [L. Monitoring and dashboard guide](#l-monitoring-and-dashboard-guide)
- [M. Troubleshooting guide](#m-troubleshooting-guide)
- [N. Recommended daily, weekly and monthly routine](#n-recommended-daily-weekly-and-monthly-routine)
- [O. Security best practices](#o-security-best-practices)
- [P. Complete practical example](#p-complete-practical-example)
- [Q. Known implementation gaps](#q-known-implementation-gaps)
- [R. Final verification checklist](#r-final-verification-checklist)
- [Appendix A — Management command reference](#appendix-a--management-command-reference)
- [Appendix B — URL reference](#appendix-b--url-reference)
- [Appendix C — Environment variable reference](#appendix-c--environment-variable-reference)
- [Appendix D — Audit action reference](#appendix-d--audit-action-reference)

---

## A. Introduction

### What Backup & Recovery Management does

Backup & Recovery is the Super Administrator's control centre for protecting the CodeAxis installation. It:

1. creates scheduled and manual **backups** of the PostgreSQL database and of the application media files,
2. compresses and optionally **encrypts** them on the production server,
3. keeps **metadata, checksums and verification state** for every backup,
4. hands copies to one or more registered **external Ubuntu devices** over restricted SFTP (pull model),
5. applies a **retention policy** that never deletes the only usable recovery copy,
6. provides a manual **Recovery Center** for test and production database restoration,
7. records **alerts** and **audit log** entries for every sensitive action.

### Why CodeAxis needs it

CodeAxis stores student registrations, payments, submissions, examination results and issued certificates. A lost database means lost internship records and unverifiable certificates. Backups also exist so that certificate QR verification, audit history and pricing snapshots remain intact after an incident.

### What the Super Administrator controls

| Area | You control |
| --- | --- |
| Enable/disable | `CODEAXIS_BACKUP_ENABLED` (environment) |
| Storage | `CODEAXIS_BACKUP_STORAGE_PATH`, `CODEAXIS_BACKUP_TEMP_PATH` |
| Encryption | enable flag, key file, key reference (environment) |
| Schedule | daily/weekly/monthly times (environment) + cron/systemd on the host |
| Retention | days/weeks/months, enabled flag, manual evaluation (dashboard) |
| Devices | register, edit, enable/disable, rotate token, revoke credential (dashboard) |
| Backups | **Backup Now**, **Backup media**, protect/unprotect, retry transfer, download manifest |
| Recovery | initiate, confirm, cancel database restores (two-step, manual) |
| Alerts | resolve alerts, run health checks |

Everything above is enforced **server-side** by `super_administrator_required`. Hiding navigation is never the control: other roles receive HTTP 403, anonymous users are redirected to the login page.

### How the production server and the external Ubuntu device communicate

```
        outbound only, initiated by the device
┌──────────────────────────────┐          ┌─────────────────────────────┐
│  Production server           │  HTTPS   │  Ubuntu device              │
│  (CodeAxis, Django)          │ ◄──────► │  (destination)              │
│                              │  Agent   │                             │
│  backup storage directory    │  API     │  agent.py (systemd timer)   │
│  (pg_dump / tar artifacts)   │          │  local_store_path           │
│                              │  SFTP    │  (verified copies)          │
│  sshd (chrooted account)  ◄─┼─────────►│  restricted SSH key         │
└──────────────────────────────┘   pull   └─────────────────────────────┘
```

- The server **never pushes** to the device and never receives an SSH private key.
- The device authenticates to the API with a **one-time device bearer token** (only its hash is stored).
- The device downloads files over **restricted SFTP** (chrooted, no shell, public-key only) and reports a **SHA-256 receipt**; the server re-verifies independently before marking a copy `Verified`.
- The production `SECRET_KEY`, database password and encryption key **never** live on the device.

### Database backups vs application media backups

| | Database backup | Media backup |
| --- | --- | --- |
| Contents | PostgreSQL database via `pg_dump` (custom format, zlib) | Application files (`MEDIA_ROOT`) as `tar.gz` |
| Content kind | `DATABASE` | `MEDIA` |
| File name example | `codeaxis-database-daily-20261123-020015-123456.dump.enc` | `codeaxis-media-manual-20261123-100054-691400.tar.gz` |
| Created automatically | ✅ daily/weekly/monthly when cron is installed | ❌ manual only (**Backup media** button or `create_backup --media`) |
| Restored by the Recovery Center | ✅ two-step manual restore | ❌ engine refuses; documented manual procedure only (Section K) |

---

## B. Complete system architecture

### End-to-end workflow

```
Backup request (cron / Backup Now)
        │
        ▼
1. Backup engine        queue_backup()  → BackupRecord (QUEUED)
        │                               → one BackupTransfer (PENDING) per enabled destination
        ▼
2. Detached job         create_backup --job <uuid>   (never inside an HTTP request)
        │
        ▼
3. Compression          DATABASE: pg_dump --format=custom (zlib built in)
                        MEDIA:    tar.gz
        │
        ▼
4. Encryption           AES-256-GCM (optional, fail-closed) → file ends with .enc
                        sidecar <filename>.manifest.json (checksums, pg version, notes)
        │
        ▼
5. Server storage       CODEAXIS_BACKUP_STORAGE_PATH (atomic .part → rename)
                        creation_status = COMPLETED, local verification, last_verified_at
        │
        ▼
6. Device pull          agent heartbeat → GET pending (metadata only)
                        SFTP download to .part (resumable) → local SHA-256 + size check
                        atomic rename into local_store_path
        │
        ▼
7. Receipt              POST receipt {checksum, size, single-use nonce, timestamp}
                        server re-hashes the stored file → transfer VERIFIED
                        (or POST failure → FAILED + exponential backoff)
        │
        ▼
8. Verified external    Retention safety gate: a server file may only be deleted
   recovery copy        after a VERIFIED external copy exists (Section H)
```

### Component responsibilities

| Component | Location | Responsibility |
| --- | --- | --- |
| URL → View | `backup_management/urls.py`, `views.py` | Routing, permission decorators, form handling, messages. Views stay thin. |
| Backup engine | `services/backup_service.py` | Queue, run, disk check, detached spawn, failure alerting, expiry computation |
| Scheduler | `services/backup_scheduler.py` | Idempotent due-run detection per period (DAILY/WEEKLY/MONTHLY), next-run display |
| Compression | `services/backup_compression.py` | `pg_dump-custom(zlib)` for DB, `tar.gz` for media |
| Encryption | `services/backup_encryption.py` | AES-256-GCM, `CAXBG1` framing, key file loading with 0600 enforcement |
| Verification | `services/backup_verification.py` | SHA-256, structure check, path-traversal guard, recovery manifest |
| Transfer engine | `services/transfer_service.py` | PENDING → VERIFIED/FAILED, receipt validation, backoff, summaries |
| Destinations | `services/destination_service.py`, `destinations/*` | Registration, token issue/verify/rotate/revoke, heartbeat, fleet health |
| Retention | `services/retention_service.py` | Safety gate, deletion, protect/unprotect, statistics |
| Restoration | `services/restoration_service.py` | Eligibility, pre-restore backup, recovery DB creation, `pg_restore`, production mode |
| Alerts | `services/alert_service.py` | Alert rows with de-duplication and 1-hour cooldown |
| Locking | `services/locking_service.py` | `BackupJobLock` rows so one backup/restore never runs twice |
| Commands | `management/commands/*` | Cron/CLI entry points (Appendix A) |
| Agent | `agent/agent.py` + `install.sh` + systemd units | Pull, verify, receipt, heartbeat on the Ubuntu device |

### Key architectural facts you must know

- ⚠️ **Nothing runs automatically until you install cron/systemd jobs** (Section E) and the agent timer (Section D). The dashboard shows the *next scheduled run* time, but no internal scheduler executes it.
- ✅ Manual **Backup Now** spawns a detached process immediately; if spawning fails, the record stays `QUEUED` until `process_pending_backups` runs.
- ✅ Every enabled destination gets its own `BackupTransfer` row when a backup is queued, and `synchronize_destinations` back-fills rows for older backups.
- ⚠️ The server does **not** copy files to a "staging" SFTP directory itself — the agent reads the file at `storage_path` relative to its SFTP chroot (Section D step 3 explains how to point the chroot at the storage root).

---

## C. Initial setup — first-time configuration

> Run these steps in order on a fresh production host. Commands marked **[server]** run on the CodeAxis production server; commands marked **[device]** run on the Ubuntu backup device.

### C.1 Open Backup & Recovery

| | |
| --- | --- |
| **Where** | Sign in as Super Administrator → left sidebar → group **System infrastructure** → **Backup & Recovery**, or go to `/system/backups/` |
| **Field/option** | none — read-only entry point |
| **Example** | `https://codeaxis.example.com/system/backups/` |
| **Expected result** | Page title *Backup & Recovery*, a health banner (**Overall backup health:** Healthy / Attention needed / Critical), eight summary cards, quick-action buttons and a *Recent backups* table |
| **Common mistakes** | Signing in with a non-Super-Administrator account → HTTP 403 (the menu item is hidden for other roles, but the URL is still protected server-side) |

### C.2 Configure backup storage

| | |
| --- | --- |
| **Where** | **[server]** environment file loaded by Django (`.env` / systemd `EnvironmentFile`), then restart the application process |
| **Field** | `CODEAXIS_BACKUP_STORAGE_PATH` (artifacts), `CODEAXIS_BACKUP_TEMP_PATH` (staging, defaults to `<storage>/.tmp`) |
| **Value** | Absolute path **outside** the public media directory |
| **Example** | `CODEAXIS_BACKUP_STORAGE_PATH=/var/lib/codeaxis/backup_storage` (default if unset: `<project>/var/backup_management`) |
| **Commands** | `sudo mkdir -p /var/lib/codeaxis/backup_storage && sudo chown "$(id -un):$(id -gn)" /var/lib/codeaxis/backup_storage && sudo chmod 700 /var/lib/codeaxis/backup_storage` (replace owner with the user that runs Django) |
| **Expected result** | Dashboard card **Backup storage** shows *Disk …% used* and a byte total; after the first backup the file exists under that directory |
| **Common mistakes** | Path not writable by the app user → backup fails; putting the directory under `MEDIA_ROOT` (private files must never be publicly served); deleting files by hand while metadata still references them (verification then reports *file missing*) |

### C.3 Configure PostgreSQL backup utilities

| | |
| --- | --- |
| **Where** | **[server]** the host that runs Django |
| **Field** | `pg_dump`, `pg_restore`, `psql` must be on the PATH of the app user |
| **Value** | PostgreSQL client tools of the **same major version or newer** than the server |
| **Example** | `sudo apt-get install -y postgresql-client` then `pg_dump --version` → `pg_dump (PostgreSQL) 16.x` |
| **Expected result** | `which pg_dump pg_restore psql` prints three paths; a manual backup reaches `Completed` |
| **Common mistakes** | Tools installed only for `root` but not for the app user; older `pg_dump` than the server (restore/backup errors); wrong `DATABASES` settings in Django (connection refused) |

The engine records the PostgreSQL version in the manifest as `postgres_version_required`, which you will use when restoring (Section J).

### C.4 Configure encryption

| | |
| --- | --- |
| **Where** | **[server]** environment file, then restart Django |
| **Fields** | `CODEAXIS_BACKUP_ENCRYPTION_ENABLED`, `CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE`, `CODEAXIS_BACKUP_ENCRYPTION_KEY_REFERENCE` |
| **Values** | `true`, absolute path of the key file, a label such as `primary` |
| **Example** | `CODEAXIS_BACKUP_ENCRYPTION_ENABLED=true`<br>`CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE=/etc/codeaxis/backup.enc.key`<br>`CODEAXIS_BACKUP_ENCRYPTION_KEY_REFERENCE=primary` |
| **Key creation** | `sudo install -m 600 /dev/null /etc/codeaxis/backup.enc.key`<br>`openssl rand -hex 32 \| sudo tee /etc/codeaxis/backup.enc.key >/dev/null && sudo chmod 600 /etc/codeaxis/backup.enc.key` |
| **Expected result** | Dashboard **Encryption** card shows `Enabled  AES-256-GCM`, *Key reference: primary*, *Key file configured: yes*; new files end with `.enc` |
| **Common mistakes** | Key file mode `0644` → hard failure with *permissive mode* message (the system refuses to write an unencrypted backup when encryption is enabled — **fail-closed**); enabling the flag without a key file → backups fail loudly; committing the key to git |

Accepted key encodings: 64 hex characters, URL-safe base64 (43/44 chars), or exactly 32 raw bytes.

### C.5 Preserve encryption recovery keys

1. Copy the key file contents to an **offline** location (password manager, sealed envelope, separate key-management system) — never into the repository, chat or ticket.
2. Record which `CODEAXIS_BACKUP_ENCRYPTION_KEY_REFERENCE` was used for which backup (each backup stores `encryption_key_id`).
3. Prove the key works before you rely on it: `python manage.py verify_backups --backup-id <BKP-…>` — verification decrypts the artifact, so `OK` proves the key can read it.
4. ⚠️ **Only one key file path is supported at a time.** There is no built-in multi-key keyring: when you rotate keys, keep the old key file available (for example swap files temporarily) until every backup encrypted with it has been restored or re-created. Losing the key makes encrypted backups unrecoverable.

### C.6 Configure backup scheduling

| | |
| --- | --- |
| **Where** | **[server]** environment file |
| **Fields** | `CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME`, `CODEAXIS_BACKUP_SCHEDULE_WEEKLY_DAY`, `CODEAXIS_BACKUP_SCHEDULE_MONTHLY_DAY`, `CODEAXIS_BACKUP_TIMEZONE` |
| **Values** | `HH:MM` (24h); weekday `0`=Monday … `6`=Sunday; day of month `1`–`28`; IANA timezone |
| **Example (scenario P)** | `CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME=02:00`<br>`CODEAXIS_BACKUP_SCHEDULE_WEEKLY_DAY=6`<br>`CODEAXIS_BACKUP_SCHEDULE_MONTHLY_DAY=1`<br>`CODEAXIS_BACKUP_TIMEZONE=Asia/Kolkata` |
| **Expected result** | Health banner shows *Next scheduled run: <date> (Asia/Kolkata, daily 02:00)* |
| **Common mistakes** | Setting the times but **not installing cron** — nothing then queues DAILY/WEEKLY/MONTHLY jobs (see C.11 and Section E) |

### C.7 Configure retention

| | |
| --- | --- |
| **Where** | Dashboard → **Retention** (`/system/backups/retention/`) |
| **Fields** | *Daily retention (days)*, *Weekly retention (weeks)*, *Monthly retention (months)*, *Daily run at (HH:MM)*, *Retention enabled*, confirmation checkbox *I understand and confirm this retention change* |
| **Example** | `7`, `4`, `3`, `03:00`, enabled, checkbox ticked → **Save retention policy** |
| **Expected result** | Success message; `Retention` section of `check_backup_health` shows `enabled=True` |
| **Common mistakes** | Forgetting the checkbox → warning message and **no save**; assuming *Daily run at* makes the server delete by itself — ⚠️ that field is stored but **no internal scheduler uses it**; you must schedule `apply_retention` (C.11) or press **Run retention evaluation** |

### C.8 Register the first Ubuntu device

| | |
| --- | --- |
| **Where** | Dashboard → **Manage destinations** → **Register destination** (`/system/backups/destinations/add/`) |
| **Fields** | *Name*, *Destination type*, *Enabled*, *Config* (JSON, non-secret only) |
| **Example** | Name `CodeAxis-Offsite-Ubuntu-01`; type `Ubuntu/Linux (SFTP pull)`; config:<br>`{"host": "dr.example.internal", "port": 22, "username": "codeaxis-sftp", "storage_subpath": "codeaxis", "interval_seconds": 300}` |
| **Expected result** | A **device token shown exactly once** — copy it into a password manager now; only its hash is stored. The destination appears in the list with the **Never seen** badge (no heartbeat yet) |
| **Common mistakes** | Putting a password, token or private key in the JSON config (rejected: *looks like a secret*); losing the token (you must **Rotate device token** and update the device config); registering a `Local directory` destination expecting automatic copying — see Section Q, gap 6 |

### C.9 Configure restricted SSH/SFTP access

**[server]** Create a no-shell account and a chroot jail.

> ⚠️ **Chroot must resolve to the backup storage root.** The agent requests the backup file at `storage_path` (the file name) relative to its SFTP start directory, and **no CodeAxis code copies files into a separate staging directory**. Point the chroot at `CODEAXIS_BACKUP_STORAGE_PATH` (option A), or run your own staging copy outside the application (option B — operator-owned, not CodeAxis functionality).

Option A — chroot directly at the storage root (recommended):

```bash
# [server] restricted account
sudo groupadd -r codeaxis-sftp
sudo useradd -r -g codeaxis-sftp -s /usr/sbin/nologin \
    -d /var/lib/codeaxis-sftp codeaxis-sftp
sudo mkdir -p /var/lib/codeaxis-sftp
sudo chown root:root /var/lib/codeaxis-sftp
sudo chmod 755 /var/lib/codeaxis-sftp

# [server] the storage root itself becomes the jail (root-owned, not writable by others)
sudo chown root:root /var/lib/codeaxis/backup_storage
sudo chmod 755 /var/lib/codeaxis/backup_storage
sudo setfacl -R -m u:codeaxis-sftp:rX /var/lib/codeaxis/backup_storage  # grant read if ownership differs
```

`/etc/ssh/sshd_config.d/90-codeaxis-sftp.conf` **[server]**:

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

If you use option A, set `ChrootDirectory` to the storage root instead of `/var/lib/codeaxis-sftp` (the directory named in `ChrootDirectory` must be owned by root and not group/world writable).

```bash
# [server] validate and reload
sudo sshd -t && sudo systemctl reload ssh
```

The device's public key must be authorized for that account (added in D.6).

### C.10 Install the synchronization agent

**[device]** copy `backup_management/agent/` from the repository to the Ubuntu host, then:

```bash
# [device]
sudo apt-get update
sudo apt-get install -y python3 python3-venv openssh-client
sudo ./install.sh                 # creates codeaxis-backup user, /opt/codeaxis-backup-agent,
                                  # /etc/codeaxis-backup-agent.yaml (0600), Ed25519 key pair,
                                  # enrolls the public key, installs systemd service+timer
sudo nano /etc/codeaxis-backup-agent.yaml   # server URL, device token, SFTP host/user/key
sudo chown root:root /etc/codeaxis-backup-agent.yaml && sudo chmod 600 /etc/codeaxis-backup-agent.yaml
sudo systemctl restart codeaxis-backup-agent.service
```

Full field-by-field guidance is in Section D.

### C.11 Enable automatic synchronization (and server-side scheduling)

**[device]** — agent timer (installed by `install.sh`):

```bash
sudo systemctl enable --now codeaxis-backup-agent.timer
systemctl list-timers codeaxis-backup-agent.timer
journalctl -u codeaxis-backup-agent.service -n 50 --no-pager
```

**[server]** — cron jobs (recommended; the application does not install them):

```cron
# edit with: crontab -e   (as the user that runs Django)
*/15 * * * * cd /srv/codeaxis && ./myenv/bin/python manage.py process_pending_backups >> var/log/backup_queue.log 2>&1
40 3 * * * cd /srv/codeaxis && ./myenv/bin/python manage.py synchronize_destinations >> var/log/backup_sync.log 2>&1
10 3 * * * cd /srv/codeaxis && ./myenv/bin/python manage.py verify_backups --only-failed >> var/log/backup_verify.log 2>&1
20 3 * * 1 cd /srv/codeaxis && ./myenv/bin/python manage.py check_backup_health >> var/log/backup_health.log 2>&1
30 4 * * 0 cd /srv/codeaxis && ./myenv/bin/python manage.py apply_retention >> var/log/backup_retention.log 2>&1
```

Replace `/srv/codeaxis` and `./myenv/bin/python` with your project path and virtualenv interpreter.

### C.12 Verify the first successful backup

1. **[server]** Dashboard → **Backup Now** (database) → success message *Backup BKP-… queued and started.*
2. Refresh until the *Recent backups* row shows **Completed** (green badge).
3. Open **Details** → confirm checksums, size, and one *Pending transfer* row for the destination.
4. **[device]** within ≤5 minutes: `journalctl -u codeaxis-backup-agent.service -n 20 --no-pager` shows a pass with `downloaded: 1` (or `skipped: 1` if already present).
5. Back on the dashboard, the transfer badge becomes **Verified** and the *Last external transfer* card shows the device name.
6. **[server]** confirm with the CLI:

```bash
python manage.py check_backup_health          # exit 0 → "Backup system healthy."
python manage.py verify_backups --backup-id BKP-20261123-020015-AB12
```

7. **[device]** compare the file hash:

```bash
sha256sum /var/lib/codeaxis-backup-agent/backups/<filename>
# must equal sha256_encrypted from the downloaded <filename>.manifest.json
```

**Expected:** `BKP-…: OK`, health check exit 0, matching SHA-256 on the device.
**Common mistakes:** destination shows *Offline* (timer not enabled, or heartbeat older than `CODEAXIS_BACKUP_DEVICE_HEARTBEAT_TIMEOUT` = 900 s); transfers stuck *Pending* (agent cannot see the file — chroot/path problem, see Section M); token 401 (token rotated or mistyped).

---

## D. Ubuntu/Linux device registration

All example hostnames, users and keys below are **placeholders** (`dr.example.internal`, `codeaxis.example.com`). Never paste real credentials or private keys into documentation, chat or tickets.

### D.1 Decide the topology

| Item | Example placeholder | Where it is set |
| --- | --- | --- |
| Production server | `codeaxis.example.com` | your DNS |
| Device (destination) | Ubuntu 22.04+ host, e.g. `dr.example.internal` | your infrastructure |
| Device name (dashboard) | `CodeAxis-Offsite-Ubuntu-01` | dashboard **Register destination** → *Name* |
| Destination type | `Ubuntu/Linux (SFTP pull)` | dashboard → *Destination type* |
| SFTP host/port | `dr.example.internal`, `22` | agent config `sftp.host` / `sftp.port` **and** destination JSON `host`/`port` |
| SFTP username | `codeaxis-sftp` | server-side account + destination JSON `username` + agent config `sftp.username` |
| Authentication | SSH **public key** (Ed25519), no password | generated on the device; only the public key is enrolled |
| Remote backup directory (chroot) | `/var/lib/codeaxis/backup_storage` (the storage root, Section C.9) | server `sshd_config` `ChrootDirectory` |
| Where verified copies land | `/var/lib/codeaxis-backup-agent/backups` | agent config `local_store_path` |
| API base URL | `https://codeaxis.example.com` | agent config `server_base_url` |
| Device token | one-time token from registration | agent config `device_token` (mode 0600) |

### D.2 Register the destination (production server, dashboard)

1. Sign in as Super Administrator → **Backup & Recovery** → **Manage destinations** → **Register destination** (`/system/backups/destinations/add/`).
2. Fill the form:

| Field | Example value |
| --- | --- |
| Name | `CodeAxis-Offsite-Ubuntu-01` |
| Destination type | `Ubuntu/Linux (SFTP pull)` |
| Enabled | ticked |
| Config | `{"host": "dr.example.internal", "port": 22, "username": "codeaxis-sftp", "storage_subpath": "codeaxis", "interval_seconds": 300}` |

3. Submit.

**Expected result:** a green message with the **device token, shown exactly once**, plus the destination listed with status *Never seen* (no heartbeat yet). Store the token in a password manager.

**Common mistakes:** putting `password`, `secret`, `token`, `private_key` or `passphrase` keys in the JSON — the form rejects them; expecting a password-based login — the design is public-key only.

### D.3 Create the restricted SFTP account (production server)

```bash
# [server]
sudo groupadd -r codeaxis-sftp
sudo useradd -r -g codeaxis-sftp -s /usr/sbin/nologin \
    -d /var/lib/codeaxis-sftp codeaxis-sftp
sudo mkdir -p /var/lib/codeaxis-sftp && sudo chown root:root /var/lib/codeaxis-sftp && sudo chmod 755 /var/lib/codeaxis-sftp
sudo chown root:root /var/lib/codeaxis/backup_storage && sudo chmod 755 /var/lib/codeaxis/backup_storage
sudo setfacl -R -m u:codeaxis-sftp:rX /var/lib/codeaxis/backup_storage
```

Then install the `Match User codeaxis-sftp` block from C.9, and authorize the device public key (D.6).

### D.4 Prepare the device

```bash
# [device]
sudo apt-get update
sudo apt-get install -y python3 python3-venv openssh-client
```

### D.5 Generate the device SSH key pair (device only)

```bash
# [device] private key NEVER leaves this host
sudo install -d -o codeaxis-backup -g codeaxis-backup -m 700 /var/lib/codeaxis-backup-agent/.ssh
sudo -u codeaxis-backup ssh-keygen -t ed25519 -N "" \
    -f /var/lib/codeaxis-backup-agent/.ssh/id_ed25519 -C "codeaxis-backup-agent"
sudo cat /var/lib/codeaxis-backup-agent/.ssh/id_ed25519.pub
```

`install.sh` performs this step automatically if the key does not exist.

### D.6 Authorize the public key on the server

```bash
# [server] add the printed *public* line to the restricted account
sudo mkdir -p /var/lib/codeaxis-sftp/.ssh
echo 'ssh-ed25519 AAAA... codeaxis-backup-agent' | sudo tee -a /var/lib/codeaxis-sftp/.ssh/authorized_keys >/dev/null
sudo chown -R root:root /var/lib/codeaxis-sftp/.ssh
sudo chmod 700 /var/lib/codeaxis-sftp/.ssh && sudo chmod 600 /var/lib/codeaxis-sftp/.ssh/authorized_keys
```

Restrict the key in `authorized_keys` if you prefer, e.g.
`command="internal-sftp",no-agent-forwarding,no-port-forwarding,no-X11-forwarding,no-pty ssh-ed25519 AAAA…`.

**Never** upload a *private* key anywhere in the dashboard — the destination form only accepts non-secret JSON, and the enrollment API stores only a public key.

### D.7 Install and configure the agent (device)

```bash
# [device] copy backup_management/agent/ from the repository, then:
sudo ./install.sh
sudo nano /etc/codeaxis-backup-agent.yaml
sudo chown root:root /etc/codeaxis-backup-agent.yaml && sudo chmod 600 /etc/codeaxis-backup-agent.yaml
sudo systemctl restart codeaxis-backup-agent.service
```

`/etc/codeaxis-backup-agent.yaml` (placeholder values):

```yaml
server_base_url: "https://codeaxis.example.com"   # production URL, no trailing slash
device_token: "REPLACE-WITH-DEVICE-TOKEN"          # from D.2, shown once
local_store_path: "/var/lib/codeaxis-backup-agent/backups"
interval_seconds: 300
request_timeout: 60
sftp:
  host: "dr.example.internal"
  port: 22
  username: "codeaxis-sftp"
  key_path: "/var/lib/codeaxis-backup-agent/.ssh/id_ed25519"
  public_key_path: "/var/lib/codeaxis-backup-agent/.ssh/id_ed25519.pub"
```

The agent refuses to run if the config is group/world readable (`chmod 600` required).

### D.8 Register/enroll and activate

```bash
# [device] enroll the public key with the server (done automatically by install.sh)
sudo -u codeaxis-backup /opt/codeaxis-backup-agent/venv/bin/python \
  /opt/codeaxis-backup-agent/agent.py \
  --config /etc/codeaxis-backup-agent.yaml --enroll
```

**Expected result:** API returns the stored key fingerprint; dashboard destination shows the enrolled public key and `agent_version`.

### D.9 Connection test

```bash
# [device] one manual pass
sudo -u codeaxis-backup /opt/codeaxis-backup-agent/venv/bin/python \
  /opt/codeaxis-backup-agent/agent.py \
  --config /etc/codeaxis-backup-agent.yaml --once
```

**Expected output:** JSON summary such as `{"pending": 0, "downloaded": 0, "skipped": 0, "failed": 0}` (exit code 0).

Dashboard → **Manage destinations**: the destination now shows **Online** (heartbeat age ≤ `CODEAXIS_BACKUP_DEVICE_HEARTBEAT_TIMEOUT`, default 900 s), agent version, pending/verified counts.

**Common mistakes:** `401 Unauthorized` → token missing/wrong/rotated (fix config, restart service); `Authentication failed` on SFTP → public key not authorized or wrong `username`; `No such file` on download → chroot does not contain `storage_path` (Section C.9).

### D.10 Enable automatic synchronization

```bash
# [device]
sudo systemctl enable --now codeaxis-backup-agent.timer
systemctl list-timers codeaxis-backup-agent.timer
journalctl -u codeaxis-backup-agent.service -n 50 --no-pager
```

Timer: `OnBootSec=2min`, `OnUnitActiveSec=5min`, `Persistent=true` (missed runs after reboot are caught up). Keep `interval_seconds` equal to the timer period (300).

### D.11 First synchronization

1. **[server]** press **Backup Now** → row becomes **Completed** with a **Pending transfer** for `CodeAxis-Offsite-Ubuntu-01`.
2. Wait ≤5 minutes for the timer.
3. **[device]** `ls -l /var/lib/codeaxis-backup-agent/backups/` shows the artifact plus `<filename>.manifest.json`.
4. **[server]** the transfer badge becomes **Verified**; dashboard *Last external transfer* shows the device and time.

### D.12 Which host runs which command

| Command / action | Host |
| --- | --- |
| `python manage.py …` (all management commands) | **[server]** production |
| Dashboard operations (Backup Now, retention, restore, rotate) | **[server]** browser |
| `sudo ./install.sh`, `agent.py --once/--daemon/--enroll`, `systemctl … codeaxis-backup-agent.*`, `journalctl -u codeaxis-backup-agent.service`, `sha256sum` on stored copies | **[device]** Ubuntu |
| `sshd` configuration, restricted account creation, `chroot` on the backup storage | **[server]** (or the SFTP relay host) |

### D.13 Rotation and revocation

| Action | Dashboard | Device follow-up |
| --- | --- | --- |
| Rotate device token | Destinations → **Rotate device token** (new token shown once) | paste into `/etc/codeaxis-backup-agent.yaml`, `systemctl restart codeaxis-backup-agent.service` |
| Rotate SSH key | re-run `ssh-keygen` on the device, authorize the new public key, re-run `--enroll` | replaces enrolled key |
| Disable destination | Destinations → **Disable** — *files are never deleted* | transfers stop being created for it |
| Revoke credential | Destinations → **Revoke device credential** — token dies at once | agent gets 401 until a new token is issued; local copies remain |

---

## E. Automatic backup workflow

### E.1 How scheduled jobs are created

`process_pending_backups` (cron every 15 minutes) does two things:

1. **Queues due scheduled backups** — idempotently, once per period:
   - `DAILY` at `CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME` (default `02:00`) in `CODEAXIS_BACKUP_TIMEZONE`,
   - `WEEKLY` on `CODEAXIS_BACKUP_SCHEDULE_WEEKLY_DAY` (default `0` = Monday),
   - `MONTHLY` on `CODEAXIS_BACKUP_SCHEDULE_MONTHLY_DAY` (default `1`),
   - **content kind `DATABASE` only** (⚠️ media files are never scheduled — Section K).
2. **Runs every `QUEUED` job** via the backup engine (`create_backup --process-queued`).

Audit action `SCHEDULED_BACKUP_QUEUED` is written for each new scheduled record.

### E.2 Manual Backup Now

Dashboard → **Backup Now** (hidden field `kind=DATABASE`) or **Backup media** (`kind=MEDIA`) → `queue_backup(MANUAL, …)` → detached `create_backup` process. Success message: *Backup BKP-… queued and started. Refresh to watch its status.* If the detached process cannot be spawned you get a warning: *… the scheduler will start it shortly.*

### E.3 Monitoring progress

| Where | What to watch |
| --- | --- |
| Dashboard *Recent backups* | Status badge: Queued → Running → Completed / Failed |
| **Backup history** `/system/backups/history/` | filters: Search (backup ID, filename, database), Backup type, Content, Creation status, Protection |
| **Details** page | size, checksums, compression/encryption method, per-destination transfers, manifest download |
| CLI | `python manage.py check_backup_health` (exit `1` when issues exist) |

### E.4 Identifying failures

- Badge **Failed** (red) on the record; *failure_reason* on the Details page (passed through `scrub_error` so secrets are not stored).
- Dashboard card **Failed backup jobs** (red when non-zero).
- Alert type `BACKUP_FAILED` on **Alerts** (`/system/backups/alerts/`).
- Health banner turns **Critical** when a failure occurred in the last 24 h or a CRITICAL alert is open.
- CLI: `python manage.py check_backup_health` → `Health issues: N failed backup(s)` and exit code 1.

### E.5 Retrying

| Failure | Retry method |
| --- | --- |
| Backup creation failed | Press **Backup Now** again (a new record is created; the failed one stays for audit). There is no in-place "retry backup" button |
| Transfer failed | **Details** page of the backup → **Retry** on that transfer row (`/system/backups/transfers/<id>/retry/`) → message *Retry queued for BKP-… -> <destination>* |
| Agent-side failure | automatic: exponential backoff 60 s → 120 s → … capped at 1 h (see Section Q for the unused retry-limit variable) |

### E.6 Confirming a successful backup

A backup counts as successful only when **all** of these are true:

1. `creation_status = Completed` and the *Locally verified* badge is present on the Details page,
2. `verify_backups --backup-id <id>` prints `<id>: OK`,
3. for offsite protection: a transfer row shows **Verified** with a timestamp, and the file exists in `local_store_path` on the device with a matching `sha256sum`.

### E.7 Worked example (illustrative)

> The following is an **illustrative example**, not a claim about your system's current state.

1. Cron at 02:00 Asia/Kolkata queues `BKP-20261123-020015-AB12` (`DAILY`, `DATABASE`, expiry 30 Nov 2026 under a 7-day policy).
2. The 15-minute job starts it; `pg_dump` runs into a `.part` file, encryption appends `.enc`, the file is renamed atomically, `sha256_encrypted` and the manifest are written, status → **Completed**, local verification OK.
3. A `PENDING` transfer exists for `CodeAxis-Offsite-Ubuntu-01`.
4. At 02:05 the device timer fires: heartbeat → pending list → SFTP download → local SHA-256 match → receipt with single-use nonce → server re-hashes → transfer **Verified** at 02:05:41.
5. Dashboard: *Latest successful backup* card shows the size and `02:00`; *Last external transfer* shows `CodeAxis-Offsite-Ubuntu-01 · verified`; *Open alerts* is empty.

---

## F. Understanding backup statuses

The implementation uses **two independent status fields** plus two flags. They do not overwrite each other.

### F.1 Creation status (`BackupRecord.creation_status`) — was the file made?

| Status | Label in UI | Meaning |
| --- | --- | --- |
| `QUEUED` | Queued | Record created; engine not started yet |
| `RUNNING` | Running | Engine is writing the artifact |
| `COMPLETED` | Completed | File stored, checksummed, locally verified (`last_verified_at` set) |
| `FAILED` | Failed | Engine error; `failure_reason` recorded; alert raised |

### F.2 Transfer status (`BackupTransfer.status`) — did an external device get it?

| Status | Badge on Details page | Meaning |
| --- | --- | --- |
| `PENDING` | *Pending transfer* (secondary) | Waiting for a device to pick it up |
| `TRANSFERRING` | *Transferring* (info) | Claimed by a client; agent downloads in progress |
| `TRANSFERRED` | *Transferred* (primary) | Bytes delivered, checksum not yet confirmed |
| `VERIFIED` | *Verified* (success, with timestamp) | Server re-verified the receipt: checksum + size + nonce + freshness |
| `FAILED` | *Failed* (danger) | Download/receipt failure; backoff before the next attempt |

> **Implementation note:** the shipped agent submits the receipt directly from `PENDING`, so in practice you will normally see **Pending transfer → Verified**. `Transferring`/`Transferred` only appear if something calls the `claim` endpoint explicitly (the server endpoint exists; the bundled agent does not use it). See Section Q, gap 8.

### F.3 Flags (not statuses)

| Flag | Where | Meaning |
| --- | --- | --- |
| `Protected` | badge on rows, Details page | Never deleted by retention; requires a reason; listed under **Protected backups** |
| `Expired` | *expiry* column / details | Expiry **date** computed from the policy at queue time (MANUAL backups have no expiry). Expiration makes a backup *eligible*; it does **not** delete it — the safety gate decides (Section H) |

### F.4 How the fields interact

```
creation_status:   QUEUED ──► RUNNING ──► COMPLETED ──► (FAILED)
                                        │
transfer status:   PENDING ─────────────┴──► VERIFIED        (happy path, shipped agent)
                                        └──► FAILED ──(retry)──► PENDING …
is_protected:      independent boolean; retention skips protected records entirely
expiry:            independent date; required but not sufficient for deletion
```

- A `FAILED` creation still keeps its transfer rows in `PENDING`; they are ignored until the backup completes (`pending_transfers` on the dashboard counts only transfers whose backup is `COMPLETED`).
- Retention can delete a server file only when creation is `COMPLETED`, the record is not protected, it is past expiry, no restore/transfer is in flight, **and** a `VERIFIED` transfer exists on an enabled destination (Section H).

### F.5 Practical example of the full path

1. `02:00` — record `BKP-20261123-020015-AB12` created **Queued**, transfer row **Pending transfer**.
2. `02:00:12` — engine starts → **Running**.
3. `02:03:44` — file written and verified → **Completed** + *Locally verified* badge; expiry `30 Nov 2026`.
4. `02:05:41` — device receipt accepted → **Verified** (Details page shows `Verified 23 Nov, 02:05`).
5. `30 Nov 2026` — expiry reached; the record stays until a retention run deletes the server file (allowed only because a verified external copy exists).
6. Optional — Super Administrator presses **Protect** with reason *"audit hold for Q4"* → **Protected**, never auto-deleted.

---

## G. Backup destination management

### G.1 Adding a destination

Dashboard → **Manage destinations** → **Register destination** (`/system/backups/destinations/add/`).

| Field | Rules | Example |
| --- | --- | --- |
| Name | required, unique (case-insensitive) | `CodeAxis-Offsite-Ubuntu-01` |
| Destination type | `Ubuntu/Linux (SFTP pull)` or `Local directory` | `Ubuntu/Linux (SFTP pull)` |
| Enabled | new destinations start enabled (a transfer row is created per backup while enabled) | ticked |
| Config | JSON object; keys `password`, `secret`, `token`, `private_key`, `passphrase` are rejected | `{"host": "dr.example.internal", "port": 22, "username": "codeaxis-sftp", "interval_seconds": 300}` |

After saving, the **device token is displayed once**; the row also shows a generated device identity. Audit action: `BACKUP_DESTINATION_REGISTERED`.

### G.2 Enabling and disabling

- **Disable** (button *Disable (files are never deleted)*): `BACKUP_DESTINATION_DISABLED`. New backups no longer get a transfer row for it; **existing backup files on the server and on the device are untouched**. If the destination still has pending transfers you first get a warning (*"'\<name\>' still has N pending transfer(s). Disabling it now will pause those copies; existing verified recovery files are not deleted."*) and the disable only happens after you confirm it (the form re-posts with `confirm=1`).
- **Enable**: `BACKUP_DESTINATION_ENABLED`; run `python manage.py synchronize_destinations` afterwards to create missing transfer rows for backups that were completed while it was disabled.

### G.3 Replacing a destination

There is no "replace" button. The safe procedure:

1. Register the **new** device as its own destination (D.2) and install the agent on it.
2. Confirm at least one **Verified** transfer for the backups you still need (Details page per backup).
3. Only then **Disable** the old destination (never delete files first).
4. Optionally **Revoke** the old credential once nothing depends on it.

### G.4 Revoking credentials

**Revoke device credential** → `BACKUP_DEVICE_CREDENTIAL_REVOKED`: the token stops working immediately (agent gets 401), the enrolled public key is no longer valid for API calls. ⚠️ Revocation never deletes backup files — on the server or on the device.

**Rotate device token** → `BACKUP_DEVICE_TOKEN_ROTATED`: new token shown once, old token dies instantly; you must update `/etc/codeaxis-backup-agent.yaml` on the device and restart the service.

### G.5 Online/offline status and heartbeat

- The agent POSTs a heartbeat every pass (`/system/backups/api/agent/heartbeat/`) with agent version, device identity and pending count.
- Dashboard **Registered devices** card: `online/total online`, plus *N enabled destinations*.
- Per-destination health (Destinations page and dashboard fleet card):

| State | Condition |
| --- | --- |
| Online | heartbeat within `CODEAXIS_BACKUP_DEVICE_HEARTBEAT_TIMEOUT` (default 900 s) |
| Stale | heartbeat older than the timeout but within 4× the timeout |
| Offline | heartbeat older than 4× the timeout |
| Never seen | no heartbeat ever received |

- CLI `check_backup_health` reports `Destinations: total=… online=… offline=… enabled=…` and fails if none are online.
- `synchronize_destinations` flags stale devices (and marks *No heartbeat received yet* for never-seen ones).

### G.6 Monitoring synchronization

| Signal | Where |
| --- | --- |
| Pending / failed / verified counts | Destinations list, dashboard *Pending transfers* card |
| Per-backup transfer rows | Backup **Details** page |
| Missing rows for old backups | `python manage.py synchronize_destinations` (adds them; `--dry-run` to preview) |
| Device-side log | `journalctl -u codeaxis-backup-agent.service -n 50 --no-pager` (no tokens in logs) |
| Pending not downloading | Section M, "Pending transfers not downloading" |

### G.7 Multiple destinations

- Every **enabled** destination receives its own transfer row for each queued/completed backup, so you can keep (for example) one on-site NAS device and one offsite Ubuntu device.
- Retention requires **at least one verified copy on an enabled destination**; a disabled destination's copies do not count.
- A destination that is disabled still holds its files — treat it as cold storage until you verify or delete them yourself.
- ⚠️ `Local directory` destinations are registered and monitored like any other, but **no application code copies files into them** — see Section Q, gap 6. Use SFTP-pull devices for real offsite copies.

### G.8 What happens to existing backups when a destination is disabled or replaced

| Situation | Effect on existing backups |
| --- | --- |
| Destination disabled | Server files: unchanged. Device files: remain on the device. New transfers: not created. Existing `PENDING` transfers for it remain but are not delivered |
| Credential revoked | Server files unchanged; device loses API access immediately (401) |
| Destination deleted | ❌ there is no delete-destination operation in the implementation — disable it instead |
| Retention run with the destination disabled | Its copies no longer satisfy the "verified external copy" gate, so the matching server files are **kept** (safety gate) |

---

## H. Retention policy management

### H.1 Default policy

| Backup type | Retention (defaults) | Field on the Retention page |
| --- | --- | --- |
| Daily | **7 days** | *Daily retention (days)* = `7` |
| Weekly | **4 weeks** | *Weekly retention (weeks)* = `4` |
| Monthly | **3 months** | *Monthly retention (months)* = `3` (evaluated as 30-day months) |
| Manual | **never auto-expires** | no field — MANUAL backups are excluded from retention entirely |
| Protected | **never automatically deleted** | protection flag on the backup |

Policy record: singleton `BackupRetentionPolicy` (defaults 7 / 4 / 3, *Daily run at* `03:00`, enabled). Changing it requires ticking *I understand and confirm this retention change*; audit action `RETENTION_POLICY_CHANGED`.

### H.2 Date-based example

Assume today is **23 November 2026** and the policy is 7 / 4 / 3:

| Backup | Created | Type | Retention window ends | Eligible on/after |
| --- | --- | --- | --- | --- |
| `BKP-20261116-020015-…` | 16 Nov 2026 | DAILY | 7 days → 23 Nov 2026 | 23 Nov 2026 |
| `BKP-20261110-020015-…` | 10 Nov 2026 | DAILY | expired | yes |
| `BKP-20261027-020015-…` | 27 Oct 2026 | WEEKLY | 4 weeks → 24 Nov 2026 | 24 Nov 2026 |
| `BKP-20260901-020015-…` | 1 Sep 2026 | MONTHLY | 3 months (90 days) → 30 Nov 2026 | 30 Nov 2026 |
| `BKP-20261120-…` | 20 Nov 2026 | MANUAL | never | never |

Eligibility is recomputed from the **current** policy at evaluation time (the stored `expiry` column is informational; lengthening retention later immediately makes older backups non-eligible again).

### H.3 How a backup becomes eligible — and why it may still remain

A backup becomes *eligible* only when it is `Completed`, past its retention window, not protected, and not referenced by an active restore or in-flight transfer.

**Eligible ≠ deleted.** The deletion safety gate (`retention_service.can_delete`) must pass **all** of these checks:

1. generation is `Completed`;
2. a stored file exists (`storage_path` present);
3. the backup is **not** protected;
4. no active restore job references it;
5. no transfer for it is currently `Transferring`;
6. it is expired under the current policy;
7. **a `Verified` external copy exists on an *enabled* destination** — otherwise a `RETENTION_BLOCKED` warning alert is raised and the server copy is kept;
8. **its decryption key is still available** — otherwise a `KEY_UNAVAILABLE` CRITICAL alert is raised and the server copy is kept.

Only when all eight pass does the file get deleted (metadata/history rows are always preserved). Failed attempts are logged as `RETENTION_DELETION_SKIPPED` / `RETENTION_DELETION_FAILED`.

> The in-repository documentation calls this the "10-check gate"; the code implements the eight checks above (the remaining wording in that document is covered by check 7's *enabled destination* requirement).

### H.4 How to run retention

| Method | Command / action | Notes |
| --- | --- | --- |
| Dashboard | **Retention** → **Run retention evaluation** | confirm dialog; success message *Retention run complete: N deleted, M retained, K failed* |
| CLI (scheduled) | `python manage.py apply_retention` | recommended cron `30 4 * * 0` |
| CLI (preview) | `python manage.py apply_retention --dry-run` | prints `[dry-run] deleted=… retained=…` and one line per kept backup with the reason |

Audit actions: `RETENTION_EVALUATED`, `RETENTION_DELETED`, `RETENTION_DELETION_SKIPPED`, `RETENTION_DELETION_FAILED`.

⚠️ **Nothing deletes automatically by itself.** The *Daily run at (HH:MM)* field is stored but no scheduler in the application reads it — you must install the `apply_retention` cron line (C.11) or press the button.

### H.5 Protecting and unprotecting

**Protect** — Details page → *Protection reason* (min 3 characters) → **Protect**:

- badge **Protected** appears on history rows, details and the dashboard *Protected backups* card;
- retention skips it completely (`is_expired` returns `False` for protected records);
- audit `BACKUP_PROTECTED`; listed under **Protected backups** (`/system/backups/protected/`).

**Unprotect** — Details page → **Unprotect** (or the list page): audit `BACKUP_UNPROTECTED`. ⚠️ Unprotecting makes the backup eligible again — it can be deleted by the next retention run once every other check passes. Never unprotect your last usable recovery copy.

### H.6 Why the only usable recovery copy must never be deleted

If the server file were deleted while no verified external copy exists, CodeAxis would have **zero** recovery points — an unrecoverable data-loss event. That is why check 7 is absolute: an expired backup with only a local copy is *kept* and an alert is raised. The same logic protects encrypted backups whose key disappeared (check 8).

---

## I. Manual backup procedure

1. **Open Backup & Recovery.** Sign in as Super Administrator → sidebar **System infrastructure** → **Backup & Recovery** (`/system/backups/`).
2. **Click Backup Now** (top right, gold button) for a database backup. Use **Backup media** (outline button) for application files.
   - Both buttons POST to `/system/backups/backups/now/` with `kind=DATABASE` or `kind=MEDIA`.
   - ⚠️ If the dashboard shows *Backups disabled by configuration*, set `CODEAXIS_BACKUP_ENABLED=true` (C-level environment change) and restart the app.
3. **Select the available backup options, if implemented.** There are no options to choose — the content kind is fixed by the button you press. Manual backups are always `MANUAL` type (no automatic expiry).
4. **Confirm the operation.** You will see a green message: *Backup BKP-YYYYMMDD-HHMMSS-XXXX queued and started. Refresh to watch its status.* (or a yellow warning that the scheduler will start it shortly).
5. **Monitor the job.** Refresh the dashboard: the *Recent backups* row moves **Queued → Running → Completed**. Full detail: **Backup history** → filter *Creation status* = Running/Completed.
6. **Inspect the generated backup.** Open **Details** and check:
   - file name (`codeaxis-database-manual-<stamp>.dump` or `.dump.enc`),
   - size and SHA-256 (`sha256_encrypted` / `sha256_archive`),
   - compression `pg_dump-custom(zlib)` (database) or `tar.gz` (media),
   - encryption method and key reference,
   - **Locally verified** badge, and the recovery manifest (**Download manifest** → `<backup_id>-manifest.json`).
7. **Confirm external synchronization.** Details page → *External transfers* section: one row per enabled destination, badge **Pending transfer** while waiting. Wait for the device timer (≤5 min) or run `agent.py --once` on the device.
8. **Confirm verification.** The badge becomes **Verified** with a timestamp; the dashboard *Last external transfer* card updates. CLI confirmation:

```bash
python manage.py verify_backups --backup-id BKP-20261123-141500-CD34   # → "…: OK"
python manage.py check_backup_health                                    # → "Backup system healthy." (exit 0)
```

**Expected results:** status `Completed`, at least one `Verified` transfer, `verify_backups` prints `OK`, no new alerts.

**Troubleshooting**

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| *Backup management is disabled by configuration.* | `CODEAXIS_BACKUP_ENABLED=false` | set to `true`, restart app |
| Stays **Queued** | detached job failed to start, cron missing | `python manage.py process_pending_backups` |
| **Failed** with *pg_dump: command not found* | client tools missing for the app user | install `postgresql-client`, verify PATH (C.3) |
| **Failed** with an encryption error | key file missing or mode not 0600 | C.4 |
| **Failed** *disk full* | storage volume exhausted | free space, run `apply_retention`, grow the volume |
| Transfer never leaves **Pending** | device offline/token/chroot problem | Section M |

---

## J. Complete restoration workflow

> ⚠️ **Restoration must NEVER happen automatically.** No cron job, service or background task in CodeAxis restores anything. Every restore is initiated and confirmed by a Super Administrator in the Recovery Center, with password re-authentication and a typed confirmation.

### J.1 Identify an appropriate recovery point

1. Dashboard → **Recovery Center** (`/system/backups/recovery/`) lists restorable candidates, or use **Backup history** with filters (Search = backup ID/filename/database; Backup type; Content; Creation status; Protection).
2. Prefer, in order: a **Verified** transfer to an enabled destination → most recent `Completed` backup before the incident → the correct `content_kind` (**Database** for DB recovery).
3. Note the backup ID (e.g. `BKP-20261123-020015-AB12`) — you will have to type it exactly in step 4 of the confirmation.

### J.2 Inspect verification status

On the backup **Details** page:

- `Completed` badge + **Locally verified** badge (means `last_verified_at` is set),
- `sha256_encrypted` (of the stored, possibly encrypted file) and `sha256_archive` (of the decrypted archive),
- manifest via **Download manifest** (`<backup_id>-manifest.json`, includes `postgres_version_required`).

CLI: `python manage.py verify_backups --backup-id <id>` → `<id>: OK`.

### J.3 Identify the destination containing the backup

Details page → *External transfers* table: destination name, status, verified timestamp, attempts. The device copy lives in the agent's `local_store_path` (default `/var/lib/codeaxis-backup-agent/backups/`) next to its manifest.

### J.4 Confirm encryption-key availability

- Dashboard **Encryption** card: *Key file configured: yes* and the key reference matching the backup's `encryption_key_id`.
- The Recovery Center eligibility list shows an `encryption_key` check (*key 'primary' available* / error text).
- Open alerts: `KEY_UNAVAILABLE` (CRITICAL) means at least one backup cannot be evaluated/restored until the key file is back in place.
- Proof: `python manage.py verify_backups --backup-id <id>` (verification decrypts).

### J.5 Obtain the backup

- **Normal case:** the file is already in `CODEAXIS_BACKUP_STORAGE_PATH` on the production server — nothing to fetch.
- **Server storage lost, device intact:** on the device locate `/var/lib/codeaxis-backup-agent/backups/<filename>` (and `<filename>.manifest.json`), copy it back to the server storage root **with the exact same file name**:

```bash
# [device] show what is available
ls -l /var/lib/codeaxis-backup-agent/backups/

# [device → server] example transfer (use your own host/user placeholders)
scp /var/lib/codeaxis-backup-agent/backups/<filename> \
    deploy@codeaxis.example.com:/var/lib/codeaxis/backup_storage/
scp /var/lib/codeaxis-backup-agent/backups/<filename>.manifest.json \
    deploy@codeaxis.example.com:/var/lib/codeaxis/backup_storage/
```

- **Whole host lost:** rebuild the CodeAxis host (application, `.env`, PostgreSQL, encryption key file), then copy the artifacts back as above. Media files must be restored separately (Section K).

### J.6 Validate its checksum

```bash
# [server] compare with sha256_encrypted from the manifest
sha256sum /var/lib/codeaxis/backup_storage/<filename>
# then let Django verify structure + checksum:
python manage.py verify_backups --backup-id <id>
```

Do not continue if either step disagrees with the manifest.

### J.7 Restore into a separate test database (recommended first step)

1. Recovery Center → **Restore…** on the chosen backup (`/system/backups/recovery/<uuid>/request/`).
2. *Restore target* = **Separate recovery database (recommended)**.
3. *Target database name*: leave **blank** to auto-generate `codeaxis_recovery_YYYYmmdd_HHMMSS`, or type your own name.
4. Submit → the job is created in `INITIATED` (nothing has run yet) → you land on the confirmation page.
5. Step 2 — confirmation form:
   - *Confirm your password* (your Super Administrator password),
   - *Type the backup ID to confirm* (exact `BKP-…`),
   - tick *I understand a pre-restoration backup will be created and verified first*,
   - press the run button.
6. What happens, in order: pre-restoration backup of the **current** database is created **and verified** → `RESTORING` → the archive is decrypted (if needed), structurally validated with `pg_restore --list` → the recovery database is created with `psql CREATE DATABASE "<name>"` → `pg_restore --no-owner --no-privileges` → `COMPLETED`.
7. On failure the job becomes `FAILED` with an error message; nothing further runs.

### J.8 Verify the restored database

```bash
# [server] example checks (use your own credentials via env, never hard-code)
psql -d codeaxis_recovery_20261123_141500 -c '\dt'          # tables present
psql -d codeaxis_recovery_20261123_141500 -c \
  "select count(*) from students_student;"                  # row counts look sane
psql -d codeaxis_recovery_20261123_141500 -c \
  "select max(created_at) from audit_auditlog;"              # data is from the expected point in time
```

Then (optional) point a **staging** CodeAxis instance at that database and click through students, payments, certificates and audit pages.

### J.9 Pre-restoration backup

You do not create it manually — the confirmation step does it: `create_pre_restore_backup()` queues a `MANUAL` database backup tagged `pre_restore: true`, runs it to `Completed`, and **verifies** it. If that snapshot fails, the restore aborts with *Pre-restoration backup failed: …*. The snapshot is linked to the job (`pre_restore_backup`) and is visible in Backup history; protect it if you intend to keep it.

### J.10 Controlled production restoration

Same two-step flow, with a stricter target:

1. **Restore…** → *Restore target* = **Production database (explicit extra confirmation)**.
2. *Target database name*: leave blank (it is then set to the production database name automatically) **or** type the production database name **exactly** — typing anything else is rejected with `Production confirmation must match '<name>'.` (The Recovery Center page displays the configured production database name so you can copy it correctly.)
3. Confirmation step: password + exact backup ID + acknowledgment tick → run.
4. The engine re-verifies the archive, then runs `pg_restore --clean --if-exists --no-owner --no-privileges` against the production database (existing objects are dropped and recreated in a controlled way).

> **WARNING — destructive.** Production restore replaces the contents of the live database. Take the automatic pre-restore snapshot, announce a maintenance window, and confirm the target name twice.

**If the production database no longer exists** (dropped/unavailable), create an empty database with the exact production name first, e.g. `createdb -O <app_owner> <production_db_name>`, then run the production restore — the engine does not create the production database for you.

**If the whole host is lost:** rebuild Django + PostgreSQL + `.env` + encryption key, restore media files (Section K), then perform a production restore of the database backup.

### J.11 Verify CodeAxis after restoration

- log in with a known Super Administrator account,
- students, programs, campaigns, enrollments and payments load with plausible data,
- certificates list loads and QR verification resolves for a known certificate,
- audit log shows the restore actions (`RESTORE_INITIATED`, `RESTORE_COMPLETED`),
- run `python manage.py check` and `python manage.py check_backup_health`,
- re-check that backups and the device agent still work (the next scheduled run should succeed).

### J.12 Inspect the restore audit log

Open the audit viewer at `/audit/` and filter by action:

| Action | Meaning |
| --- | --- |
| `RESTORE_INITIATED` | step 1 submitted (target mode + database recorded) |
| `RESTORE_COMPLETED` | restore finished (target mode, database, pre-restore backup ID in the details) |
| `RESTORE_FAILED` | engine error (scrubbed message) |
| `RESTORE_CANCELLED` | cancelled before execution |
| `RESTORE_REAUTH_FAILED` | wrong password at confirmation |

### J.13 Test restoration vs production restoration

| | Test (recovery database) | Production |
| --- | --- | --- |
| Target | new database `codeaxis_recovery_…` (created automatically) | live production database |
| Impact on live data | none | **replaces** live data (`--clean --if-exists`) |
| Typing confirmation | backup ID + password + tick | same, **and** the target name must match production |
| When to use | drills, schema checks, verifying a backup | only during a real incident or planned maintenance |
| Recommended frequency | monthly drill (Section N) | emergency only |

Both paths: manual initiation, password re-authentication, typed backup ID, automatic verified pre-restore snapshot, full audit. **Neither can be triggered by a schedule, an alert or another role.**

### J.14 Illustrative disaster scenario

> Illustrative example — not a claim about a real event.

1. **02:00** daily backup `BKP-20261123-020015-AB12` completes; at 02:05 the device `CodeAxis-Offsite-Ubuntu-01` marks it **Verified**.
2. **14:10** the production PostgreSQL service fails and the data volume is corrupted. CodeAxis is down.
3. The Super Administrator confirms from another host that the device holds the artifact:
   `ls -l /var/lib/codeaxis-backup-agent/backups/` → `codeaxis-database-daily-20261123-020015-123456.dump.enc` (+ manifest).
4. Host is rebuilt (application, `.env`, PostgreSQL, `/etc/codeaxis/backup.enc.key` restored from the offline key copy).
5. Artifact is copied back into `CODEAXIS_BACKUP_STORAGE_PATH` (J.5) and `sha256sum` matches the manifest (J.6); `verify_backups --backup-id BKP-20261123-020015-AB12` → `OK`.
6. Recovery Center → **Restore…** → **Separate recovery database** → confirm (password + `BKP-20261123-020015-AB12` + tick). Pre-restore snapshot of the (empty/broken) DB is taken, then the recovery DB is populated.
7. Row counts and a staging login verify the data (J.8).
8. Satisfied, the administrator repeats the flow with **Production database** during a maintenance window (J.10), then validates the live site (J.11).
9. Media files are restored from the last `MEDIA` backup (Section K).
10. `/audit/` shows `RESTORE_INITIATED` → `RESTORE_COMPLETED` with the pre-restore backup ID (J.12).

---

## K. Application files and certificate recovery

### K.1 What is backed up

| Content | Backed up? | How | Restored how |
| --- | --- | --- | --- |
| PostgreSQL database (students, payments, enrollments, exam results, certificate records, audit) | ✅ | `pg_dump` → `codeaxis-database-*.dump[.enc]` | Recovery Center (Section J) |
| Application media: student-uploaded documents, certificate PDFs/JPGs, certificate templates and other files under `MEDIA_ROOT` | ✅ **manual only** | `Backup media` button or `python manage.py create_backup --media` → `codeaxis-media-manual-*.tar.gz[.enc]` | ⚠️ **manual procedure** — the engine refuses media restores (below) |
| Scheduled media backups | ❌ not implemented | — | — |

### K.2 Database restoration vs media restoration

- **Database restoration** is a controlled, audited, two-step operation in the Recovery Center (Section J).
- **Media restoration** is a *file* operation. If you press **Restore…** on a media backup, the engine raises:

  > *Media restores are performed with the documented manual procedure (see RESTORATION.md); the engine restores database archives only.*

  and the job becomes `FAILED`. This is deliberate: bulk-overwriting a live media directory is not a safe automated step.

### K.3 Manual media recovery procedure (⚠️ operator-performed)

1. **Identify the point in time** — Backup history → filter *Content* = `MEDIA` (type `MANUAL`).
2. **Verify** — Details page checksums + `python manage.py verify_backups --backup-id <id>` → `OK`.
3. **Stage the archive** — copy the artifact (and its manifest) from the server storage or from the device's `local_store_path` to a work directory.
4. **Decrypt if needed** — if the filename ends in `.enc`, the file must be decrypted with the key at `CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE` using the same AES-256-GCM (`CAXBG1`) framing; the plaintext archive name is the filename without `.enc`.
5. **Take a safety copy of the current media directory** before touching it:

```bash
# [server] example — adjust paths to your MEDIA_ROOT
tar -czf /var/lib/codeaxis/media-pre-restore-$(date +%Y%m%d-%H%M%S).tar.gz -C /var/lib/codeaxis/media .
```

6. **Inspect the archive** (do not extract yet): `tar -tzf <archive> | head` — confirm paths are relative (no leading `/`, no `..`).
7. **Extract** into `MEDIA_ROOT` (or a staging directory you then sync), preserving ownership/permissions of the application user:

```bash
# [server]
tar -xzf <archive> -C /var/lib/codeaxis/media/
```

8. **Verify** — spot-check a certificate PDF, a student document and a template; confirm file sizes against the manifest.
9. **Restart / refresh** the application if needed and confirm the affected pages render.
10. **Record the action** — the media restore itself has no audit action in the implementation; note the backup ID, time and operator in your own change record.

### K.4 What is *not* covered

- Files stored **outside** `MEDIA_ROOT` and outside the database (custom paths, other services) are not backed up by this feature.
- There is **no** in-dashboard "download backup file" button — artifacts are retrieved from the server filesystem or from the device's `local_store_path` (manifests *can* be downloaded from the Details page).
- There is **no** manual "delete backup" button; deletion only happens through the retention safety gate (Section H).

---

## L. Monitoring and dashboard guide

### L.1 Where to look

| Page | URL |
| --- | --- |
| Backup & Recovery dashboard | `/system/backups/` |
| Backup history | `/system/backups/history/` |
| Backup details | `/system/backups/backups/<uuid>/` |
| Destinations | `/system/backups/destinations/` |
| Retention policy | `/system/backups/retention/` |
| Protected backups | `/system/backups/protected/` |
| Alerts | `/system/backups/alerts/` |
| Recovery Center | `/system/backups/recovery/` |
| Audit viewer | `/audit/` |

### L.2 Overall backup health banner

Shown at the top of the dashboard, plus the next scheduled run:

| Banner | Trigger condition |
| --- | --- |
| **Critical** (red) | any open CRITICAL alert **or** a backup failed in the last 24 hours |
| **Attention needed** (amber) | no successful backup yet, **or** failed transfers exist, **or** any alert is open |
| **Healthy** (green) | none of the above |

Subtitle: *Next scheduled run: \<date\> (Asia/Kolkata, daily 02:00)* — informational only; cron must still be installed (C.11).

### L.3 The eight summary cards

| Card | Shows | Turn it green/amber by |
| --- | --- | --- |
| **Latest successful backup** | size, completion time, backup type of the newest `Completed` record (or *No completed backups yet*) | run **Backup Now** and let it finish |
| **Last external transfer** | destination name + *verified* time of the newest `Verified` transfer (or *No verified transfers yet*) | get the agent online (Section D) |
| **Pending transfers** | count of `PENDING` transfers for completed backups; subtitle *N failed · M verified copies* | keep this at 0; press **Retry** on failed rows |
| **Registered devices** | `online/total online` and *N enabled destinations* | fix heartbeats (timer, token, network) |
| **Failed backup jobs** | total `Failed` records; subtitle *N of M completed* | fix the cause (Section M), then re-run |
| **Backup storage** | total bytes of completed backups; subtitle *Disk X% used* (+ *low space!* when free space is under `CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD`, default 10 %) | run retention, grow the volume |
| **Protected backups** | count of protected records (*Never auto-expire*) | review in **Protected backups**; unprotect only what you intend to expire |
| **Open alerts** | count + *View alerts →* | resolve alerts after investigating |

### L.4 Quick actions and primary buttons

| Control | Action |
| --- | --- |
| **Backup Now** (gold) | queue + start a manual **database** backup |
| **Backup media** (outline) | queue + start a manual **media** backup |
| *Backups disabled by configuration* badge | appears when `CODEAXIS_BACKUP_ENABLED=false` — both buttons are hidden |
| Quick actions row | **Backup history**, **Manage destinations**, **Retention**, **Protected backups**, **Recovery Center**, **Alerts** |
| **Recent backups** table (last 8) | columns Backup ID, Type (+content kind), Created, Size, Status badge (+ *Protected* badge), **Details** button; empty state: *No backups yet. Use "Backup Now" to create the first one.* |
| **Open alerts** panel | severity badge, message, time, **✓** resolve button; empty state *No open alerts.* |
| **Encryption** panel | `Enabled` + `AES-256-GCM` + key reference + *Key file configured: yes/no*, or `Disabled` with a warning that backups are stored unencrypted (development default) |

### L.5 Other status indicators you will use

| Indicator | Page | Meaning |
| --- | --- | --- |
| Creation badge Queued/Running/Completed/Failed | history, details | generation state |
| **Locally verified** badge | details | `last_verified_at` set (checksum + structure passed) |
| Transfer badges | details | Pending transfer / Transferring / Transferred / Verified / Failed |
| Overall transfer summary | details | `NO_DESTINATION` when a backup has no destination rows at all |
| Connection state | destinations list | Online / Stale / Offline / Never seen + heartbeat age |
| Pending/failed/verified counts per device | destinations list | from `device_health()` |
| Retention stats | Retention page | completed count, expired count, blocked count, protected count, last run |
| Restore job list | Recovery Center | job status, target, cancel button for pending jobs |

### L.6 Backup history and failure history

- Filters: **Search** (backup ID, filename or database), **Backup type**, **Content**, **Creation status**, **Protection** → **Apply**.
- Pagination at the bottom of the table.
- A *failure history* is the same table filtered by *Creation status* = **Failed** — the Details page then shows the scrubbed `failure_reason`.

### L.7 What to do when a warning or failure appears

| Signal | Immediate action |
| --- | --- |
| Health banner **Critical** | open **Alerts**, read the CRITICAL item, check the newest record in **Backup history** (Failed badge → Details → failure reason) |
| *Failed backup jobs* > 0 | fix the cause (Section M), press **Backup Now** to produce a fresh good copy, then protect the last known-good backup |
| *Pending transfers* > 0 and rising | **Manage destinations** → is the device Online? If not, Section M "Device offline"; if online, run `synchronize_destinations` and check the agent log |
| *Failed* transfers | Details → **Retry** (failed transfers are **not** re-queued automatically) |
| Device *Offline* / *Stale* | `systemctl status codeaxis-backup-agent.timer`, `journalctl -u codeaxis-backup-agent.service -n 50`, check token and network |
| *Backup storage — low space!* | `apply_retention --dry-run`, then `apply_retention`; consider growing the volume; check `df -h` |
| Open `RETENTION_BLOCKED` alert | an expired backup has **no verified external copy** — get the device online so the copy verifies; do **not** delete the server file |
| Open `KEY_UNAVAILABLE` alert | restore the encryption key file immediately (C.5); encrypted backups cannot be verified, restored or evaluated for retention until then |
| Open `TRANSFER_FAILED` | read `failure_reason` (Section M), fix, then **Retry** |
| Encryption card *Key file configured: no* while enabled | stop, restore the key file before the next backup runs |

---

## M. Troubleshooting guide

> Only commands verified against this implementation are listed. Run `python manage.py …` from the project directory as the user that runs Django (with the same environment file).

### M.1 `pg_dump` not found

| | |
| --- | --- |
| **Cause** | PostgreSQL client tools missing, or not on the app user's PATH |
| **Diagnostic** | `which pg_dump pg_restore psql` · `pg_dump --version` · Dashboard → Details → failure reason |
| **Safe solution** | `sudo apt-get install -y postgresql-client` (same or newer major version than the server), then re-run **Backup Now** |
| **Expected** | `which` prints paths; a new backup reaches `Completed` |

### M.2 Invalid database configuration

| | |
| --- | --- |
| **Cause** | wrong `DATABASES` settings/credentials, PostgreSQL not running, connection limits |
| **Diagnostic** | `python manage.py check` · `python manage.py shell -c "from django.db import connection; connection.ensure_connection(); print('db ok')"` |
| **Safe solution** | fix the environment variables used by `config/settings/base.py`, restart PostgreSQL and the app |
| **Expected** | `db ok`; backups succeed |

### M.3 Insufficient disk space

| | |
| --- | --- |
| **Cause** | storage volume full |
| **Diagnostic** | `df -h /var/lib/codeaxis/backup_storage` · dashboard **Backup storage** card · `python manage.py apply_retention --dry-run` |
| **Safe solution** | free space: `apply_retention` (only deletes fully eligible files), remove operator-created files, or grow the volume |
| **Expected** | free space returns; next backup completes. Note: the engine only refuses when free space is **0 bytes** — the `CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD` percentage is a dashboard warning, not a hard gate |

### M.4 Encryption failure

| | |
| --- | --- |
| **Cause** | key file missing, wrong permissions, wrong encoding, `CODEAXIS_BACKUP_ENCRYPTION_ENABLED` without a key file |
| **Diagnostic** | dashboard **Encryption** card · `sudo ls -l /etc/codeaxis/backup.enc.key` · failure reason on the Details page (e.g. *permissive mode*) |
| **Safe solution** | `sudo chmod 600 /etc/codeaxis/backup.enc.key`; ensure the file contains 64 hex / base64 / 32 raw bytes; restart the app |
| **Expected** | *Key file configured: yes*; new backups end in `.enc`; the system **never** falls back to plaintext |

### M.5 Missing encryption key

| | |
| --- | --- |
| **Cause** | key file deleted/rotated away; host rebuilt without the key |
| **Diagnostic** | `python manage.py verify_backups --backup-id <id>` (fails to decrypt) · open `KEY_UNAVAILABLE` alert |
| **Safe solution** | restore the key from the offline copy (C.5) to `CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE`, `chmod 600`, re-run verification |
| **Expected** | `BKP-…: OK`; retention can evaluate the backup again |

### M.6 SSH authentication failure

| | |
| --- | --- |
| **Cause** | wrong user, public key not authorized, agent key path wrong, password auth disabled |
| **Diagnostic** | **[device]** `sudo -u codeaxis-backup sftp -i /var/lib/codeaxis-backup-agent/.ssh/id_ed25519 codeaxis-sftp@dr.example.internal` · `journalctl -u codeaxis-backup-agent.service -n 50` · **[server]** `sudo tail -20 /var/log/auth.log` |
| **Safe solution** | re-add the device **public** key to the restricted account's `authorized_keys` (D.6); fix `sftp.key_path` in `/etc/codeaxis-backup-agent.yaml`; `chmod 600` the private key |
| **Expected** | `sftp>` prompt opens; agent pass reports no failures |

### M.7 SFTP permission denied

| | |
| --- | --- |
| **Cause** | chroot directory not owned by root / writable by others; file not readable by the SFTP user; wrong start directory |
| **Diagnostic** | **[server]** `sudo namei -l /var/lib/codeaxis/backup_storage/<filename>` · `sudo ls -ld /var/lib/codeaxis/backup_storage` · `getfacl` on the file |
| **Safe solution** | `sudo chown root:root <chroot>` and `chmod 755` on every path component; grant read access (`setfacl -m u:codeaxis-sftp:rX …`) or align ownership; keep `ChrootDirectory` pointing at the storage root (C.9) |
| **Expected** | the agent can `open()` the file at `storage_path`; download succeeds |

### M.8 Ubuntu device offline

| | |
| --- | --- |
| **Cause** | host down, network blocked (443/22), timer disabled, wrong `server_base_url` |
| **Diagnostic** | dashboard **Registered devices** (`online/total`) · **[device]** `systemctl status codeaxis-backup-agent.timer` · `curl -sS -o /dev/null -w '%{http_code}\n' https://codeaxis.example.com/system/backups/` |
| **Safe solution** | start/enable the timer, fix network/DNS/TLS, correct `server_base_url`, restart the service |
| **Expected** | destination shows **Online** within one heartbeat timeout (900 s default) |

### M.9 Agent not running

| | |
| --- | --- |
| **Cause** | config permissions (must be 0600), missing token, Python dependency failure, wrong config path |
| **Diagnostic** | `systemctl status codeaxis-backup-agent.service` · `journalctl -u codeaxis-backup-agent.service -n 50` · `sudo -u codeaxis-backup /opt/codeaxis-backup-agent/venv/bin/python /opt/codeaxis-backup-agent/agent.py --config /etc/codeaxis-backup-agent.yaml --once` |
| **Safe solution** | `chmod 600 /etc/codeaxis-backup-agent.yaml`; fix the token (rotate in the dashboard if needed); re-run `install.sh` if the venv is broken |
| **Expected** | `--once` prints a JSON summary with `"failed": 0` and exit code 0 |

### M.10 systemd timer not executing

| | |
| --- | --- |
| **Cause** | timer not enabled, unit file edited without `daemon-reload`, system clock issues |
| **Diagnostic** | `systemctl list-timers codeaxis-backup-agent.timer` · `systemctl is-enabled codeaxis-backup-agent.timer` · `systemctl status codeaxis-backup-agent.timer` |
| **Safe solution** | `sudo systemctl daemon-reload` (after editing units), `sudo systemctl enable --now codeaxis-backup-agent.timer`; check `OnBootSec`/`OnUnitActiveSec` |
| **Expected** | `list-timers` shows a *NEXT* column within ~5 minutes; journal entries appear every 5 minutes |

### M.11 Pending transfers not downloading

Check in order:

1. Backup is `Completed` (pending listing only serves completed backups).
2. Destination is **enabled** and the credential is not revoked — **[server]** `python manage.py check_backup_health` (reports `online=0` if no heartbeats).
3. The file exists where the agent's chroot resolves `storage_path` — **[server]** `sudo ls -l /var/lib/codeaxis/backup_storage/`.
4. The agent can authenticate — **[device]** run `--once` and read the error.
5. Transfer not blocked by backoff: after a **failure** the row is `FAILED` and the agent will **not** pick it up again until you press **Retry** on the Details page.
6. Back-fill missing rows: `python manage.py synchronize_destinations` (preview with `--dry-run`).

**Expected:** the transfer becomes `Verified` within one agent pass.

### M.12 Checksum mismatch

| | |
| --- | --- |
| **Cause** | corrupted transfer, disk issue on device or server, truncated download |
| **Diagnostic** | **[device]** `sha256sum /var/lib/codeaxis-backup-agent/backups/<filename>` vs manifest `sha256_encrypted` · **[server]** Details page failure reason *Agent checksum does not match server checksum.* |
| **Safe solution** | delete the corrupt local file on the device and press **Retry**; check disk health; the agent resumes from `.part` and re-verifies |
| **Expected** | agent pass reports the file verified; transfer `Verified`; `verify_backups --backup-id <id>` → `OK` |

### M.13 Verification receipt rejected

| | |
| --- | --- |
| **Cause** | timestamp outside the 300-second window (device clock skew), nonce already used, checksum/size mismatch, transfer already verified |
| **Diagnostic** | **[device]** `date -u` vs **[server]** `date -u` · journal output of the failing pass · transfer `failure_reason` |
| **Safe solution** | fix clock sync (`timedatectl set-ntp true` / NTP); press **Retry**; ensure only one agent instance runs per destination |
| **Expected** | receipt accepted → `TRANSFER_VERIFIED` in the audit log |

### M.14 Backup stuck in processing (Queued/Running)

| | |
| --- | --- |
| **Cause** | detached job crashed, cron missing, job lock held by a dead process, job exceeded `CODEAXIS_BACKUP_PROCESS_TIMEOUT` (3600 s) |
| **Diagnostic** | `python manage.py check_backup_health` · process list `ps aux \| grep create_backup` · **[server]** logs of the app/scheduler |
| **Safe solution** | `python manage.py process_pending_backups` (runs queued jobs); if a lock is stale, it expires after its TTL — do not delete rows by hand; investigate why the process died |
| **Expected** | the record moves to `Completed` or `Failed` with a reason |

### M.15 Retention not deleting expired backups

| Possible cause | Diagnostic | Safe solution |
| --- | --- | --- |
| Retention never runs | `Retention: … last_run=never` in `check_backup_health` | install the `apply_retention` cron (C.11) or press **Run retention evaluation** |
| Policy disabled | same output shows `enabled=False` | enable it on the Retention page (with confirmation tick) |
| No verified external copy | open `RETENTION_BLOCKED` alert; `apply_retention --dry-run` prints *No verified external recovery copy…* | get the device online and let transfers verify — **never** delete the server file manually |
| Key unavailable | `KEY_UNAVAILABLE` alert; dry-run prints *Decryption key unavailable* | restore the key file (M.5) |
| Backup protected | dry-run prints *Backup is protected* | unprotect only if intentional (H.5) |
| Backup type MANUAL | dry-run never lists manual backups | by design: manual backups never auto-expire |
| Still inside the window | dry-run prints *Retention period has not expired yet* | nothing to do |

**Expected:** `apply_retention --dry-run` lists `deleted=… retained=…` with a reason per retained backup; the real run removes only eligible files and keeps metadata.

### M.16 Restore failure

| Possible cause | Diagnostic | Safe solution |
| --- | --- | --- |
| Backup not eligible | Recovery Center shows failed checks (file missing, checksum, key) | fix the failing check first (M.5, M.12) |
| Pre-restoration backup failed | error message *Pre-restoration backup failed: …* | fix the backup engine (M.1–M.4) and retry |
| `pg_restore`/`psql` missing | error *pg_restore client tool is not installed.* | install `postgresql-client` (C.3) |
| Archive invalid | *Pre-restore verification failed…* / structure error | use a different recovery point; re-download from the device (J.5) |
| Wrong production confirmation | *Production confirmation must match '<name>'.* | type the exact production database name |
| Media backup selected | *Media restores are performed with the documented manual procedure…* | use Section K |
| Permission denied (another admin) | HTTP 403 *Only the administrator who initiated this restore may confirm it.* | the initiating Super Administrator must confirm, or start a new request |

**Expected:** job status `COMPLETED` and message *Restore completed into '<database>'.*

### M.17 PostgreSQL version incompatibility

| | |
| --- | --- |
| **Cause** | backup taken with a newer `pg_dump` than the target server, or restoring into an older major version |
| **Diagnostic** | manifest field `postgres_version_required` (**Download manifest**) · `pg_dump --version` · `psql --version` on the target host |
| **Safe solution** | install client tools at least as new as the server that must read the archive (`sudo apt-get install -y postgresql-client-<version>`); for a downgrade, restore into a matching/newer PostgreSQL instance first and migrate |
| **Expected** | `pg_restore --list <archive>` (run automatically during restore validation) prints the table of contents without errors |

---

## N. Recommended daily, weekly and monthly routine

### Daily (≈5 minutes)

- [ ] Open **Backup & Recovery** — health banner is **Healthy** (or triage **Critical** first).
- [ ] *Latest successful backup* card shows today's date/time.
- [ ] *Pending transfers* is `0` (or the pending rows are moving).
- [ ] *Registered devices* shows the device **Online**.
- [ ] *Failed backup jobs* is `0`; if not, open the failed record's Details and act (Section M).
- [ ] *Backup storage* has headroom (no *low space!* warning).
- [ ] `python manage.py check_backup_health` exits `0`.

### Weekly

- [ ] Review **Backup history** for the last 7 days (all scheduled runs present?).
- [ ] Open a recent backup's **Details** and confirm at least one **Verified** transfer (verified external copies exist).
- [ ] Inspect **Alerts** — resolve items you have actually fixed; leave unresolved problems visible.
- [ ] Check retention execution: Retention page *last run* / `Retention: … last_run=…` from `check_backup_health`.
- [ ] Review **Protected backups** — is the list still what you intend to keep forever?
- [ ] `python manage.py verify_backups --only-failed`.

### Monthly

- [ ] **Test restoration** into a recovery database (J.7–J.8) and record the result.
- [ ] Review encryption-key availability: Encryption card, `verify_backups` on an encrypted backup, offline key copy present and readable.
- [ ] Review destination credentials: rotate the device token if staff changed; confirm `authorized_keys` on the server matches the device.
- [ ] Review storage growth: *Backup storage* trend, `df -h`, retention still appropriate.
- [ ] Verify the disaster-recovery documentation (this manual's Section P) still matches your hostnames, paths and cron entries.
- [ ] Run `python manage.py apply_retention --dry-run` and read the reasons for anything retained.

---

## O. Security best practices

1. **Why credentials must remain secret.** The device bearer token grants the agent API for one destination. Store it only in `/etc/codeaxis-backup-agent.yaml` (0600) and your password manager. Never paste it into tickets, chat, screenshots or this repository. Only a Django password **hash** is stored server-side; rotate it if exposed (**Rotate device token**), which kills the old token instantly.
2. **Why private SSH keys must never be uploaded to the dashboard.** The destination form accepts non-secret JSON only and rejects keys named `password`, `secret`, `token`, `private_key`, `passphrase`. The enrollment API stores a **public** key. Private keys stay on the device under `/var/lib/codeaxis-backup-agent/.ssh/` (0600) and are never transmitted.
3. **How to protect encryption keys.** Keep `CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE` at mode `0600` (the engine refuses permissive modes), root-owned, outside the repository and outside `MEDIA_ROOT`; keep an offline copy; label it with `CODEAXIS_BACKUP_ENCRYPTION_KEY_REFERENCE`; never log its contents; rotate deliberately and keep the old key readable until every old backup is retired (C.5).
4. **Why backup devices should use restricted accounts.** The SFTP account must be `nologin`, chrooted, public-key only, with no forwarding — so a stolen device or leaked key yields at most read access to backup files, never a shell, never `SECRET_KEY`, never the database password, never CodeAxis itself. The server never accepts inbound connections from the device except the HTTPS agent API authenticated by the token.
5. **Why backup downloads must not be public.** Artifacts live outside the web root (`CODEAXIS_BACKUP_STORAGE_PATH`, recommended `0700`) and are never served by a public URL. The only in-dashboard download is the **manifest** (checksums and metadata, no secrets). Do not copy backup files into `MEDIA_ROOT`, a public bucket or an unauthenticated share.
6. **Why the only recovery copy must never be deleted.** Retention refuses to delete a server file without a `Verified` copy on an **enabled** destination (and with its key available). Do not work around this by deleting files manually, by disabling the destination "to clean up", or by unprotecting your last good backup — any of those can produce a state with zero recovery points.
7. **Why production restoration needs explicit confirmation.** It overwrites live data. The two-step flow (password re-authentication + typed backup ID + acknowledgment + target-name match) plus the automatic verified pre-restore snapshot exist to make an accidental or coerced single click impossible. Keep the recovery snapshot; verify it before you need it.
8. **General hygiene.** Keep `.env` out of git (placeholders only in `.env.example`); use Django's CSRF-protected forms for all dashboard actions (the agent API is bearer-authenticated and CSRF-exempt by design); review `/audit/` regularly; grep logs for `Bearer `, `token_hash` and `BEGIN .*PRIVATE KEY` (must be empty); run backups and restores only as the dedicated application user.

---

## P. Complete practical example

> All hostnames, usernames, tokens and keys below are **placeholders**. Replace them with your own values; never reuse the examples as real credentials.

**Scenario**

| Item | Value |
| --- | --- |
| Production server | `codeaxis.example.com` (illustrative) |
| External device | Ubuntu 22.04, device name `CodeAxis-Offsite-Ubuntu-01`, host `dr.example.internal` |
| Backup schedule | Daily at 02:00, weekly on **Sunday**, monthly on the **1st** |
| Retention | 7 days / 4 weeks / 3 months |
| Encryption | Enabled (AES-256-GCM) |
| Transfer | Restricted SSH/SFTP pull |
| Verification | SHA-256 (server + device) |
| Restoration | Manual Super Administrator approval only |

### P.1 Server environment (production host)

```bash
# [.env / systemd EnvironmentFile — placeholders]
CODEAXIS_BACKUP_ENABLED=true
CODEAXIS_BACKUP_STORAGE_PATH=/var/lib/codeaxis/backup_storage
CODEAXIS_BACKUP_TEMP_PATH=/var/lib/codeaxis/backup_storage/.tmp
CODEAXIS_BACKUP_TIMEZONE=Asia/Kolkata
CODEAXIS_BACKUP_ENCRYPTION_ENABLED=true
CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE=/etc/codeaxis/backup.enc.key
CODEAXIS_BACKUP_ENCRYPTION_KEY_REFERENCE=primary
CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME=02:00
CODEAXIS_BACKUP_SCHEDULE_WEEKLY_DAY=6
CODEAXIS_BACKUP_SCHEDULE_MONTHLY_DAY=1
CODEAXIS_BACKUP_DEVICE_HEARTBEAT_TIMEOUT=900
```

```bash
# [server] key + storage + tools
sudo install -m 600 /dev/null /etc/codeaxis/backup.enc.key
openssl rand -hex 32 | sudo tee /etc/codeaxis/backup.enc.key >/dev/null && sudo chmod 600 /etc/codeaxis/backup.enc.key
sudo mkdir -p /var/lib/codeaxis/backup_storage && sudo chown root:root /var/lib/codeaxis/backup_storage && sudo chmod 755 /var/lib/codeaxis/backup_storage
sudo apt-get install -y postgresql-client
# restart the Django application so the environment is reloaded
```

**What you see:** dashboard loads, health banner shows the next run at 02:00 Asia/Kolkata, Encryption card reads `Enabled · AES-256-GCM · Key file configured: yes`, *Latest successful backup* is empty.

### P.2 Cron (production host)

```cron
*/15 * * * * cd /srv/codeaxis && ./myenv/bin/python manage.py process_pending_backups >> var/log/backup_queue.log 2>&1
40 3 * * * cd /srv/codeaxis && ./myenv/bin/python manage.py synchronize_destinations >> var/log/backup_sync.log 2>&1
10 3 * * * cd /srv/codeaxis && ./myenv/bin/python manage.py verify_backups --only-failed >> var/log/backup_verify.log 2>&1
20 3 * * 1 cd /srv/codeaxis && ./myenv/bin/python manage.py check_backup_health >> var/log/backup_health.log 2>&1
30 4 * * 0 cd /srv/codeaxis && ./myenv/bin/python manage.py apply_retention >> var/log/backup_retention.log 2>&1
```

**What you see:** within 15 minutes a `DAILY` record appears (after 02:00) with status Queued → Completed; weekly runs appear on Sundays; monthly on the 1st.

### P.3 Retention policy (dashboard)

**Retention** → Daily `7`, Weekly `4`, Monthly `3`, *Daily run at* `03:00`, *Retention enabled* ticked, confirmation ticked → **Save retention policy**.
**Run retention evaluation** once to confirm the mechanics: *Retention run complete: 0 deleted, 0 retained, 0 failed.*

**What you see:** Retention page shows the policy and statistics; `check_backup_health` prints `Retention: enabled=True last_run=…`.

### P.4 Register the device (dashboard)

**Manage destinations** → **Register destination**:

- Name: `CodeAxis-Offsite-Ubuntu-01`
- Type: `Ubuntu/Linux (SFTP pull)`
- Enabled: ticked
- Config: `{"host": "dr.example.internal", "port": 22, "username": "codeaxis-sftp", "interval_seconds": 300}`

Submit → **copy the device token once** into a password manager.

**What you see:** the destination listed with state *Never seen*, `0 pending · 0 failed · 0 verified`.

### P.5 Restricted SFTP on the server

```bash
# [server] chroot = backup storage root (Section C.9)
sudo groupadd -r codeaxis-sftp
sudo useradd -r -g codeaxis-sftp -s /usr/sbin/nologin -d /var/lib/codeaxis-sftp codeaxis-sftp
sudo mkdir -p /var/lib/codeaxis-sftp && sudo chown root:root /var/lib/codeaxis-sftp && sudo chmod 755 /var/lib/codeaxis-sftp
sudo setfacl -R -m u:codeaxis-sftp:rX /var/lib/codeaxis/backup_storage
# /etc/ssh/sshd_config.d/90-codeaxis-sftp.conf: the Match block from C.9 with
# ChrootDirectory /var/lib/codeaxis/backup_storage
sudo sshd -t && sudo systemctl reload ssh
```

### P.6 Agent on the Ubuntu device

```bash
# [device]
sudo apt-get update && sudo apt-get install -y python3 python3-venv openssh-client
sudo ./install.sh                       # from backup_management/agent/
sudo nano /etc/codeaxis-backup-agent.yaml
```

```yaml
server_base_url: "https://codeaxis.example.com"
device_token: "REPLACE-WITH-DEVICE-TOKEN"      # placeholder — paste the token from P.4
local_store_path: "/var/lib/codeaxis-backup-agent/backups"
interval_seconds: 300
request_timeout: 60
sftp:
  host: "dr.example.internal"
  port: 22
  username: "codeaxis-sftp"
  key_path: "/var/lib/codeaxis-backup-agent/.ssh/id_ed25519"
  public_key_path: "/var/lib/codeaxis-backup-agent/.ssh/id_ed25519.pub"
```

```bash
sudo chown root:root /etc/codeaxis-backup-agent.yaml && sudo chmod 600 /etc/codeaxis-backup-agent.yaml
sudo systemctl restart codeaxis-backup-agent.service
sudo systemctl enable --now codeaxis-backup-agent.timer
sudo -u codeaxis-backup /opt/codeaxis-backup-agent/venv/bin/python \
  /opt/codeaxis-backup-agent/agent.py --config /etc/codeaxis-backup-agent.yaml --once
```

**What you see:** the `--once` run prints `{"pending": 0, "downloaded": 0, "skipped": 0, "failed": 0}`; the dashboard destination flips to **Online** with the agent version.

### P.7 First manual backup and verification

1. **Backup Now** → message *Backup BKP-20261123-020015-AB12 queued and started.*
2. Refresh → row **Completed** with *Locally verified*.
3. **Details** → file `codeaxis-database-manual-20261123-020015-123456.dump.enc`, compression `pg_dump-custom(zlib)`, encryption `AES-256-GCM`, one transfer **Pending transfer** → `CodeAxis-Offsite-Ubuntu-01`.
4. ≤5 minutes later → transfer badge **Verified 23 Nov, 02:05**; *Last external transfer* card shows the device.
5. **[server]** `python manage.py verify_backups --backup-id BKP-20261123-020015-AB12` → `…: OK`; `python manage.py check_backup_health` → `Backup system healthy.` (exit 0).
6. **[device]** `sha256sum /var/lib/codeaxis-backup-agent/backups/codeaxis-database-manual-20261123-020015-123456.dump.enc` matches the manifest.

### P.8 After the first verified copy

- Protect the first good backup: **Details** → reason `baseline recovery point` → **Protect** (badge *Protected*, card *Protected backups: 1*).
- Wait for the 02:00 cron run: a `DAILY` record appears the next morning with an automatic **Verified** transfer.
- Confirm weekly/monthly behaviour on the first Sunday and the 1st of the month.
- Schedule the monthly test restore (Section N).

### P.9 What the Super Administrator sees at every stage

| Stage | Dashboard state |
| --- | --- |
| Before any backup | *No backups yet. Use "Backup Now" to create the first one.*; health **Attention needed** (no last success) |
| Backup running | *Recent backups* row **Running**; refresh to watch |
| Backup completed, not yet transferred | row **Completed** + *Locally verified*; *Pending transfers: 1* (amber) |
| Transfer verified | *Pending transfers: 0*; *Last external transfer* = device + time; health **Healthy** |
| Device unplugged | *Registered devices* shows offline/`stale`; health **Attention needed**; no data loss (server copy intact) |
| Expired but unverified | `RETENTION_BLOCKED` alert; retention keeps the file |
| Disaster drill | Recovery Center: eligibility checks all green → recovery database restored → audit shows `RESTORE_INITIATED`/`RESTORE_COMPLETED` |

---

## Q. Known implementation gaps

Everything below was verified in the source code. Nothing here is a workaround — do not invent one that could compromise data safety.

| # | Gap | Impact on you |
| --- | --- | --- |
| 1 | **No scheduled media backups.** `backup_scheduler` queues `DATABASE` only; media exists only when you press **Backup media** or run `create_backup --media`. | Schedule your own media backup cadence (e.g. weekly manual run) and include it in Section N |
| 2 | **Retention has no internal scheduler.** `execution_schedule_time` ("Daily run at") is stored and validated but never read by any job. | Install the `apply_retention` cron or press **Run retention evaluation** |
| 3 | **`CODEAXIS_BACKUP_MAX_RETRIES` is unused.** Retries are unlimited with exponential backoff (60 s → capped 1 h); the variable is never read. | Do not rely on a retry ceiling; monitor `attempts` on transfer rows |
| 4 | **`CODEAXIS_BACKUP_AGENT_INTERVAL` is unused server-side.** The agent uses `interval_seconds` in its config plus the systemd timer (`OnUnitActiveSec=5min`). | Keep the config value and the timer equal (300) |
| 5 | **`CODEAXIS_BACKUP_SFTP_ENABLED` only shows a warning** on the Destinations page; it does not disable transfers. | Treat it as informational |
| 6 | **`Local directory` destinations never receive files.** The type is registered/validated (config `path` required) but no code writes to it — its transfers stay `Pending` forever. | Use `Ubuntu/Linux (SFTP pull)` for real offsite copies |
| 7 | **No server-side push backends.** `destinations/` contains SFTP/LOCAL backend classes (`get_backend`) that the engine never calls; the only delivery path is agent pull + receipt. | Follow Sections C–D exactly |
| 8 | **`Transferring` / `Transferred` are effectively unreachable** with the bundled agent: it never calls the `claim` endpoint, and `mark_transferred` has no caller. Normal path is `Pending` → `Verified`. | Judge transfers by `Pending`/`Verified`/`Failed` |
| 9 | **Low-storage threshold is display-only.** `check_disk_space()` is invoked with `required_bytes=0`, so backups only fail when free space reaches 0 bytes; `CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD` (10) drives a dashboard warning. (`DEPLOYMENT.md` overstates this as a hard gate.) | Watch the *Backup storage* card yourself |
| 10 | **Alert types `DEVICE_OFFLINE`, `SYNC_DELAYED`, `LOW_STORAGE` are never raised** — device-offline and low-space conditions appear only as dashboard states/warnings. | Use the dashboard + `check_backup_health` for those conditions |
| 11 | **Backup alerts are not delivered as notifications.** `alert_service` calls `emit_workflow_event(recipient="")`, which returns `False` immediately, so no email/in-app message is produced for backup alerts. | Rely on the **Alerts** page and CLI health checks, not on email |
| 12 | **Only some alert types attempt notification at all** (`BACKUP_FAILED`, local `VERIFICATION_FAILED`, `RESTORE_FAILED`, `KEY_UNAVAILABLE`); transfer failures and retention blocks are `notify=False` (alert row only). | Same as above |
| 13 | **`BackupDeviceCredential.secret_encrypted` is never written** — there is no HMAC shared-secret flow; device authentication is the bearer token only. | Rotate/revoke tokens to cut off a device |
| 14 | **Failed transfers need a manual Retry.** `pending_transfers()` selects `PENDING` only, and nothing resets `FAILED` → `PENDING` except the **Retry** button. | Press **Retry** after fixing a failure |
| 15 | **Media restoration is manual by design** (the engine raises an explicit error). | Section K |
| 16 | **No dashboard download of backup files, no manual delete, no destination deletion.** Manifests are downloadable; artifacts come from the filesystem/device; deletion only via retention; retire destinations by disabling. | Plan file access accordingly |
| 17 | **Existing docs contain two inaccuracies** that this manual corrects: `UBUNTU_AGENT_SETUP.md` claims the server copies files into the SFTP chroot and that the agent calls `claim/` (it does neither), and `DEPLOYMENT.md` describes a percentage free-space gate (display-only). | Follow Sections C.9 and D here |
| 18 | **Restore execution runs inside the HTTP request** (pre-restore snapshot + `pg_restore` are synchronous). Large databases may hit proxy/HTTP timeouts. | Use a long proxy timeout or run the restore from a session with no short idle timeout; keep the maintenance window realistic |
| 19 | **Not yet verified in real production** (per `IMPLEMENTATION_STATUS.md`): live `pg_dump`/restore at production scale, a real `sshd` chroot SFTP account, encryption-key rotation overlap, and cron/systemd behaviour on the production host. | Perform the monthly test restore (Section N) before you need it |
| 20 | The "10-check" retention gate wording in `RETENTION_POLICY.md` corresponds to the **eight checks** enumerated in H.3. | Use H.3 as the authoritative list |

**Production configuration still required after reading this manual**

- [ ] `.env`/systemd environment with the `CODEAXIS_BACKUP_*` values (Appendix C) — restart the app afterwards
- [ ] Encryption key file (0600) + offline copy
- [ ] `postgresql-client` tools on the app host
- [ ] Storage directory owned/permissioned correctly, outside the web root
- [ ] Restricted SFTP account + `sshd` `Match` block + `ChrootDirectory` at the storage root + device public key authorized
- [ ] Cron entries for `process_pending_backups`, `synchronize_destinations`, `verify_backups`, `check_backup_health`, `apply_retention`
- [ ] Agent installed, configured (0600), enrolled, timer enabled
- [ ] Destination registered and first transfer verified
- [ ] Monthly test-restore drill scheduled

---

## R. Final verification checklist

| Requirement | How it was verified | Status |
| --- | --- | --- |
| Every command in this manual exists | read `backup_management/management/commands/*.py` and `accounts/management/commands/create_superadministrator.py` | ✅ `create_backup`, `process_pending_backups`, `verify_backups`, `apply_retention`, `synchronize_destinations`, `check_backup_health`, `create_superadministrator` |
| Dashboard navigation paths | read `backup_management/urls.py` and `templates/backup_management/*.html` | ✅ sidebar group *System infrastructure* → *Backup & Recovery*; quick-action links match URL names |
| Model and status names | read `backup_management/models.py` | ✅ `DAILY/WEEKLY/MONTHLY/MANUAL`, `DATABASE/MEDIA`, `QUEUED/RUNNING/COMPLETED/FAILED`, `PENDING/TRANSFERRING/TRANSFERRED/VERIFIED/FAILED`, `INITIATED/PRE_BACKUP/RESTORING/COMPLETED/FAILED/CANCELLED`, alert types, `RECOVERY_DB/PRODUCTION` |
| Environment variable names | read `config/settings/base.py` and `.env.example` | ✅ Appendix C lists the 17 `CODEAXIS_BACKUP_*` settings with their real defaults |
| Management command names and flags | read each command file | ✅ Appendix A |
| Ubuntu agent setup | read `agent/agent.py`, `install.sh`, `uninstall.sh`, systemd units, `config.example.yaml`, `README.md` | ✅ Section D; discrepancies recorded in Section Q |
| Restoration procedure | read `views.restore_request/restore_confirmation` and `services/restoration_service.py` | ✅ Section J matches the code (auto recovery-DB name, production name match, password + typed ID + acknowledgment, pre-restore snapshot, media refusal) |
| Undocumented/incomplete features identified | cross-checked services, settings and docs | ✅ Section Q (20 items) |
| Automatic vs manual distinguished | — | see table below |

### Automatic vs manual

| Operation | Automatic? | Requires |
| --- | --- | --- |
| Daily/weekly/monthly database backup | ✅ automatic | cron + `CODEAXIS_BACKUP_SCHEDULE_*` |
| Media backup | ❌ manual | **Backup media** button / `create_backup --media` |
| Compression, encryption, checksum, manifest | ✅ automatic with each backup | key file when encryption enabled |
| Transfer to device | ✅ automatic | enabled destination + agent timer |
| Receipt verification → `Verified` | ✅ automatic | agent receipt (server re-verifies) |
| Failed transfer retry | ❌ manual | **Retry** button |
| Retention deletion | ❌ manual/CLI | cron `apply_retention` or **Run retention evaluation** |
| Protection/unprotection | ❌ manual | Details page |
| Device registration, token rotation, revocation | ❌ manual | Destinations page |
| Test restore | ❌ manual | Recovery Center, password + typed ID + tick |
| Production restore | ❌ manual | same, plus exact production database name |
| Media restore | ❌ manual | Section K procedure |
| Alerts resolution | ❌ manual | Alerts page ✓ |

---

## Appendix A — Management command reference

Run from the project directory as the application user with the production environment loaded.

| Command | Purpose | Typical cadence |
| --- | --- | --- |
| `python manage.py create_superadministrator` | Interactively create the **first** Super Administrator (prompts for password; refuses if one exists) | once at installation |
| `python manage.py create_backup --type MANUAL` | Create and run a manual **database** backup from the CLI | as needed |
| `python manage.py create_backup --type MANUAL --media` | Create and run a manual **media** backup | weekly (recommended) |
| `python manage.py create_backup --job <uuid>` | Execute an existing queued record (used by the detached process) | internal |
| `python manage.py create_backup --process-queued` | Execute all queued records | internal |
| `python manage.py process_pending_backups` | Queue due DAILY/WEEKLY/MONTHLY backups **and** run queued jobs | every 15 min |
| `python manage.py process_pending_backups --skip-schedule` | Run queued jobs without queueing new scheduled ones | on demand |
| `python manage.py verify_backups` | Verify all completed backups (checksum + structure), set `last_verified_at` | via cron `--only-failed` |
| `python manage.py verify_backups --backup-id BKP-…` | Verify one backup | before/after restore |
| `python manage.py verify_backups --only-failed` | Verify those not verified in the last 24 h | daily |
| `python manage.py apply_retention` | Evaluate policy and delete only fully eligible files | weekly (cron) / on demand |
| `python manage.py apply_retention --dry-run` | Preview deletions and retention reasons | before changing policy |
| `python manage.py synchronize_destinations` | Create missing transfer rows, flag stale heartbeats | daily (cron) |
| `python manage.py synchronize_destinations --dry-run` | Preview | on demand |
| `python manage.py check_backup_health` | Print health summary; **exit code 1** when issues exist | daily (cron) / monitoring |

---

## Appendix B — URL reference

Mounted at `/system/backups/` (`config/urls.py`), app namespace `backup_management`. All dashboard routes require the Super Administrator role (403 otherwise; anonymous → login).

| Method | Path | Name | Purpose |
| --- | --- | --- | --- |
| GET | `/system/backups/` | `dashboard` | dashboard (alias `/system/backups/dashboard/`) |
| GET | `/system/backups/history/` | `backup_history` | filtered history |
| GET | `/system/backups/backups/<uuid>/` | `backup_details` | backup detail + transfers |
| POST | `/system/backups/backups/<uuid>/protect/` | `protect_backup` | protect with reason |
| POST | `/system/backups/backups/<uuid>/unprotect/` | `unprotect_backup` | remove protection |
| GET | `/system/backups/backups/<uuid>/metadata/` | `download_metadata` | download `<backup_id>-manifest.json` |
| POST | `/system/backups/backups/now/` | `backup_now` | manual backup (`kind=DATABASE\|MEDIA`) |
| POST | `/system/backups/transfers/<int>/retry/` | `retry_transfer` | re-queue a failed transfer |
| GET | `/system/backups/destinations/` | `destination_list` | destinations list |
| GET/POST | `/system/backups/destinations/add/` | `destination_create` | register destination (token shown once) |
| GET/POST | `/system/backups/destinations/<uuid>/edit/` | `destination_update` | edit name/type/enabled/config |
| POST | `/system/backups/destinations/<uuid>/toggle/` | `destination_toggle` | enable/disable (confirm when pending) |
| POST | `/system/backups/destinations/<uuid>/revoke/` | `destination_revoke` | revoke device credential |
| POST | `/system/backups/destinations/<uuid>/rotate/` | `destination_rotate` | rotate device token |
| GET/POST | `/system/backups/retention/` | `retention_settings` | policy form + run evaluation |
| GET | `/system/backups/protected/` | `protected_backups` | protected list |
| GET | `/system/backups/alerts/` | `alerts_list` | alerts (filters: state, severity) |
| POST | `/system/backups/alerts/<int>/resolve/` | `alert_resolve` | resolve an alert |
| GET | `/system/backups/recovery/` | `recovery_center` | restore candidates + jobs |
| GET/POST | `/system/backups/recovery/<uuid>/request/` | `restore_request` | step 1: choose target |
| GET/POST | `/system/backups/recovery/jobs/<int>/confirm/` | `restore_confirmation` | step 2: password + typed ID (+ cancel) |

**Agent API** (bearer token on every request, CSRF-exempt, JSON only):

| Method | Path | Name |
| --- | --- | --- |
| POST | `/system/backups/api/agent/enroll/` | `agent_enroll` |
| POST | `/system/backups/api/agent/heartbeat/` | `agent_heartbeat` |
| GET | `/system/backups/api/agent/backups/pending/` | `agent_pending` |
| POST | `/system/backups/api/agent/transfers/<int>/claim/` | `agent_claim` (not used by the bundled agent) |
| POST | `/system/backups/api/agent/transfers/<int>/receipt/` | `agent_receipt` |
| POST | `/system/backups/api/agent/transfers/<int>/failure/` | `agent_failure` |

---

## Appendix C — Environment variable reference

Read at process start (`config/settings/base.py`); restart the application after changing them. Names only — never commit real values.

| Variable | Default | Effect |
| --- | --- | --- |
| `CODEAXIS_BACKUP_ENABLED` | `true` | master switch (dashboard hides the backup buttons when false) |
| `CODEAXIS_BACKUP_STORAGE_PATH` | `<project>/var/backup_management` | where artifacts and manifests are stored (keep outside the web root) |
| `CODEAXIS_BACKUP_TEMP_PATH` | `<storage>/.tmp` | staging directory for in-progress work |
| `CODEAXIS_BACKUP_TIMEZONE` | `TIME_ZONE` (e.g. `Asia/Kolkata`) | timezone for schedules and timestamps |
| `CODEAXIS_BACKUP_ENCRYPTION_ENABLED` | `false` | enable AES-256-GCM (fail-closed: no plaintext fallback) |
| `CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE` | *(empty)* | absolute path of the 32-byte key file (0600 required) |
| `CODEAXIS_BACKUP_ENCRYPTION_KEY_REFERENCE` | `primary` | label recorded per backup (`encryption_key_id`) |
| `CODEAXIS_BACKUP_SFTP_ENABLED` | `true` | informational warning toggle on the Destinations page |
| `CODEAXIS_BACKUP_AGENT_INTERVAL` | `300` | **unused server-side** (see Q.4) |
| `CODEAXIS_BACKUP_DEVICE_HEARTBEAT_TIMEOUT` | `900` | seconds before a device is no longer *Online* |
| `CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD` | `10` | percent-free threshold for the dashboard *low space!* warning (display-only) |
| `CODEAXIS_BACKUP_PROCESS_TIMEOUT` | `3600` | subprocess timeout (seconds) for backup/restore jobs |
| `CODEAXIS_BACKUP_MAX_RETRIES` | `5` | **unused** (see Q.3) |
| `CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME` | `02:00` | daily queue time (`HH:MM`) |
| `CODEAXIS_BACKUP_SCHEDULE_WEEKLY_DAY` | `0` | weekday for the weekly backup (`0`=Monday … `6`=Sunday) |
| `CODEAXIS_BACKUP_SCHEDULE_MONTHLY_DAY` | `1` | day of month (`1`–`28`) for the monthly backup |
| `CODEAXIS_PYTHON` | *(unset → interpreter running Django)* | optional override for the detached backup process interpreter |

> A separate legacy Phase-14 feature uses `BACKUP_*` variables (`BACKUP_SCHEDULE_TIME`, `BACKUP_DB_RETENTION_DAYS`, …) and commands (`backup_database`, `backup_media`, `backup_status`, `verify_backup`, `run_backup_scheduler`). They belong to that older subsystem; this manual covers only the `CODEAXIS_BACKUP_*` Backup & Recovery feature.

---

## Appendix D — Audit action reference

All rows are written through `audit.services.log_audit` and are visible in the audit viewer (`/audit/`). Values are summaries — audit rows never contain tokens, keys or passwords.

| Action | Trigger |
| --- | --- |
| `BACKUP_QUEUED` | any backup record created (manual or scheduled) |
| `SCHEDULED_BACKUP_QUEUED` | scheduler queues a due DAILY/WEEKLY/MONTHLY backup |
| `BACKUP_COMPLETED` / `BACKUP_FAILED` | engine lifecycle |
| `BACKUP_PROTECTED` / `BACKUP_UNPROTECTED` | protection changes |
| `BACKUP_METADATA_DOWNLOADED` | manifest download |
| `TRANSFER_VERIFIED` | agent receipt accepted (checksum match) |
| `TRANSFER_FAILED` | transfer failure recorded |
| `TRANSFER_RETRIED` | **Retry** pressed |
| `BACKUP_DESTINATION_REGISTERED` / `_MODIFIED` / `_ENABLED` / `_DISABLED` | destination lifecycle |
| `BACKUP_DEVICE_ENROLLED` / `BACKUP_DEVICE_TOKEN_ROTATED` / `BACKUP_DEVICE_CREDENTIAL_REVOKED` | credential lifecycle |
| `RETENTION_POLICY_CHANGED` | retention form saved with confirmation |
| `RETENTION_EVALUATED` | retention run (dashboard or CLI) |
| `RETENTION_DELETED` / `RETENTION_DELETION_SKIPPED` / `RETENTION_DELETION_FAILED` | per-backup retention outcome |
| `BACKUP_ALERT_RESOLVED` | alert resolved on the Alerts page |
| `RESTORE_INITIATED` | step 1 submitted |
| `RESTORE_COMPLETED` / `RESTORE_FAILED` | restore execution outcome |
| `RESTORE_CANCELLED` | cancelled before execution |
| `RESTORE_REAUTH_FAILED` | wrong password at confirmation |

---

*End of manual. This document is operational guidance for the CodeAxis Super Administrator; the implemented source code of the `backup_management` application remains the implementation source of truth. No application code, settings, models, migrations or database records were modified in producing it.*
