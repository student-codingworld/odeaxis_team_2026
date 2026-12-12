# CodeAxis Backup Runbook

Unattended PostgreSQL and media backups, retention, verification, restore
procedures and failure recovery. Implemented in `core/backups.py` with
management commands under `core/management/commands/`.

## What is backed up

| Kind | Tool | Format | Contents |
|---|---|---|---|
| `database` | `pg_dump --no-owner --no-privileges` | `.sql.gz` | Full PostgreSQL schema + data |
| `media` | Python `tarfile` | `.tar.gz` | Entire `MEDIA_ROOT` (submissions, proofs, certificates, banners, thumbnails) |

Every run creates a `core.BackupRecord` (status, filename, size, SHA-256,
scrubbed error). Credentials and tokens are **never** stored in records,
printed by commands, or included in the status endpoint.

## Schedule (timezone-aware)

- Daily at **02:00 `Asia/Kolkata`** (default), regardless of host timezone.
- On a UTC host that is exactly **20:30 UTC of the previous day**.
- Verified by `ScheduleTests` and by:

```bash
python manage.py run_backup_scheduler --dry-run
# Next backup run: 2026-10-17T02:00:00+05:30 (2026-10-16T20:30:00+00:00 UTC), ...
```

### Running the scheduler

The scheduler is a long-running process that computes the next run in the
backup timezone and sleeps until it fires both backups:

```bash
# Foreground / container entrypoint
python manage.py run_backup_scheduler

# One-off right now (exit code 1 if a backup fails)
python manage.py run_backup_scheduler --once
```

**systemd** (recommended; note the explicit `TZ` is irrelevant - the
scheduler uses zoneinfo internally):

```ini
# /etc/systemd/system/codeaxis-backups.service
[Unit]
Description=CodeAxis backup scheduler
After=network.target postgresql.service

[Service]
WorkingDirectory=/srv/certify
EnvironmentFile=/srv/certify/.env
ExecStart=/srv/certify/myenv/bin/python manage.py run_backup_scheduler
Restart=on-failure
User=codeaxis

# /etc/systemd/system/codeaxis-backups.timer
[Timer]
OnCalendar=*-*-* 00:00:00 UTC   # wakes the loop; real firing time is computed in-process
Persistent=true

[Install]
WantedBy=timers.target
```

**Alternative (host cron, fixed UTC):** because 02:00 IST == 20:30 UTC,
a plain cron entry is equivalent and does not depend on the host clock:

```cron
30 20 * * * cd /srv/certify && ./myenv/bin/python manage.py run_backup_scheduler --once >> /var/log/codeaxis-backups.log 2>&1
```

Verify after any change with `--dry-run` (prints local + UTC) or by
checking `python manage.py backup_status`.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `BACKUP_ENABLED` | `true` | Scheduler loop enabled (`--once` still works when false) |
| `BACKUP_STAGING_DIR` | `./var/backups` | Local staging/artifact directory |
| `BACKUP_UPLOAD_URL` | *(empty)* | Remote upload target (HTTP `PUT`); empty = local-only |
| `BACKUP_UPLOAD_TOKEN` | *(empty)* | `Authorization: Bearer` token for the upload |
| `BACKUP_ALLOW_INSECURE_UPLOAD` | `false` | Allow non-HTTPS upload URLs (trusted networks only) |
| `BACKUP_DELETE_AFTER_UPLOAD` | `true` | Remove the staged file **only after** a successful upload |
| `BACKUP_DB_RETENTION_DAYS` | `14` | Keep database artifacts this many days |
| `BACKUP_MEDIA_RETENTION_DAYS` | `30` | Keep media artifacts this many days |
| `BACKUP_TIMEOUT_SECONDS` | `3600` | `pg_dump` / upload timeout |
| `BACKUP_SCHEDULE_TIME` | `02:00` | Daily fire time (`HH:MM`) |
| `BACKUP_TIMEZONE` | `Asia/Kolkata` | IANA zone the schedule is computed in |

Storage destination, credentials, retention and upload settings come only
from these variables. Never commit real values; production validation
(`config/env_validation.py`) rejects non-HTTPS upload URLs unless
`BACKUP_ALLOW_INSECURE_UPLOAD=true`.

## Manual backup creation

```bash
python manage.py backup_database   # pg_dump -> gzip, records the result
python manage.py backup_media      # tar.gz of MEDIA_ROOT, records the result
```

Both exit non-zero on failure (scripting-friendly) and write a
`BackupRecord` either way.

## Health / status (no secrets)

```bash
python manage.py backup_status           # human-readable
python manage.py backup_status --json    # machine-readable
```

Protected endpoint for dashboards/monitoring (super administrator only):

```
GET /system/backups/status/
```

Reports, per kind: last successful backup and last failed backup with
filename, timestamp (rendered in `BACKUP_TIMEZONE`) and size, plus the
scrubbed error of the last failure. No hosts, tokens or credentials.

## Integrity verification

```bash
# Against the stored metadata (existence + size + SHA-256 + gzip/tar readability)
python manage.py verify_backup --record 12

# Any artifact on disk (archive integrity only; prints the SHA-256)
python manage.py verify_backup --file var/backups/codeaxis-database-...sql.gz --kind database
```

`verify_backup` exits non-zero with the specific problems when a file is
missing, truncated, corrupted, or its hash/size differs from the record.

## Restore procedures

### PostgreSQL

```bash
# 1. Create the target database (empty - the dump contains CREATE TABLEs)
createdb certify_restore

# 2. Pipe the decompressed dump in (this exact pipeline is restore-tested)
gunzip -c var/backups/codeaxis-database-YYYYmmdd-HHMMSS-ffffff.sql.gz \
  | psql -d certify_restore -v ON_ERROR_STOP=1

# 3. Sanity-check row counts against the live database
psql -tA -c "SELECT (SELECT count(*) FROM accounts_user), (SELECT count(*) FROM certificates_certificate);" -d certify_restore
psql -tA -c "SELECT (SELECT count(*) FROM accounts_user), (SELECT count(*) FROM certificates_certificate);" -d codeaxis
```

> Do **not** pipe a `GzipFile` object directly from Python into `psql`
> (subprocess inherits the raw file descriptor). Use `gunzip -c` or
> decompress to a file and run `psql -f`.

**In-place disaster recovery** (last resort, stops the app first):
restore into the production database name only after taking a snapshot of
the current state, then `python manage.py migrate` in case the dump is
older than the code.

### Media files

```bash
# Extract into a scratch directory first, then move into place
mkdir -p /tmp/media-restore
tar -xzf var/backups/codeaxis-media-YYYYmmdd-HHMMSS-ffffff.tar.gz -C /tmp/media-restore
# Inspect, then sync into the live media root (rsync keeps deletions consistent)
rsync -a /tmp/media-restore/media/ /srv/certify/media/
rm -rf /tmp/media-restore
```

### Restore test (performed and repeatable)

The documented procedures were executed against real artifacts
(2026-10-16):

1. `createdb certify_restore_check`
2. `gunzip -c <db-backup> | psql -d certify_restore_check -v ON_ERROR_STOP=1` -> exit 0
3. Row-count comparison across `accounts_user`, `core_contactmessage`,
   `campaigns_internshipcampaign`, `reports_exporthistory` ->
   `SOURCE_COUNTS == RESTORED_COUNTS`
4. `tar -xzf <media-backup>` into a temp dir -> SHA-256 set of extracted
   files identical to the live `MEDIA_ROOT`
5. `dropdb certify_restore_check` + temp dir removal

Re-run this drill after every backup change and at least once per release.

## Retention

- Applies to **files** referenced by `BackupRecord`s older than the
  configured days (records themselves are kept as metadata history).
- Database artifacts: `BACKUP_DB_RETENTION_DAYS` (default 14).
- Media artifacts: `BACKUP_MEDIA_RETENTION_DAYS` (default 30).
- Applied automatically at the end of every successful run; rows outside
  the window are also pruned opportunistically.
- Remote retention (after upload) is the receiving system's responsibility
  when `BACKUP_DELETE_AFTER_UPLOAD=true`; keep `false` if you need a local
  history window as well.

## Failure recovery

| Symptom | Behaviour | Recovery |
|---|---|---|
| `pg_dump` fails (auth, connectivity) | FAILED record, non-zero exit, scrubbed error | Fix DB credentials/connectivity, re-run `backup_database` |
| Upload fails (network, 5xx) | FAILED record, **staged file preserved**, non-zero exit | Re-run the backup (new artifact) or re-upload the preserved file manually, then delete it once confirmed |
| Staged file left behind | Status shows `staged file preserved at '…'` | Inspect, retry, remove only after the copy exists at the destination |
| Corrupted artifact | `verify_backup` reports size/hash/integrity problems | Use another record's artifact (`backup_status` history) |
| Missed schedule | Scheduler computes the next occurrence; cron variant is `Persistent`/idempotent | Run `run_backup_scheduler --once` manually |

Always confirm with `backup_status` after a recovery: last success must
postdate the incident.

## Security notes

- Put `BACKUP_STAGING_DIR` on a restricted path (mode `0700`, dedicated
  user); artifacts contain the entire database and private student files.
- Keep `/media/` unexposed at the web server - private files are served
  only through authenticated Django endpoints (payment proofs,
  submissions, documents). Media backups are therefore equally private.
- `BACKUP_UPLOAD_TOKEN`, `POSTGRES_PASSWORD` and Django secrets live only
  in the environment; error text is scrubbed before it reaches records,
  logs or command output.
- Production validation refuses non-HTTPS `BACKUP_UPLOAD_URL` unless
  explicitly overridden.
- The status endpoint requires `SUPER_ADMINISTRATOR` and returns
  filenames/timestamps/sizes only.
