# Deployment Guide - Backup & Recovery Management

Development and production instructions are clearly separated.
**Never put real secrets in files that are committed to git.**

---

## 1. Prerequisites

- Python 3.10+ (project venv, e.g. `myenv/`)
- PostgreSQL 14+ **server** and **client utilities** (`pg_dump`,
  `pg_restore`, `psql`) on the machine that runs the jobs
- `cryptography` package (installed with project requirements)
- Disk space for backups: plan for `2-3x` the compressed database size

Verify client tools:

```bash
pg_dump --version
pg_restore --version
psql --version
```

---

## 2. Installation (development)

```bash
cd /path/to/certify
source myenv/bin/activate
pip install -r requirements.txt          # includes cryptography
python manage.py migrate
python manage.py check
python manage.py test backup_management
```

Create the first Super Administrator (interactive, no hard-coded
passwords):

```bash
python manage.py shell -c "
from accounts.models import User
import getpass
u = input('Username: ')
e = input('Email: ')
p = getpass.getpass('Password: ')
User.objects.create_user(username=u, email=e, password=p,
                         role=User.Role.SUPER_ADMINISTRATOR)
print('Created.')
"
```

---

## 3. Environment configuration

Append to `.env` (placeholders only - see `.env.example`):

```bash
# --- Backup & Recovery Management (CODEAXIS_BACKUP_* namespace) ---
CODEAXIS_BACKUP_ENABLED=true
CODEAXIS_BACKUP_STORAGE_PATH=/srv/codeaxis/var/backup_management
CODEAXIS_BACKUP_TEMP_PATH=/srv/codeaxis/var/backup_management/tmp
CODEAXIS_BACKUP_TIMEZONE=Asia/Kolkata

# Encryption: generate the key in Phase 5 of this file BEFORE enabling.
CODEAXIS_BACKUP_ENCRYPTION_ENABLED=true
CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE=/etc/codeaxis/backup_encryption.key
CODEAXIS_BACKUP_ENCRYPTION_KEY_REFERENCE=primary

CODEAXIS_BACKUP_SFTP_ENABLED=true
CODEAXIS_BACKUP_AGENT_INTERVAL=300
CODEAXIS_BACKUP_DEVICE_HEARTBEAT_TIMEOUT=900
CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD=10
CODEAXIS_BACKUP_PROCESS_TIMEOUT=3600
CODEAXIS_BACKUP_MAX_RETRIES=5

# Schedules (evaluated in CODEAXIS_BACKUP_TIMEZONE)
CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME=02:00
CODEAXIS_BACKUP_SCHEDULE_WEEKLY_DAY=0      # 0=Monday .. 6=Sunday
CODEAXIS_BACKUP_SCHEDULE_MONTHLY_DAY=1     # 1-28

# --- Optional Google Drive destination (see GOOGLE_DRIVE.md) ---
# Leave empty to keep the feature inactive; backups are unaffected.
GOOGLE_DRIVE_CLIENT_ID=
GOOGLE_DRIVE_CLIENT_SECRET=
GOOGLE_DRIVE_REDIRECT_URI=
# GOOGLE_DRIVE_UPLOAD_CHUNK_BYTES=8388608
```

Notes:

- The `CODEAXIS_BACKUP_*` namespace is **separate** from the Phase-14
  `BACKUP_*` variables; both systems may be enabled side by side.
- `CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME=02:00` matches the project-wide
  02:00 Asia/Kolkata requirement; the scheduler is timezone-aware even
  when the host runs UTC.

Restart the application after changing `.env`.

---

## 4. Production backup directory setup

```bash
sudo mkdir -p /srv/codeaxis/var/backup_management/tmp
sudo chown -R www-data:www-data /srv/codeaxis/var/backup_management
sudo chmod 700 /srv/codeaxis/var/backup_management
```

The application refuses to store backups on a filesystem with less
than `CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD` percent free
(`check_disk_space`).

---

## 5. Encryption setup (recovery-key preservation)

```bash
sudo mkdir -p /etc/codeaxis
# generate a 32-byte key (hex)
sudo python3 -c "import secrets; print(secrets.token_hex(32))" \
  | sudo tee /etc/codeaxis/backup_encryption.key >/dev/null
sudo chmod 600 /etc/codeaxis/backup_encryption.key
sudo chown root:root /etc/codeaxis/backup_encryption.key
```

Rules enforced by `services/backup_encryption.py`:

- Key file mode must be `0600` (any group/other bit → hard failure).
- Accepted formats: 64-char hex, 44-char URL-safe base64, or raw
  32 bytes.
- **There is no plaintext fallback** when
  `CODEAXIS_BACKUP_ENCRYPTION_ENABLED=true`: if the key is missing the
  backup fails loudly (and existing encrypted backups become
  unrestorable - see `RESTORATION.md` § recovery-key preservation).

**Back the key up separately** (password manager / offline copy). Losing
it makes every encrypted backup unusable.

---

## 6. Scheduling (copy-paste ready)

### Option A - cron (recommended)

```cron
# CodeAxis backup & recovery - all times Asia/Kolkata via CRON_TZ
CRON_TZ=Asia/Kolkata

# every 15 min: scheduler due-check + queue processing (detached jobs)
*/15 * * * * cd /srv/codeaxis && ./myenv/bin/python manage.py process_pending_backups >> var/log/backup_queue.log 2>&1

# daily verification of stored files
10 3 * * * cd /srv/codeaxis && ./myenv/bin/python manage.py verify_backups --only-failed >> var/log/backup_verify.log 2>&1

# weekly health report (alert-friendly exit code)
20 3 * * 1 cd /srv/codeaxis && ./myenv/bin/python manage.py check_backup_health >> var/log/backup_health.log 2>&1

# retention evaluation (Sunday 04:30) - safety gate always applies
30 4 * * 0 cd /srv/codeaxis && ./myenv/bin/python manage.py apply_retention >> var/log/backup_retention.log 2>&1

# backfill missing transfer rows + stale device flags (daily)
40 3 * * * cd /srv/codeaxis && ./myenv/bin/python manage.py synchronize_destinations >> var/log/backup_sync.log 2>&1

# optional: Google Drive uploads (no-op unless the destination is
# configured, connected and enabled - see GOOGLE_DRIVE.md)
*/15 * * * * cd /srv/codeaxis && ./myenv/bin/python manage.py process_google_drive_uploads >> var/log/backup_gdrive.log 2>&1
```

### Option B - systemd timers

```ini
# /etc/systemd/system/codeaxis-backup-queue.service
[Unit]
Description=CodeAxis backup queue processor
After=postgresql.service

[Service]
Type=oneshot
WorkingDirectory=/srv/codeaxis
ExecStart=/srv/codeaxis/myenv/bin/python manage.py process_pending_backups
User=www-data
```

```ini
# /etc/systemd/system/codeaxis-backup-queue.timer
[Unit]
Description=Run CodeAxis backup queue every 15 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=15min
AccuracySec=1min

[Install]
WantedBy=timers.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now codeaxis-backup-queue.timer
systemctl list-timers codeaxis-backup-queue.timer
```

Repeat for `verify_backups` / `apply_retention` timers as needed.

> Long backups never run inside the web request: `backup_now` only
> queues and spawns a detached child (`spawn_detached_job`), so web
> workers stay responsive regardless of backup size.

---

## 7. Monitoring

- Dashboard: `/system/backups/` - overall health, fleet online count,
  pending/failed transfers, open alerts, storage usage.
- CLI: `python manage.py check_backup_health` (exit `1` when critical).
- Alerts: failed backups, failed transfers, blocked retention, missing
  keys and failed restores raise `BackupAlert` rows and notify the
  Super Administrator role (1-hour dedup cooldown).
- Audit: every queue/complete/protect/rotate/restore/retention action
  writes an `AuditLog` row.

Suggested cron wrapper that pages on failure:

```bash
*/15 * * * * cd /srv/codeaxis && ./myenv/bin/python manage.py process_pending_backups || curl -sS "$ALERT_WEBHOOK" -d "codeaxis backup queue failed"
```

---

## 8. Database migrations

```bash
python manage.py makemigrations --check   # no pending model changes
python manage.py migrate                   # applies backup_management 0001
python manage.py check
```

Never edit or reset applied migrations; never touch the database
outside Django migrations.

---

## 9. Credential rotation (devices)

Dashboard → Destinations:

- **Rotate token** - issues a new device token (shown once); the old
  token stops working immediately. Update
  `/etc/codeaxis-backup-agent.yaml` on the device and restart the
  service.
- **Revoke** - permanently disables the credential; existing backup
  files are never deleted.
- **Disable** - pauses transfers; warns while transfers are pending;
  verified recovery files are preserved.

SSH public keys: remove the old key from the destination account and
re-enroll with `agent.py --enroll`.

---

## 10. Troubleshooting

| Symptom | Check |
| --- | --- |
| Backups stay `QUEUED` | `process_pending_backups` cron/timer; `check_backup_health` |
| Google Drive uploads stay pending | Destination enabled **and** connected? `GOOGLE_DRIVE_*` env set? `process_google_drive_uploads` cron installed? See `GOOGLE_DRIVE.md` § troubleshooting |
| `pg_dump` failures | Client tools installed? `CODEAXIS_BACKUP_*` env loaded? Logs show scrubbed reason |
| Encryption errors | Key file exists, mode `0600`, matches `CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE` |
| Transfers stuck `PENDING` | Device online? Token valid? `synchronize_destinations`; dashboard fleet card |
| Transfers `FAILED` with backoff | Network from device; `next_attempt_at` shown in history; retry button |
| Device never seen | `agent.py --once` manually on device; check `agent.log`; port 443/22 outbound |
| Retention keeps everything | Expected: gate requires a **verified external copy** - see `RETENTION_POLICY.md` |
| Low storage warnings | Free space below `CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD`; run `apply_retention` |
| Restore refused | Eligibility checks on Recovery Center; `verify_backups` output |

Log locations (defaults): `var/log/backup_*.log`, agent
`/var/log/codeaxis-backup-agent/agent.log`.

---

## 11. Uninstall / rollback

The feature is additive. To disable without touching data:

```bash
# .env
CODEAXIS_BACKUP_ENABLED=false
```

This stops queueing and makes the dashboard/backup-now actions report
that the feature is disabled, while all records, audit rows and files
remain intact. Removal of the app itself is intentionally not automated
(data preservation rule).
