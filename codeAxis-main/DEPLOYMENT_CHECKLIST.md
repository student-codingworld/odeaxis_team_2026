# CodeAxis Deployment Checklist

Phase 14 deliverable: the steps to move from a fresh checkout to a running,
hardened production instance. Every item is backed by code in this repo;
run the verification commands before declaring the deployment done.

## 1. Server prerequisites

- [ ] Python 3.14+ and a virtualenv (`python -m venv myenv && pip install -r requirements.txt`)
- [ ] PostgreSQL server + **client tools on `PATH`** (`pg_dump` is required by backups)
- [ ] `tar`, `gunzip`, `gzip` available to the app user
- [ ] Dedicated non-root system user (`codeaxis`) owning the checkout
- [ ] Timezone data installed (zoneinfo/`Asia/Kolkata` must resolve)
- [ ] System clock in sync (NTP) - schedule math depends on it

## 2. Environment configuration

- [ ] Copy `.env.example` -> `.env`, fill real values, `chmod 600 .env`
- [ ] `.env` is **not** committed (`.gitignore` covers it) and never logged
- [ ] `DJANGO_SETTINGS_MODULE=config.settings.production`
- [ ] `DJANGO_SECRET_KEY` is a long random value (>= 50 chars, no default markers)
- [ ] `DJANGO_DEBUG=false`
- [ ] `DJANGO_ALLOWED_HOSTS` = your domains (no `*`)
- [ ] `DJANGO_CSRF_TRUSTED_ORIGINS=https://...` (full origins, https)
- [ ] PostgreSQL vars: `POSTGRES_DB/USER/PASSWORD/HOST/PORT` (never hard-coded)
- [ ] SMTP: `EMAIL_HOST/PORT/EMAIL_HOST_USER/EMAIL_HOST_PASSWORD/EMAIL_USE_TLS`
- [ ] Verify a newly created team account receives its email OTP and cannot
      sign in until it is verified (console backend is not real delivery).
- [ ] `SITE_BASE_URL=https://certify.example.com` (certificate QR links)
- [ ] Login lockout: `LOGIN_MAX_ATTEMPTS=5`, `LOGIN_MAX_IP_ATTEMPTS=20`,
      `LOGIN_LOCKOUT_WINDOW_MINUTES=15` (or tuned values)
- [ ] Backup vars per [BACKUPS.md](BACKUPS.md): `BACKUP_STAGING_DIR`,
      `BACKUP_UPLOAD_URL` (https), `BACKUP_UPLOAD_TOKEN`, retention days,
      `BACKUP_SCHEDULE_TIME=02:00`, `BACKUP_TIMEZONE=Asia/Kolkata`
- [ ] **No secrets anywhere in the repo** (grep for passwords/tokens before shipping)

Production settings validate most of this automatically: if any required
variable is missing or unsafe, `manage.py` commands abort with a message
naming the variable (never the value).

## 3. Django checks (gate - all must pass)

```bash
python manage.py makemigrations --check --dry-run   # no missing migrations
python manage.py migrate                            # apply to a fresh or existing DB
python manage.py check                              # 0 issues
python manage.py check --deploy                     # review every warning; see §8
python manage.py test                               # full suite, 0 failures
```

## 4. First Super Administrator

```bash
python manage.py createsuperuser   # interactive; passwords are hashed, never stored raw
```

For unattended provisioning, set the credentials via environment-driven
management shell (`DJANGO_SUPERUSER_PASSWORD` style flow) and rotate them
immediately after first login. Never commit credentials.

## 5. Static and media

```bash
python manage.py collectstatic --noinput
```

- [ ] WhiteNoise (or equivalent) serves `/static/` with hashed, compressed files
- [ ] **Do not** expose `MEDIA_ROOT` as a public `/media/` location -
      private files (payment proofs, submissions, application documents)
      are only downloadable through authenticated Django endpoints
      (`payments:proof_file`, `projects:submission_file`,
      `projects:supporting_file`, `enrollments:application_document`),
      and public images go through guarded views
      (`core:program_thumbnail`, `campaigns:banner`)
- [ ] `MEDIA_ROOT` is on persistent storage with regular backups
      (see BACKUPS.md) and restrictive filesystem permissions
- [ ] Upload size/type limits enforced at web-server level as a second line

## 6. Backups (must run unattended)

- [ ] `pg_dump` verified on the production host: `pg_dump --version`
- [ ] Scheduler enabled via systemd service or cron (20:30 UTC equivalent;
      both options in BACKUPS.md)
- [ ] Manual smoke: `python manage.py backup_database && python manage.py backup_media`
- [ ] `python manage.py verify_backup --record <id>` -> "Backup OK"
- [ ] `python manage.py run_backup_scheduler --dry-run` shows
      `02:00 Asia/Kolkata (20:30 UTC)` for today/next run
- [ ] Status wired into monitoring:
      `python manage.py backup_status --json` (cron/CI) or the
      `GET /system/backups/status/` endpoint (super administrator)
- [ ] Upload destination configured (HTTPS) with token rotated like a secret;
      failed uploads leave the staged file in place - alert on
      `last failure` in status
- [ ] Retention accepted: DB 14 d / media 30 d (or your values)
- [ ] **Restore drill completed** on staging with a real artifact
      (steps in BACKUPS.md, "Restore test")

## 7. Process management

```bash
# gunicorn behind nginx/caddy; example
gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 3 --timeout 120
```

- [ ] App runs as `codeaxis`, restart on failure (systemd `Restart=on-failure`)
- [ ] Reverse proxy terminates TLS and forwards `X-Forwarded-Proto`
      (`DJANGO_TRUST_X_FORWARDED_PROTO=true` is the default; set `false`
      only when the proxy does NOT set the header)
- [ ] Proxy sets `X-Forwarded-For` from the real client; app reads client IP
      from `REMOTE_ADDR` (set by the proxy) for login lockout
- [ ] Log rotation for app + backup logs; logs contain no secrets
      (Django logging + `core.audit` scrubbing)

## 8. Security review of `check --deploy` warnings

Expected/accepted items and their status in this project:

| Warning | Status |
|---|---|
| `SECURE_HSTS_SECONDS` | Set (default 1 year); `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` opt-in, preload opt-in |
| `SECURE_SSL_REDIRECT` | On in production (reverse proxy must use https origins) |
| `SESSION_COOKIE_SECURE` / `CSRF_COOKIE_SECURE` | True in production |
| `SECURE_CONTENT_TYPE_NOSNIFF` | True (plus `nosniff` on file responses) |
| `SECRET_KEY` | Must come from env - validation rejects weak/default keys |
| `DEBUG` | Must be false - validation rejects `DEBUG=true` |
| `X_FRAME_OPTIONS=DENY` | Set |
| `SECURE_REFERRER_POLICY` | `same-origin` |
| `SESSION_COOKIE_AGE` | 12 h (`DJANGO_SESSION_COOKIE_AGE`) |
| `EMAIL_USE_TLS` w/o `EMAIL_HOST_PASSWORD` | Fill SMTP credentials |

Anything not listed: fix or document the exception here.

## 9. Access control spot-checks (server-side)

- [ ] Every portal URL requires login; role mismatches return **403** (not hidden links)
- [ ] Reviewer powers (`REVIEWER_ROLES` = SUPER_ADMINISTRATOR, ADMINISTRATOR):
      payment verification, project review, exam assignment, certificate
      generation - all 403 for other staff roles
- [ ] Reporting role can only reach `/reports/` (operational portals 403)
- [ ] Student endpoints check ownership (404/403 on foreign IDs)
- [ ] Private file endpoints 403/404 without the right role/ownership;
      correct MCQ answers never appear before grading
- [ ] Audit trail records logins, denials, verification actions
      (`/reports/` audit views, role-scoped)

## 10. Post-deploy verification

- [ ] Register -> admin activation -> enrollment happy path on production
- [ ] One paid flow smoke test (proof upload downloads only via its
      protected endpoint)
- [ ] Certificate generate + QR verification link resolves over https
- [ ] Emails leave the instance (test message to a real mailbox)
- [ ] `backup_status` shows today's success; endpoint returns no secrets
- [ ] `manage.py check` clean with production settings
- [ ] IMPLEMENTATION_STATUS.md and README match the shipped code
