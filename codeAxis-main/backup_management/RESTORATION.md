# Disaster Recovery & Restoration

> **AUTOMATIC RESTORATION IS STRICTLY PROHIBITED.** Nothing in the
> scheduler, agent, health check or retention path ever starts a
> restore. Only the Super Administrator, through the Recovery Center
> with password re-authentication and typed confirmation, can restore.

---

## 1. Recovery Center workflow

**Backup & Recovery → Recovery Center**

1. **Eligibility** (read-only pre-flight, per backup):
   - generation completed
   - file present in storage
   - SHA-256 + structure verified
   - encryption key available (when the backup is encrypted)
   - PostgreSQL client tools reachable
   - external copies (informational - does not block)
2. **Request restore** - choose target:
   - `RECOVERY_DB` (recommended): separate database
     `codeaxis_recovery_<timestamp>` - production untouched until you
     decide what to do with it.
   - `PRODUCTION`: replaces the live database; requires typed
     confirmation equal to the production database name.
3. **Confirmation** - step 2 page demands:
   - your **login password** (re-authentication),
   - the **backup ID typed exactly**,
   - acknowledgement that a **pre-restoration backup** will be created
     and verified first,
   - for production: the exact production DB name.
4. **Execution** (server-side, one job at a time via job lock):
   1. fresh verification of the source backup (checksum + structure)
   2. decrypt to a private temp dir (when encrypted)
   3. `pg_restore --list` dry-run validation
   4. **pre-restoration backup** of the *current* database, verified
   5. `pg_restore` into the target
   6. audit `RESTORE_COMPLETED` / `RESTORE_FAILED` + alert
5. **Cancel** is possible until execution starts.

Any failure marks the job `FAILED` with a scrubbed reason, raises a
CRITICAL alert and writes an audit row - failures are never silent.

---

## 2. Database restoration (copy-paste)

### 2a. Recommended: into a recovery database

```bash
# via UI: Recovery Center → select backup → RECOVERY_DB → confirm

# or inspect a backup manually first:
python manage.py verify_backups --backup-id BKP-20261122-0001
```

The engine runs the equivalent of:

```bash
createdb codeaxis_recovery_20261122_040000
pg_restore --no-owner --no-privileges \
  --dbname codeaxis_recovery_20261122_040000 \
  /srv/codeaxis/var/backup_management/codeaxis-database-....dump
```

Point a read-only psql at it to validate:

```bash
psql -d codeaxis_recovery_20261122_040000 -c '\dt' 
psql -d codeaxis_recovery_20261122_040000 \
  -c 'select count(*) from accounts_user;'
```

### 2b. Production replacement (extra safeguards)

Only from the Recovery Center with `PRODUCTION` mode:

- typed confirmation must equal `settings.DATABASES["default"]["NAME"]`
- engine adds `--clean --if-exists` for controlled replacement
- a verified pre-restoration backup is taken first - if anything goes
  wrong, restore *that* snapshot into production the same way.

**Never** run `pg_restore --clean` against production from a shell
without the pre-backup and a maintenance window.

### 2c. Manual restore (break-glass)

If the web UI is unavailable:

```bash
# 1. ALWAYS snapshot the current database first
pg_dump --format=custom -f /root/pre_restore_$(date +%F_%H%M).dump "$DB"

# 2. verify the backup you intend to restore
python manage.py verify_backups --backup-id BKP-...

# 3. restore into a scratch database, validate, then decide
createdb codeaxis_scratch
pg_restore --no-owner --no-privileges --dbname codeaxis_scratch \
  /srv/codeaxis/var/backup_management/<file>.dump
```

Encrypted files (`CAXBG1` header) must be decrypted first - use
`services/backup_encryption.decrypt_file` from `manage.py shell` with
`CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE` set; never commit decrypted
copies anywhere but the private temp dir.

---

## 3. Media restoration

Media backups are `tar.gz` archives. The engine intentionally does
**not** overwrite live media automatically; restore manually after a
verified pre-backup of the current media tree:

```bash
# 1. snapshot current media
tar czf /root/media_pre_restore_$(date +%F).tar.gz -C "$MEDIA_ROOT" .

# 2. inspect the backup archive
tar tzf /srv/codeaxis/var/backup_management/media-....tar.gz | head

# 3. extract to a staging dir and diff before promoting
mkdir -p /tmp/media_stage
tar xzf /srv/codeaxis/var/backup_management/media-....tar.gz \
  -C /tmp/media_stage
diff -rq "$MEDIA_ROOT" /tmp/media_stage | head -50

# 4. promote file-by-file (never delete first)
rsync -a /tmp/media_stage/ "$MEDIA_ROOT"/
```

Private student/project files must keep their existing delivery
restrictions after restore (private media delivery is enforced by the
application, not by file mode alone).

---

## 4. Pre-restoration backups

Created automatically by the confirmation flow
(`create_pre_restore_backup`):

- queued as `MANUAL`/`DATABASE` with metadata
  `{"pre_restore": true, "restore_job": <uuid>}`
- executed and **verified** before any restore step runs
- visible in history with purpose text for auditors

If the pre-backup fails verification, the restore aborts.

---

## 5. Recovery-key preservation (encrypted backups)

Encrypted backups are unusable without the key file:

1. Store the key at `CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE`
   (mode `0600`, see `DEPLOYMENT.md` §5).
2. Keep an **offline copy** (password manager / sealed envelope).
   Losing the key = losing those backups; the system will say so
   loudly (`KEY_UNAVAILABLE` alert, retention blocked, eligibility
   check fails).
3. On key rotation: keep the **old key file** until every backup that
   used it is expired *and* its retention deletion passed the safety
   gate. Record `encryption_key_id` (default `primary`) per backup.
4. Never store the key in the database, git, media, or agent config.

---

## 6. Quarterly restore test (recommended)

A backup you have never restored is a hope, not a plan:

```bash
# 1. pick the oldest monthly backup still inside retention
python manage.py verify_backups --only-failed

# 2. restore into a scratch database (UI RECOVERY_DB or manual §2a)
# 3. run application smoke checks against the scratch DB
# 4. document date, backup_id, duration and result
# 5. drop the scratch database
dropdb codeaxis_recovery_test
```

Record the test in your operations log; the audit trail already
captures `RESTORE_INITIATED`/`RESTORE_COMPLETED` when done through the
UI.

---

## 7. Troubleshooting

| Failure | Action |
| --- | --- |
| "Pre-restore verification failed" | `verify_backups --backup-id ...`; storage/encryption issue |
| "pg_restore validation" error | Archive corrupted - try another recovery point; check `sha256` |
| "Decryption key unavailable" | Restore key file (mode 600); see §5 |
| "Production confirmation does not match" | Type the exact DB name from the Recovery Center page |
| "Restore job is not executable" | Job already ran/cancelled; initiate a new one |
| Lock unavailable | Another restore/backup holds the job lock; wait or check `BackupJobLock` |
| Pre-backup failed | Fix disk space / `pg_dump` availability, retry; live DB was **not** touched |

---

## 8. What this system will never do

- restore automatically on a schedule or agent heartbeat
- restore without a fresh checksum verification
- restore without a verified pre-restoration backup (UI path)
- silently swallow restore errors
- log or return credentials, keys or tokens in failure messages
  (`core.backups.scrub_error` is applied to all engine errors)
