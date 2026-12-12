# Retention Policy & Deletion Safety

> **NEVER DELETE THE SERVER'S ONLY USABLE RECOVERY COPY.**
> Every server-side file deletion must pass the complete safety gate
> below. Metadata/history is always preserved; only the artifact file
> is removed, and only after the database records the decision.

---

## 1. Configuring the policy

**Backup & Recovery → Retention** (Super Administrator only), or via
the `BackupRetentionPolicy` singleton:

| Field | Meaning | Default |
| --- | --- | --- |
| `daily_retention_days` | Keep daily backups N days | 7 |
| `weekly_retention_weeks` | Keep weekly backups N weeks | 4 |
| `monthly_retention_months` | Keep monthly backups N months | 3 |
| `execution_schedule_time` | Suggested run time (HH:MM) | 03:00 |
| `is_enabled` | Master switch for automatic runs | on |

- **Manual backups never auto-expire** (no retention window applies);
  they leave the gate only via explicit evaluation with an external
  copy, or by staying forever (safe default).
- Saving the policy requires ticking the confirmation checkbox
  ("shorter retention can affect future deletion eligibility").
- Changing the policy **never deletes anything by itself**.

```bash
# preview
python manage.py apply_retention --dry-run

# execute (gate applies to each candidate independently)
python manage.py apply_retention
```

---

## 2. The 10-check safety gate (`retention_service.can_delete`)

A backup file may be deleted only when **ALL** of the following hold:

| # | Check | Blocks when |
| --- | --- | --- |
| 1 | Retention expired | inside the policy window (or manual) |
| 2 | Not protected | `is_protected=True` (protection never expires) |
| 3 | Not transferring | a transfer is `TRANSFERRING` right now |
| 4 | No active restore job | job in `INITIATED`/`PRE_BACKUP`/`RESTORING` |
| 5 | Verified external copy exists | no `VERIFIED` transfer |
| 6 | Copy completed | transfer not actually finished |
| 7 | Copy checksum-verified | `checksum_match` not true |
| 8 | Destination still enabled | recovery destination disabled/revoked |
| 9 | Decryption key available | encrypted backup, key file missing |
| 10 | Not required elsewhere | any other recovery dependency |

If **any** check fails the file is retained, the reason is recorded
(`RETENTION_DELETION_SKIPPED` audit), and when relevant an alert is
raised:

- `RETENTION_BLOCKED` (WARNING) - expired but no verified external copy
- `KEY_UNAVAILABLE` (CRITICAL, notified) - cannot even evaluate

### Why checks 5-8 matter

The server copy is deleted only when an **independent copy demonstrably
exists on an enabled destination**. Until an Ubuntu device has pulled
and checksum-verified a backup, the server keeps it - even if the
retention window has passed. This is intentional: convenience never
outranks recoverability.

---

## 3. Protected backups

- Protect from the backup detail page (reason required) or
  `protect_backup` service.
- Protected backups appear under **Protected** and are excluded from
  every automatic evaluation.
- Protection is for legal holds, investigations, audit samples -
  it does **not** expire; unprotect manually to re-enable evaluation.
- Unprotecting never deletes; it only makes the backup eligible for
  *future* gate evaluations.

---

## 4. What deletion actually does

`delete_backup_file(record)`:

1. Runs the full gate (§2).
2. Resolves the storage path with traversal protection
   (`backup_verification.record_path`).
3. Deletes **only the file**; confirms it is gone before claiming
   success (never reports a delete that did not happen).
4. Records `file_deleted_at` / `deletion_reason` in
   `record.metadata`.
5. Writes audit `RETENTION_DELETED` (or `RETENTION_DELETION_FAILED`).

The `BackupRecord` row, checksums, transfer history, alerts and audit
rows all remain - history is never destroyed.

Already-missing files are recorded truthfully as "file was already
absent" instead of pretending a delete occurred.

---

## 5. Scheduling

```cron
# Sunday 04:30 Asia/Kolkata - gate applies automatically
CRON_TZ=Asia/Kolkata
30 4 * * 0 cd /srv/codeaxis && ./myenv/bin/python manage.py apply_retention >> var/log/backup_retention.log 2>&1
```

`run_retention()`:

- skips entirely when `is_enabled=False` (unless `--dry-run`),
- evaluates candidates oldest-first, never raises for one bad record,
- updates `last_run_at` and writes a `RETENTION_EVALUATED` audit row
  with deleted/retained/failed counts,
- returns a summary suitable for logging/alerting.

---

## 6. Operations runbook

**Weekly**

```bash
python manage.py apply_retention --dry-run   # review 'kept' reasons
python manage.py check_backup_health
```

**If retention keeps everything**: expected until at least one device
has verified copies. Check Destinations → pending/verified counts;
run `synchronize_destinations` if transfer rows are missing.

**If disk fills up**:

1. `apply_retention --dry-run` - see what *would* free space.
2. Verify external copies exist (`verify_backups`).
3. Free space by other means (old logs, temp) rather than weakening
   the gate.
4. Never hand-delete files from storage to "fix" disk pressure - use
   the gate so audit and metadata stay consistent.

**Suspected accidental deletion**: the artifact is gone, but metadata
retains `file_deleted_at` + reason; audit has the actor/time. Restore
from the verified external copy on the device (see `RESTORATION.md`).

---

## 7. Invariants (enforced in code + tests)

- ❌ Never delete without a verified external copy on an enabled
  destination (`test_retention.py::test_no_external_copy_blocks_and_alerts`)
- ❌ Never delete protected backups (any reason, any age)
- ❌ Never delete while a restore job is active
- ❌ Never delete an in-flight transfer's source
- ❌ Never claim deletion when the file is still present
- ✅ Always preserve the database row and audit trail
- ✅ Always surface failures (alerts + non-zero command output)
