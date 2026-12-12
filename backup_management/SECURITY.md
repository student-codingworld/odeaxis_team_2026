# Security Model - Backup & Recovery Management

Threat model, controls and operational rules. Nothing in this file
contains real secrets.

---

## 1. Trust boundaries

| Zone | Trusted for | Never trusted with |
| --- | --- | --- |
| Web app (Django) | backups, keys, metadata, restore engine | - |
| Super Administrator session | all backup operations | - |
| Device bearer token | one destination's agent API only | file deletes, restores, other destinations |
| Device host | holding pulled backup copies | SECRET_KEY, DB password, encryption key, sessions |
| Restricted SFTP account | serving backup files read-only | shell, app config, production credentials |

The server never pushes to the device; the device authenticates to the
server. Compromising a device yields only the backup copies it already
pulled - never control of CodeAxis.

---

## 2. Authorization

- Every dashboard URL/view is decorated with
  `super_administrator_required` (server-side; hidden navigation is
  never the control).
- Other roles receive **403**, anonymous users **302 to login** -
  enforced in `tests/test_permissions.py` for the full URL matrix,
  including POST operations.
- Object ownership: restore confirmation is limited to the
  administrator who initiated the job (`PermissionDenied` otherwise).
- Agent endpoints require `Authorization: Bearer <device token>` on
  **every** call; session cookies are ignored (a logged-in Super
  Admin without a token still gets 401 - tested).
- Legacy Phase-14 endpoints keep their own existing controls; this
  feature adds no separate backup authority.

---

## 3. Device credentials

- Token: `secrets.token_urlsafe(32)`, returned **once** at
  registration/rotation.
- Storage: Django password hash (`make_password`/`check_password`) -
  never plaintext, never returned by any API or template after issue.
- Lookup: `find_credential_by_token` iterates active credentials with
  timing-safe `check_password`.
- Revocation: `is_active=False` + `revoked_at` → immediate 401 for the
  agent; existing files are untouched.
- Rotation: new hash replaces old; old token dies instantly.
- The credential row is excluded from Django admin; the admin list
  never renders token material.
- Prefix (`token_prefix`, 8 chars) exists only to help operators
  identify which token is installed where.

---

## 4. Encryption & key management

- Algorithm: **AES-256-GCM** (per-file random 12-byte nonce),
  framed with `CAXBG1` magic + chunked streaming
  (`services/backup_encryption.py`).
- Key source: file at `CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE`,
  **mode 0600 enforced** (any group/other permission bit → hard fail).
- Formats: 64-char hex / URL-safe base64 / raw 32 bytes.
- No plaintext fallback when encryption is enabled: missing key =
  loud failure (fail-closed), never an unencrypted write.
- Key reference (`encryption_key_id`) is recorded per backup for
  rotation bookkeeping; the key material itself is never stored in the
  database, git, media, templates, alerts or logs.
- Key derivation for the SFTP HMAC secret: Fernet key derived from
  `SECRET_KEY` via SHA-256 - encrypted at rest, never returned.
- Recovery-key preservation: see `RESTORATION.md` §5 and
  `DEPLOYMENT.md` §5 (offline copy, rotation overlap).

---

## 5. What is never exposed

Verified by `tests/test_security.py` (response scanning) and service
tests:

- passwords, password hashes, session/CSRF tokens of other users
- device bearer tokens or `token_hash` values
- encryption keys, HMAC secrets, SSH private keys
- payment/student secrets (untouched by this feature)
- internal storage absolute paths beyond chroot-relative paths
  returned to the owning device
- restore re-authentication passwords (checked in-memory only)

Failure messages pass through `core.backups.scrub_error` before
storage or display (engine + restore paths).

---

## 6. Transport & endpoints

- Agent API: HTTPS in production; CSRF-exempt **by design** (bearer
  header cannot be sent cross-site by a browser) - session auth does
  not apply.
- Strict JSON body validation (malformed body → 400, not silent `{}`).
- Receipts: checksum + size + single-use nonce (DB-unique) + freshness
  window - replay and stale-timestamp attempts are rejected (tested).
- Destination identity always comes from the credential, never from
  client-supplied fields (`get_object_or_404(..., destination=credential.destination)`).
- Admin POSTs remain CSRF-protected (strict-client test asserts 403
  without token).

---

## 7. Filesystem & process safety

- Storage root: dedicated directory (recommend `0700`), path traversal
  rejected by `record_path` (`..`/absolute escapes raise).
- Temp files: private temp dir; decrypted copies exist only during the
  operation and are removed in `finally`.
- Detached backup jobs: spawned via `sys.executable manage.py`, never
  as shell strings; large operations never run inside HTTP requests.
- Job locks: `BackupJobLock` prevents concurrent execution of the same
  backup/restore across processes.
- Upload/restore validation: archives are checksum-verified and
  structure-checked (`pg_restore --list`, tar listing) before any
  restore step.

---

## 8. Retention & restoration safeguards

- Deletion requires the full 10-check gate (`RETENTION_POLICY.md`) -
  the only-usable-copy rule is absolute.
- Restoration: manual-only, Super Admin, password re-auth, typed
  confirmation, fresh verification, verified pre-restoration backup,
  production DB name confirmation, full audit. No code path restores
  automatically (static review + tests).

---

## 9. Audit integration

Every sensitive action writes an `AuditLog` row (via
`audit.services.log_audit`):

| Action | Trigger |
| --- | --- |
| `BACKUP_CREATED` / `BACKUP_COMPLETED` / `BACKUP_FAILED` | engine lifecycle |
| `BACKUP_PROTECTED` / `BACKUP_UNPROTECTED` | protection changes |
| `BACKUP_DESTINATION_REGISTERED` / `_MODIFIED` / `_ENABLED` / `_DISABLED` | destination changes |
| `BACKUP_DEVICE_ENROLLED` / `BACKUP_DEVICE_TOKEN_ROTATED` / `..._REVOKED` | credential lifecycle |
| `RETENTION_EVALUATED` / `RETENTION_DELETED` / `RETENTION_DELETION_SKIPPED` / `..._FAILED` | retention runs |
| `RESTORE_INITIATED` / `RESTORE_COMPLETED` / `RESTORE_FAILED` / `RESTORE_CANCELLED` / `RESTORE_REAUTH_FAILED` | recovery |

Audit rows never contain secrets (values are scrubbed/summary only).

---

## 10. Operational security checklist

- [ ] `.env` not committed; `CODEAXIS_BACKUP_*` placeholders only in
      `.env.example`
- [ ] Encryption enabled in production with offline key backup
- [ ] Key file `0600` root-owned; agent config `0600`
- [ ] Device tokens rotated on staff change; revoked on decommission
- [ ] Restricted SFTP account: `nologin`, chroot, pubkey-only
- [ ] HTTPS valid on the public URL used by agents
- [ ] `check_backup_health` in monitoring; alerts reviewed weekly
- [ ] Logs grepped for `Bearer `, `token_hash`, `BEGIN .*PRIVATE KEY`
      (must be empty)
- [ ] Quarterly restore test executed and documented
      (`RESTORATION.md` §6)

---

## 11. Reporting a problem

Do not paste tokens, keys or `.env` contents into issues or chats.
Include: backup_id, timestamp, scrubbed error text, health-check
output.
