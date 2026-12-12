# Backup & Recovery Management

The CodeAxis Backup & Recovery Management System provides automated
PostgreSQL and application-media backups, encrypted offsite
synchronization to registered Ubuntu/Linux devices (pull model),
integrity verification, safe retention, protected recovery points,
manual disaster restoration and a Super Administrator dashboard.

> The feature is controlled **exclusively by the Super Administrator**.
> Every page and action is enforced server-side
> (`accounts.permissions.super_administrator_required`).

## Contents

| File | Purpose |
| --- | --- |
| `README.md` | This file - architecture, quick start, commands |
| `DEPLOYMENT.md` | Production installation, env vars, scheduling, monitoring |
| `GOOGLE_DRIVE.md` | Optional Google Drive destination: setup, OAuth, uploads, troubleshooting |
| `UBUNTU_AGENT_SETUP.md` | Device registration, restricted SFTP, agent install |
| `RESTORATION.md` | Disaster recovery and database/media restore procedures |
| `RETENTION_POLICY.md` | Retention configuration and the deletion safety gate |
| `SECURITY.md` | Threat model, credentials, encryption, key management |
| `agent/README.md` | Standalone agent install/operations manual |

## Architecture

```
Super Administrator (browser)
        │  HTTPS  /system/backups/*
        ▼
Django views (thin) ──► services ──► Django ORM ──► PostgreSQL
        │                  │
        │                  ├─ backup_service      queue + pg_dump/tar.gz + encrypt
        │                  ├─ backup_scheduler    daily/weekly/monthly periods
        │                  ├─ backup_verification SHA-256 + structure checks
        │                  ├─ transfer_service    claim / receipt / backoff
        │                  ├─ destination_service tokens, heartbeat, health
        │                  ├─ retention_service   10-check deletion gate
        │                  ├─ restoration_service manual restore engine
        │                  ├─ alert_service       dedup + notifications
        │                  └─ locking_service     cross-process job locks
        │
        │  metadata API (HTTPS, Bearer device token)
        ▼
Ubuntu destination device  ◄──SFTP pull──  restricted sshd account
  backup_management/agent/agent.py            (public key only, no shell)
```

Key properties:

- **Pull architecture**: the device initiates every connection; no
  inbound ports beyond the normal HTTPS/SSH the server already serves.
- **No Celery**: a management command processes the queue; long jobs
  run in a detached child process spawned with `sys.executable`
  (`spawn_detached_job`), never inside an HTTP request.
- **Idempotent**: unique partial constraint
  (`bm_unique_scheduled_period`) prevents duplicate scheduled runs;
  job locks prevent double execution; agents skip already-verified
  local copies.
- **Metadata is history**: retention deletes only the artifact file;
  the `BackupRecord` row, checksums and audit trail are preserved.

## Application layout

```
backup_management/
├── models.py                 BackupRecord, BackupDestination,
│                             BackupDeviceCredential, BackupTransfer,
│                             BackupRetentionPolicy, BackupAlert,
│                             BackupRestoreJob, BackupJobLock
├── views.py                  admin dashboard (thin, Super Admin only)
├── agent_views.py            device API (Bearer token, CSRF-exempt)
├── forms.py                  Destination/Retention/Restore forms
├── urls.py                   mounted at /system/backups/
├── permissions.py            super_administrator_required re-export
├── admin.py                  read-only admin (secrets excluded)
├── destinations/             pluggable storage backends (base/sftp/local)
├── services/                 all business rules (see above)
├── management/commands/      create_backup, process_pending_backups,
│                             apply_retention, verify_backups,
│                             check_backup_health,
│                             synchronize_destinations
├── agent/                    standalone pull agent + installer
├── templates/backup_management/   10 dashboard templates
└── tests/                    161 tests (see Phase 8)
```

## Quick start (development)

```bash
# 1. migrations + checks
myenv/bin/python manage.py migrate
myenv/bin/python manage.py check

# 2. open the dashboard (Super Administrator only)
#    /system/backups/

# 3. run a manual backup in the foreground (no detached process)
myenv/bin/python manage.py create_backup             # PostgreSQL database
myenv/bin/python manage.py create_backup --media     # application files/media

# 4. verify stored files
myenv/bin/python manage.py verify_backups

# 5. health summary (exit 1 on critical issues - cron friendly)
myenv/bin/python manage.py check_backup_health

# 6. scheduler + queue (what cron runs)
myenv/bin/python manage.py process_pending_backups

# 7. tests
myenv/bin/python manage.py test backup_management
myenv/bin/python manage.py test          # full regression
```

## URL map (all under `/system/backups/`)

| URL | Name | Purpose |
| --- | --- | --- |
| `/` | `dashboard` | Overview: health, fleet, alerts, recent backups |
| `/history/` | `backup_history` | Searchable backup history |
| `/backups/<uuid>/` | `backup_details` | Detail, transfers, verification, protect |
| `/backups/now/` | `backup_now` | Queue manual DB/media backup (POST) |
| `/backups/<uuid>/metadata/` | `download_metadata` | Recovery manifest (JSON) |
| `/destinations/` | `destination_list` | Devices, health, pending transfers |
| `/destinations/add/` | `destination_create` | Register device (token shown once) |
| `/retention/` | `retention_settings` | Policy + run retention |
| `/protected/` | `protected_backups` | Protected recovery points |
| `/recovery/` | `recovery_center` | Restore jobs + eligibility |
| `/alerts/` | `alerts_list` | Backup/transfer/restore alerts |
| `/api/agent/...` | `agent_*` | Device API (Bearer token) |

The legacy Phase-14 endpoint `GET /system/backups/status/` continues to
resolve to `core` and is untouched.

## Management commands

| Command | Purpose |
| --- | --- |
| `create_backup [--media] [--type MANUAL\|DAILY\|...] [--job UUID]` | Queue + run one backup |
| `create_backup --process-queued` | Process up to 10 queued jobs now |
| `process_pending_backups [--skip-schedule]` | Evaluate schedule + process queue |
| `apply_retention [--dry-run]` | Run the retention gate; delete only eligible files |
| `verify_backups [--backup-id] [--only-failed]` | Re-verify checksums/structure |
| `check_backup_health` | Monitoring summary; non-zero exit on problems |
| `synchronize_destinations [--dry-run]` | Backfill transfer rows; flag stale devices |

## Scheduling (production)

See `DEPLOYMENT.md` for the full runbook. Short version:

```cron
# every 15 minutes - queue due scheduled runs + process the queue
*/15 * * * * cd /srv/codeaxis && ./myenv/bin/python manage.py process_pending_backups >> var/log/backup_queue.log 2>&1
# daily verification + health
10 3 * * * cd /srv/codeaxis && ./myenv/bin/python manage.py verify_backups >> var/log/backup_verify.log 2>&1
# retention (safety gate applies automatically)
30 4 * * 0 cd /srv/codeaxis && ./myenv/bin/python manage.py apply_retention >> var/log/backup_retention.log 2>&1
```

The queue processor also runs the daily/weekly/monthly scheduler
(`backup_scheduler.create_due_scheduled_backups`) so one entry point
drives everything.

## Design decisions

- **Encryption**: AES-256-GCM via the Python `cryptography` package
  (already a project dependency); custom `CAXBG1` framed format with a
  per-file 12-byte nonce. No external `age` binary.
- **Compression**: `pg_dump --format=custom` (built-in zlib) for
  databases; `tar.gz` for media.
- **Namespace**: all settings use `CODEAXIS_BACKUP_*` so they never
  collide with the Phase-14 `BACKUP_*` settings (both systems coexist).
- **Future backends**: `destinations/base.py` defines the storage
  backend interface; SFTP is one implementation, not a hard dependency
  (S3/R2/MinIO can be added without touching the engine).
