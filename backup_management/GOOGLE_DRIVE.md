# Google Drive Backup Destination (Optional)

CodeAxis can upload a **second, independent copy** of every completed
backup to your own Google Drive account. The primary Ubuntu/SFTP pull
destination keeps working exactly as before - Google Drive is strictly
additive, can be enabled or disabled at any time, and a Google failure
never affects existing backups.

> Implemented in code; **requires manual Google Cloud configuration**
> (one-time, described below) before it can be connected.

---

## 1. What is implemented vs. what you must configure

| | |
| --- | --- |
| **Implemented (code)** | OAuth connection workflow, encrypted token storage, background resumable uploads, verification (size + MD5, optional deep SHA-256), duplicate prevention, retry/backoff, quota & authorization alerts, enable/disable/disconnect safeguards, Super Administrator-only UI, audit logging, management commands, tests. |
| **You must configure (manual)** | A Google Cloud project with the Drive API enabled, an OAuth 2.0 client (Desktop/Web), the three `GOOGLE_DRIVE_*` environment variables, and - on first use - clicking **Connect Google Drive** in the dashboard to authorize your Google account. |

No Google credentials ship with the repository and none are required for
the rest of the platform: everything except the connection/upload worker
runs without them.

---

## 2. Google Cloud project configuration (one-time)

Beginner-friendly, step by step (any modern browser; no coding needed):

1. Go to <https://console.cloud.google.com/> and sign in with the Google
   account that should receive the backup copies (or any account - you
   will pick the destination account during connection).
2. At the top, click **Select a project → New Project**. Name it
   `CodeAxis Backups` and press **Create**.
3. In the search bar of the console, search for **"Google Drive API"**
   and open it. Press **Enable**. (This only enables the API - it does
   not give anyone access to your files.)
4. Search for **"OAuth consent screen"** and open it:
   - User type: **External** (unless you have Google Workspace and know
     you need Internal).
   - App name: `CodeAxis`, your support email, save and continue.
   - Scopes: skip (the app requests `drive.file` at runtime).
   - Test users: **add the Google account(s)** that will connect the
     backups while the app is in *Testing* status. While the app is in
     Testing mode only added users can connect - this is expected.
5. Search for **"Credentials"** and open it:
   - **Create credentials → OAuth client ID**.
   - Application type: **Web application**.
   - Name: `CodeAxis Backup Connector`.
   - **Authorized redirect URIs → Add URI**, exactly:
     `https://YOUR-DOMAIN/system/backups/gdrive/callback/`
     (for a local/dev server: `http://localhost:8000/system/backups/gdrive/callback/`).
   - Press **Create** and copy the **Client ID** and **Client secret**.

Notes:

- The redirect URI must match character-for-character what you later put
  in `GOOGLE_DRIVE_REDIRECT_URI`, including `https://` and the trailing
  path.
- The connection uses the least-privilege **`drive.file`** scope: Google
  only lets CodeAxis see/manage the files and folders the app itself
  creates. It can never browse the rest of your Drive.

---

## 3. Environment variables

Add to `.env` (see `.env.example` for the template):

```bash
# Required - from Google Cloud → Credentials (never commit these)
GOOGLE_DRIVE_CLIENT_ID=000000000000-xxxxxxxx.apps.googleusercontent.com
GOOGLE_DRIVE_CLIENT_SECRET=GOCSPX-xxxxxxxxxxxxxxxx
GOOGLE_DRIVE_REDIRECT_URI=https://YOUR-DOMAIN/system/backups/gdrive/callback/

# Optional - upload chunk size in bytes (default 8 MiB)
GOOGLE_DRIVE_UPLOAD_CHUNK_BYTES=8388608
```

Restart the web server after changing `.env`. Without these variables
the feature is simply inactive: the dashboard shows a configuration
hint and backups continue normally.

---

## 4. Connecting (Super Administrator only)

1. Sign in as **Super Administrator** and open
   **Dashboard → Backup & Recovery → Destinations**
   (`/system/backups/destinations/`).
2. In the **Google Drive Backup** panel, press **Connect Google Drive**.
3. You are redirected to Google's official consent page. Review the
   requested access (`openid`, `email`, `drive.file`) and allow it.
4. Google redirects back to the callback URL; the panel now shows
   **Connected**, your account email and the destination folder
   (`CodeAxis_Backups`, created automatically).

Security details of this flow:

- OAuth **state** + **PKCE** (S256) prevent CSRF/code-injection; the
  state lives only in your session and is single-use.
- Access and refresh tokens are encrypted at rest (Fernet, key derived
  from Django `SECRET_KEY`) and are never shown in the UI, admin, API
  or logs.
- Only Super Administrators may open any `gdrive/*` endpoint; every
  other role gets HTTP 403 and anonymous users are redirected to login.

---

## 5. Enabling and disabling

- **Enable** (checkbox in the panel): requires configured credentials
  *and* a successful connection. If either is missing you get a clear
  prompt ("Google Drive is not configured. Please connect your Google
  account to enable cloud backups.") and the destination stays
  **disabled** - nothing silently activates.
- When enabled, an `upload_after` timestamp is recorded: **only backups
  completed from that moment on** are uploaded. Historical backups are
  never back-filled (no surprise storage usage).
- **Disable** (checkbox off): stops scheduling new uploads. Files
  already in Google Drive are **not deleted**, saved credentials are
  kept (re-enable is one click), and SFTP copies are untouched. If
  uploads are still pending you get an explicit confirmation step.

---

## 6. Automatic upload lifecycle

Uploads never run inside a web request. A background command performs
them, typically scheduled every 15 minutes (see DEPLOYMENT.md § 6):

```bash
python manage.py process_google_drive_uploads
```

Per backup the worker:

1. Claims the `BackupTransfer` row (same lifecycle as SFTP).
2. Looks up an existing complete copy in Drive (idempotency) - a retry
   can never create a duplicate file.
3. Uploads through a **resumable session** in bounded chunks; the
   session offset is persisted, so an interrupted upload **resumes**
   instead of restarting from zero.
4. Verifies the copy: local file size + MD5 vs Google's `md5Checksum`.
   The recorded local **SHA-256 remains the primary integrity
   reference**; full remote SHA-256 comparison is available with
   `--deep-verify`.
5. Marks the transfer `VERIFIED` (or `FAILED` with backoff and an
   alert).

Only one worker run holds a job lock at a time; crashed mid-upload rows
are reclaimed automatically and resumed from the stored session.

### Transfer statuses

| Status | Meaning |
| --- | --- |
| `PENDING` | Scheduled for upload (waiting for the worker / backoff). |
| `TRANSFERRING` | Claimed by a running worker. |
| `TRANSFERRED` | Bytes are in Drive; verification pending. |
| `VERIFIED` | Size + MD5 confirmed against the local file. |
| `FAILED` | Attempt failed; retried with exponential backoff up to `CODEAXIS_BACKUP_MAX_RETRIES`, then a critical alert. |

### Retry workflow

- Automatic: `FAILED` rows become due again after an exponential
  backoff (handled by `transfer_service`), retried up to
  `CODEAXIS_BACKUP_MAX_RETRIES` (default 5); after that a
  `TRANSFER_FAILED` alert is raised and manual **Retry** buttons in the
  panel remain available.
- Manual: **Retry** next to a failed/pending row in the Google Drive
  panel (or `retry_transfer` in the transfer details page).
- **Test Connection** re-validates the stored tokens on demand; the
  dashboard itself never calls Google.

---

## 7. Folder configuration

Backups go to a dedicated `CodeAxis_Backups` folder (created
automatically). **Change folder** opens a picker listing folders created
by this app (the `drive.file` scope intentionally hides everything
else). Changing the folder never moves, copies or deletes existing
uploads; older copies remain where they are.

---

## 8. Disconnection and reconnection

**Disconnect** revokes the Google grant (tokens are invalidated with
Google when possible), clears the stored tokens and disables cloud
uploads. It **never deletes files in Google Drive** and never touches
the SFTP destination. Reconnecting is the same one-click OAuth flow.

---

## 9. Troubleshooting

| Symptom | What to check |
| --- | --- |
| "Google Drive is not configured..." when enabling | `GOOGLE_DRIVE_CLIENT_ID/SECRET/REDIRECT_URI` set and the web server restarted; connection completed. |
| "invalid or expired OAuth state" | You took too long on the Google page or opened the callback twice - just start Connect again. |
| Redirect URI mismatch error (from Google) | The URI in Google Cloud Credentials must equal `GOOGLE_DRIVE_REDIRECT_URI` exactly. |
| "authorization failed or expired" alert | Access was revoked in your Google account (myaccount.google.com → Security → third-party access). Reconnect from the panel; pending uploads resume automatically. |
| "quota" alert | Google storage/rate limit hit - free some Drive space or wait; retries continue, no files were deleted. |
| Uploads stay pending | Destination enabled? Connected? Worker cron installed (`process_google_drive_uploads`)? Run it manually once and read the output. |
| Deep verification needed | `python manage.py process_google_drive_uploads --deep-verify` (downloads each file to compare SHA-256 - slower, bandwidth-heavy). |
| Health overview | `python manage.py check_backup_health` reports Drive enabled/connected/pending/failed/verified counts without contacting Google. |

---

## 10. Security precautions

- Least-privilege OAuth scope `drive.file` + PKCE + single-use state.
- Tokens encrypted at rest; never exposed to templates, APIs, admin or
  logs; secrets scrubbed from audit entries.
- Server-side authorization on every endpoint (Super Administrator
  only) - hidden navigation is never relied upon.
- All state changes (enable, disable, connect, disconnect, folder
  change, test) are audit-logged (`GDRIVE_*` actions).
- Authorization/quota failures raise deduplicated critical alerts with
  a 1-hour notification cooldown.
- The background worker is the only component that talks to Google;
  page loads perform zero Google API calls.

---

## 11. Storage limitations

- Files are stored in the connected account's Drive quota (Google's
  limits apply; CodeAxis does not manage Google-side retention).
- Google Drive is **not** a versioned backup target: deleting a file in
  Drive (manually or by Google policy) removes that copy. The local
  server copy remains governed by the retention safety gate (which only
  deletes a server file when a **verified external copy** exists).
- Drive-side duplicate app copies are prevented via the backup-ID
  property + filename lookup; a stale partial copy is replaced, never
  duplicated.

---

## 12. Backup restoration prerequisites

To restore from a Google Drive copy you need:

1. The backup record visible in **Backup history** (metadata and
   SHA-256 stay local even if the file is fetched from Drive).
2. A working Google connection (or manual download from Drive by an
   administrator).
3. The platform decryption key (`CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE`)
   if the backup is encrypted - unchanged by this feature.

Download the file from the `CodeAxis_Backups` folder, verify its
SHA-256 against the record, then follow `RESTORATION.md` as usual.

---

## 13. Commands reference

```bash
# background worker (schedule via cron/systemd - see DEPLOYMENT.md)
python manage.py process_google_drive_uploads            # normal run
python manage.py process_google_drive_uploads --limit 5  # bound work
python manage.py process_google_drive_uploads --deep-verify  # remote SHA-256

# health / sync (Google Drive-aware, no Google API calls)
python manage.py check_backup_health
python manage.py synchronize_destinations   # never back-fills Drive history
```
