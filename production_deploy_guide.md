# CodeAxis — Production Deployment Guide (DigitalOcean Droplet + Docker + Docker Compose)

> **Zero to production**, step by step, for the existing CodeAxis Django project.
>
> **Development machine:** Ubuntu (this project lives at `/home/codemate/Projects/certify`)
> **Production target:** A single DigitalOcean Droplet running Ubuntu LTS, Docker, Docker Compose, PostgreSQL 18, Gunicorn, Nginx and Let's Encrypt.

---

## How to read this guide

| Marker | Meaning |
|---|---|
| ✅ **Verify** | Run this command now and check the stated expected outcome before continuing. |
| 📦 **Existing** | Feature/configuration that already exists in the CodeAxis repository. Nothing to build — only configure. |
| 🔨 **Manual** | Deployment configuration you must create yourself (files below do **not** exist in the repo yet). |
| ⚠️ | Important warning — read before acting. |
| `<PLACEHOLDER>` | Replace with your own value. Never commit real secrets. |

**Rules this guide follows (and you should too):**

1. This document is the **only** file added to the project. No application code, settings, models, URLs or dependencies were changed.
2. Everything marked 🔨 (Dockerfile, `docker-compose.yml`, Nginx config, Gunicorn config, production `.env`) is **new deployment scaffolding you create manually** on the server (or in a folder of your choice). It does not alter the Django application itself.
3. All credentials, domains and IPs are placeholders. **No real secret appears anywhere in this file.**
4. Do not run deployment commands from your development machine until you reach the stage where they are intended.

---

# Table of contents

1. [Project architecture, stack and dependencies](#1-project-architecture-stack-and-dependencies)
2. [Production prerequisites & Droplet creation](#2-production-prerequisites--droplet-creation)
3. [Domain, DNS records and firewall](#3-domain-dns-records-and-firewall)
4. [Dockerfile & Docker Compose production approach](#4-dockerfile--docker-compose-production-approach)
5. [PostgreSQL production database & migrations](#5-postgresql-production-database--migrations)
6. [Environment variables, production `.env` and secrets management](#6-environment-variables-production-env-and-secrets-management)
7. [Django production settings: hosts, CSRF, static, media](#7-django-production-settings-hosts-csrf-static-media)
8. [Gunicorn configuration & Nginx reverse proxy](#8-gunicorn-configuration--nginx-reverse-proxy)
9. [SSL/HTTPS with Let's Encrypt](#9-sslhttps-with-lets-encrypt)
10. [Email configuration and testing](#10-email-configuration-and-testing)
11. [Backups: Phase 14, Backup & Recovery Manager, Google Drive](#11-backups)
12. [Database migration & transferring local data to production](#12-database-migration--transferring-local-data-to-production)
13. [Initial Super Administrator & deployment verification](#13-initial-super-administrator--deployment-verification)
14. [Logs, monitoring, restart policies and troubleshooting](#14-logs-monitoring-restart-policies-and-troubleshooting)
15. [Updating the application through Git and Docker](#15-updating-the-application-through-git-and-docker)
16. [Rollback, recovery, security hardening and maintenance](#16-rollback-recovery-security-hardening-and-maintenance)
- [Appendix A — Full production `.env` template](#appendix-a--full-production-env-template)
- [Appendix B — Command cheat sheet](#appendix-b--command-cheat-sheet)
- [Appendix C — End-to-end verification checklist](#appendix-c--end-to-end-verification-checklist)
- [Appendix D — Related project documentation](#appendix-d--related-project-documentation)

---

# 1. Project architecture, stack and dependencies

## 1.1 What CodeAxis is 📦

CodeAxis is an internship, project assessment, examination, payment and certification management platform built with **Django + PostgreSQL**, developed phase-by-phase (Phases 0–14 all complete).

| Layer | Choice (as implemented) |
|---|---|
| Language | Python **3.14** (dev machine runs 3.14.4) |
| Backend | Django **6.1.2** (pinned) |
| Database | **PostgreSQL 18** — the only database for dev, test and production (dev machine runs 18.6) |
| ORM | Django ORM |
| Frontend | HTML5, Bootstrap 5, JavaScript, Django Template Language |
| Static files | **WhiteNoise** (`whitenoise==6.12.0`, `CompressedManifestStaticFilesStorage` in production) |
| Production WSGI server | **Gunicorn** (`gunicorn==26.2.0`) |
| Certificates | ReportLab, pypdf, PyMuPDF (300-DPI JPG), Pillow |
| QR codes | `qrcode[pil]` |
| Email | Django SMTP backend in production (console backend in development) |
| Env config | `django-environ==0.14.0` (all secrets from environment variables) |
| Encryption | `cryptography==50.0.2` (backup encryption, Drive token storage) |

**Pinned dependencies (`requirements.txt`):**

```text
Django==6.1.2
psycopg[binary]==3.3.6
django-environ==0.14.0
reportlab==5.0.1
Pillow==12.3.0
qrcode[pil]==8.2
gunicorn==26.2.0
whitenoise==6.12.0
pypdf==6.1.1
PyMuPDF==1.26.7
python-docx==1.2.0
cryptography==50.0.2
```

## 1.2 Repository layout 📦

Flat layout: project package `config/` plus 20 reusable apps at the repository root.

```text
/home/codemate/Projects/certify/
|-- manage.py                     # defaults to config.settings.development
|-- requirements.txt
|-- .env.example                  # documented env template (copy to .env)
|-- .env                          # local secrets (git-ignored — never committed)
|-- config/
|   |-- settings/base.py          # shared settings, reads env via django-environ
|   |-- settings/development.py   # dev (DEBUG from DJANGO_DEBUG, fallback key)
|   |-- settings/production.py    # prod (fail-fast validation, WhiteNoise, HTTPS)
|   |-- env_validation.py         # assert_production_env() — names only, no values
|   |-- urls.py  wsgi.py  asgi.py
|-- accounts/  students/  programs/  campaigns/  pricing/  enrollments/
|-- projects/  examinations/  payments/  certificates/  notifications/
|-- reports/  audit/  marketing/  ambassadors/  ai_tools/  team_announcements/
|-- backup_management/           # Backup & Recovery Manager (destinations, Drive)
|-- system_health/               # System Health Center
|-- core/                        # public pages, backups (Phase 14), shared helpers
|-- templates/                   # 134 HTML templates
|-- static/                      # CSS/JS/images (14 files, incl. payments/upi-qr.png)
|-- media/                       # PRIVATE uploads (git-ignored, ~60 MB locally)
|-- var/                         # backup staging artifacts (backups/, backup_management/)
|-- BACKUPS.md  DEPLOYMENT_CHECKLIST.md  README.md  IMPLEMENTATION_STATUS.md ...
```

**Installed apps (from `config/settings/base.py`):** `core`, `accounts`, `students`, `programs`, `campaigns`, `enrollments`, `pricing`, `projects`, `examinations`, `payments`, `certificates`, `notifications`, `reports`, `audit`, `marketing`, `ambassadors`, `ai_tools`, `team_announcements`, `backup_management`, `system_health` — plus Django contrib apps.

**Scale of the codebase (approximate, as of this writing):** ~370 Python files, **78 migration files**, 134 templates, 14 static assets.

## 1.3 Request flow and entry points 📦

```text
URL → View → Form validation → service → Model → Template or redirect
```

- `ROOT_URLCONF = "config.urls"` — mounts `/admin/`, all app URLs, `/reports/`, `/audit/`, `/system/backups/`, `/system/health/`.
- `WSGI_APPLICATION = "config.wsgi.application"` (Gunicorn target), `ASGI_APPLICATION = "config.asgi.application"`.
- Custom user: `AUTH_USER_MODEL = "accounts.User"` with roles `SUPER_ADMINISTRATOR`, `ADMINISTRATOR`, `INTERNSHIP_OFFER_MANAGER`, `ACADEMIC_CONTENT_MANAGER`, `REPORTING_AUDIT_VIEWER`, `STUDENT`.
- Server-side authorization everywhere (`accounts.permissions.super_administrator_required`, `role_required`, ownership checks). Hidden navigation is never the control.

## 1.4 Static and media handling (critical for deployment) 📦

| | Static | Media |
|---|---|---|
| Setting | `STATIC_URL=static/`, `STATIC_ROOT=<repo>/staticfiles`, `STATICFILES_DIRS=<repo>/static` | `MEDIA_URL=media/`, `MEDIA_ROOT=<repo>/media` |
| Production serving | **WhiteNoise** middleware + `CompressedManifestStaticFilesStorage` → `collectstatic` is mandatory | **Never** exposed as a public `/media/` location |
| Who serves files | Django/Gunicorn (optionally fronted by Nginx) | Authenticated Django endpoints only |

Private files (payment proofs, project submissions, application documents, profile photos) download only through role/ownership-checked endpoints such as `payments:proof_file`, `projects:submission_file`, `projects:supporting_file`, `enrollments:application_document`; public images go through guarded views (`core:program_thumbnail`, `campaigns:banner`) using `core.files.protected_file_response`.

⚠️ **Do NOT add a `location /media/` block to Nginx.** Serving `MEDIA_ROOT` publicly would expose private student data.

## 1.5 Existing operations documentation 📦

| Document | Contents |
|---|---|
| `README.md` | Stack, setup, dev commands, security notes |
| `DEPLOYMENT_CHECKLIST.md` | Phase-14 hardened-deployment checklist (bare-metal oriented) |
| `BACKUPS.md` | Phase-14 unattended PostgreSQL + media backup runbook (schedule, restore, failure recovery) |
| `backup_management/DEPLOYMENT.md` | Backup & Recovery Manager env, encryption, cron/systemd schedules |
| `backup_management/GOOGLE_DRIVE.md` | Step-by-step Google Cloud OAuth setup for Drive backups |
| `backup_management/RESTORATION.md`, `RETENTION_POLICY.md`, `SECURITY.md`, `UBUNTU_AGENT_SETUP.md` | Restore drills, retention gate, security, SFTP agent |
| `CODEAXIS_MASTER_SPEC.md`, `IMPLEMENTATION_STATUS.md`, `PHASE_PROMPTS.md` | Functional source of truth and progress |

## 1.6 What does NOT exist yet 🔨

A repository search confirms there is **no** Dockerfile, `docker-compose.yml`, Nginx config, Gunicorn config, Procfile or CI/CD pipeline in the project. Therefore:

- Sections 4, 8 and 9 of this guide give you the **complete file contents** to create.
- Section 6 gives the **production `.env`** you must write (based on `.env.example`).
- Everything else (Django settings, validation, backups, commands, permissions) is **already implemented** — you only configure it.

---

# 2. Production prerequisites & Droplet creation

## 2.1 What you need before starting

**On your Ubuntu development machine:**

```bash
# Tools used to ship code and data to the server
git --version        # any recent version
ssh --version        # key-based login to the droplet
rsync --version      # media transfer
pg_dump --version    # 18.x — MUST be >= the server major version (see §12)
python3 --version    # 3.14.x for running local pre-flight checks
```

**Account prerequisites:**

- A DigitalOcean account with a payment method.
- A domain name you control (example placeholder: `<YOUR_DOMAIN>`).
- Local project checks passing **before** you ship anything:

```bash
cd /home/codemate/Projects/certify
source myenv/bin/activate
python manage.py makemigrations --check   # expect: "No changes detected"
python manage.py check                   # expect: System check identified no issues
python manage.py test                    # expect: OK (0 failures)
```

## 2.2 Create the DigitalOcean Droplet

In the DigitalOcean control panel → **Create → Droplets**:

| Setting | Recommended value | Why |
|---|---|---|
| Image | **Ubuntu 24.04 LTS (x64)** | Stable, matches all commands below |
| Plan | **Basic / Regular SSD, 2 vCPU, 4 GB RAM** (minimum 2 GB) | Django + Gunicorn + PostgreSQL + Nginx on one host |
| Region | Closest to your students (e.g. Bangalore / London) | Latency |
| Authentication | **SSH keys** (add your laptop's `~/.id_ed25519.pub` or `~/.id_rsa.pub`) | No passwords |
| Hostname | e.g. `codeaxis-prod` | Readable in logs |
| Volume | Optional 25–50 GB block volume if you expect large media | `/media` growth |

Create a key pair if you don't have one:

```bash
ssh-keygen -t ed25519 -C "codeaxis-deploy"     # press Enter for defaults
cat ~/.ssh/id_ed25519.pub                       # paste into DigitalOcean
```

### 2.2.1 First login and swap (small droplets)

```bash
ssh root@<DROPLET_IP>

# --- Optional but recommended on 2 GB droplets: 2 GB swap file ---
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab

# --- Basic hygiene ---
apt-get update && apt-get -y upgrade
timedatectl set-timezone Asia/Kolkata          # matches DJANGO_TIME_ZONE default
timedatectl status                              # expect: Time zone: Asia/Kolkata (IST, +0530)
```

✅ **Verify:**

```bash
df -h / && free -h
```
Expected: `/` has free space; a `Swap` line exists (if you added swap). The backup system refuses to run when free disk space drops below `CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD` (default **10 %**) — keep `/` healthy.

## 2.3 Install Docker Engine + Docker Compose plugin 🔨

```bash
# Official Docker apt repository (recommended over the convenience script)
apt-get update
apt-get install -y ca-certificates curl
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
  https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

✅ **Verify:**

```bash
docker --version            # Docker version 27.x.x or newer
docker compose version      # Docker Compose version v2.x.x   (note: `docker compose`, NOT `docker-compose`)
docker run --rm hello-world # expect: "Hello from Docker!"
```

> ⚠️ All commands in this guide use **`docker compose`** (v2 plugin). If you type `docker-compose` (hyphen, v1) it will fail on a fresh install.

## 2.4 Project directory on the server 🔨

```bash
mkdir -p /opt/codeaxis && cd /opt/codeaxis
```

Everything (code, compose file, nginx/gunicorn configs, `.env`) lives here. Persistent data lives in **named Docker volumes** (never inside the container filesystem).

---

# 3. Domain, DNS records and firewall

## 3.1 DNS records

At your domain registrar (or DigitalOcean DNS), create:

| Type | Name | Value | Purpose |
|---|---|---|---|
| `A` | `@` | `<DROPLET_IP>` | Apex domain → server |
| `A` | `www` | `<DROPLET_IP>` | `www` subdomain → server |
| `CNAME` (optional) | `ftp`/`mail`/others | leave as-is | don't touch unrelated records |

Example (placeholder values):

```text
A     @     <DROPLET_IP>          TTL 3600
A     www   <DROPLET_IP>          TTL 3600
```

✅ **Verify (from your development machine):**

```bash
dig +short A <YOUR_DOMAIN>        # expect: <DROPLET_IP>
dig +short A www.<YOUR_DOMAIN>    # expect: <DROPLET_IP>
```

DNS propagation usually completes within minutes but can take up to 24–48 h. **You can continue with every other step while it propagates** — only the certificate issuance (§9) needs DNS live.

## 3.2 Host firewall (UFW) 🔨

```bash
ufw allow OpenSSH                 # keep SSH reachable before enabling!
ufw allow 80/tcp                  # HTTP  (ACME challenge + redirect)
ufw allow 443/tcp                 # HTTPS
ufw --force enable
ufw status verbose
```

✅ **Verify:** `ufw status` shows `Status: active` with exactly those three allowances. PostgreSQL (5432) is intentionally **not** exposed.

## 3.3 DigitalOcean Cloud Firewall (recommended second layer)

Create a firewall attached to the droplet:

| Direction | Protocol | Port | Sources |
|---|---|---|---|
| Inbound | TCP | 22 | Your IP (`<YOUR_IP>/32`) — or `0.0.0.0/0` if your IP is dynamic |
| Inbound | TCP | 80 | `0.0.0.0/0` |
| Inbound | TCP | 443 | `0.0.0.0/0` |
| Outbound | All | All | `0.0.0.0/0` (needed for apt, Docker, Let's Encrypt, SMTP, Google APIs) |

⚠️ Do **not** open 5432 inbound. The database is reachable only on the internal Docker network.

## 3.4 SSH hardening (do this after your first successful deploy) 🔨

```bash
sed -i 's/^#*PermitRootLogin.*/PermitRootLogin prohibit-password/' /etc/ssh/sshd_config
sed -i 's/^#*PasswordAuthentication.*/PasswordAuthentication no/'    /etc/ssh/sshd_config
systemctl restart ssh
```

✅ **Verify:** open a **new** terminal — `ssh root@<DROPLET_IP>` must still work (key-based). If it fails, fix before closing your current session.

---

# 4. Dockerfile & Docker Compose production approach

## 4.1 Design (what runs where)

```text
                    Internet
                       │
              ┌────────▼────────┐
              │  Nginx :80/:443 │  TLS termination, ACME webroot, proxy
              └────────┬────────┘
                       │  http://web:8000  (internal Docker network only)
              ┌────────▼────────┐
              │  Gunicorn (web) │  Django + WhiteNoise static  ← collectstatic on start
              └───┬─────────┬───┘
                  │         │
        ┌─────────▼──┐   ┌──▼──────────────────────────────┐
        │ PostgreSQL │   │ Named volumes:                   │
        │ 18 (db)    │   │  postgres_data, media_data,      │
        │ no public  │   │  backup_data, backup_mgmt_data,  │
        │ port       │   │  certbot_certs, acme_challenge   │
        └────────────┘   └──────────────────────────────────┘

  scheduler      → long-running `run_backup_scheduler` (Phase 14, 02:00 IST daily)
  host cron      → backup_management queue/verify/retention + Let's Encrypt renewal
```

**Services defined in `docker-compose.yml`:**

| Service | Image | Role | Restart |
|---|---|---|---|
| `db` | `postgres:18` | PostgreSQL 18, internal only, named volume | `unless-stopped` |
| `web` | built from `Dockerfile` | Gunicorn + Django + WhiteNoise | `unless-stopped` |
| `scheduler` | same image | `manage.py run_backup_scheduler` (Phase 14 daily backups) | `unless-stopped` |
| `nginx` | `nginx:1.27-alpine` | Reverse proxy, TLS, ports 80/443 | `unless-stopped` |
| `certbot` | `certbot/certbot` | Run **on demand / via cron**, not as a daemon (`profiles: [certbot]`) | — |

**Persistence strategy (survives `docker compose down`, image rebuilds and upgrades):**

| Data | Volume | Mounted at |
|---|---|---|
| PostgreSQL data | `postgres_data` | `/var/lib/postgresql/data` |
| Media files (`MEDIA_ROOT`) | `media_data` | `/app/media` |
| Phase-14 backups (`BACKUP_STAGING_DIR`) | `backup_data` | `/app/var/backups` |
| Backup & Recovery artifacts (`CODEAXIS_BACKUP_STORAGE_PATH`) | `backup_mgmt_data` | `/app/var/backup_management` |
| Let's Encrypt certificates | `certbot_certs` | `/etc/letsencrypt` (nginx: ro, certbot: rw) |
| ACME challenge files | `acme_challenge` | `/var/www/acme` |

⚠️ **`docker compose down -v` deletes every volume above (all data). Never run it in production.** Plain `docker compose down` keeps volumes.

## 4.2 Create the files (copy exactly, then edit placeholders)

Create this directory on the server:

```bash
mkdir -p /opt/codeaxis/deploy
```

### 🔨 File 1 — `/opt/codeaxis/.dockerignore`

Keeps secrets, local data and git history out of the build context:

```dockerignore
.git
.gitignore
myenv/
.venv/
venv/
__pycache__/
*.py[cod]
.env
.env.*
!.env.example
staticfiles/
media/
var/
backups/
*.log
*.dump
*.dump.gpg
*.sql.gz
*.tar.gz
.idea/
.vscode/
.DS_Store
*.md
```

### 🔨 File 2 — `/opt/codeaxis/Dockerfile`

```dockerfile
# syntax=docker/dockerfile:1
# CodeAxis production image: Django + Gunicorn + WhiteNoise + pg_dump client.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Kolkata

WORKDIR /app

# OS packages:
#  - tzdata            -> zoneinfo for Asia/Kolkata (backup schedules)
#  - tar, gzip         -> media backups (tar.gz) and restores
#  - postgresql-client-18 -> pg_dump MUST be >= server major version (18);
#    Debian's default client is older and pg_dump refuses newer servers.
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        ca-certificates curl gnupg tzdata tar gzip; \
    curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
        | gpg --dearmor -o /usr/share/keyrings/pgdg.gpg; \
    echo "deb [signed-by=/usr/share/keyrings/pgdg.gpg] https://apt.postgresql.org/pub/repos/apt \
        $(. /etc/os-release && echo "$VERSION_CODENAME")-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list; \
    apt-get update; \
    apt-get install -y --no-install-recommends postgresql-client-18; \
    rm -rf /var/lib/apt/lists/*

# Non-root application user (uid 10001 — used for volume/file ownership)
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin codeaxis

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Directories that become named volumes (ownership inherited by the volumes)
RUN mkdir -p /app/staticfiles /app/media /app/var/backups /app/var/backup_management \
    && chown -R codeaxis:codeaxis /app

USER codeaxis
EXPOSE 8000

CMD ["gunicorn", "--config", "deploy/gunicorn.conf.py", "config.wsgi:application"]
```

✅ **Verify after building (§4.4):**

```bash
docker compose run --rm --no-deps web pg_dump --version
# expect: pg_dump (PostgreSQL) 18.x
docker compose run --rm --no-deps web python -c "import django; print(django.get_version())"
# expect: 6.1.2
```

### 🔨 File 3 — `/opt/codeaxis/deploy/gunicorn.conf.py`

```python
"""Gunicorn configuration for CodeAxis (used inside the web container)."""
import multiprocessing
import os

bind = "0.0.0.0:8000"

# 2*CPU+1 is the usual rule; override with GUNICORN_WORKERS if needed.
workers = int(os.environ.get("GUNICORN_WORKERS", max(2, (multiprocessing.cpu_count() * 2) + 1)))
worker_class = "sync"
worker_tmp_dir = "/dev/shm"          # avoid /tmp stalls on small droplets

timeout = int(os.environ.get("GUNICORN_TIMEOUT", 120))      # certificate PDF generation can be slow
graceful_timeout = 30
keepalive = 5

# Logs to stdout/stderr -> captured by `docker compose logs`
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("GUNICORN_LOG_LEVEL", "info")
capture_output = True

# Nginx runs in a sibling container, so its IP is not 127.0.0.1.
# Without this, Gunicorn strips X-Forwarded-For/X-Forwarded-Proto and
# Django would see the proxy IP and an "insecure" scheme.
# Safe because gunicorn's port is NOT published outside the Docker network.
forwarded_allow_ips = "*"
secure_scheme_headers = {"X-Forwarded-Proto": "https"}
```

### 🔨 File 4 — `/opt/codeaxis/docker-compose.yml`

```yaml
# CodeAxis production stack — see production_deploy_guide.md
name: codeaxis

services:
  db:
    image: postgres:18
    restart: unless-stopped
    environment:
      POSTGRES_DB: ${POSTGRES_DB}
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
      TZ: Asia/Kolkata
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
      interval: 10s
      timeout: 5s
      retries: 5
      start_period: 20s
    # No `ports:` -> PostgreSQL is never reachable from the internet.
    logging:
      driver: json-file
      options: { max-size: "10m", max-file: "5" }

  web:
    build:
      context: .
      dockerfile: Dockerfile
    restart: unless-stopped
    env_file: .env                 # secrets enter the container environment only
    depends_on:
      db:
        condition: service_healthy
    volumes:
      - media_data:/app/media
      - backup_data:/app/var/backups
      - backup_mgmt_data:/app/var/backup_management
    # collectstatic runs on every start (WhiteNoise manifest must exist),
    # then Gunicorn starts. Migrations are run manually (§5, §15).
    command: >
      sh -c "python manage.py collectstatic --noinput
             && gunicorn --config deploy/gunicorn.conf.py config.wsgi:application"
    expose:
      - "8000"
    healthcheck:
      test: ["CMD-SHELL", "python -c \"import socket;s=socket.create_connection(('127.0.0.1',8000),3);s.close()\""]
      interval: 30s
      timeout: 5s
      retries: 5
      start_period: 40s
    logging:
      driver: json-file
      options: { max-size: "10m", max-file: "5" }

  scheduler:
    build:
      context: .
      dockerfile: Dockerfile
    restart: unless-stopped
    env_file: .env
    depends_on:
      db:
        condition: service_healthy
    volumes:
      - media_data:/app/media
      - backup_data:/app/var/backups
      - backup_mgmt_data:/app/var/backup_management
    command: python manage.py run_backup_scheduler     # Phase 14: daily 02:00 Asia/Kolkata
    logging:
      driver: json-file
      options: { max-size: "10m", max-file: "5" }

  nginx:
    image: nginx:1.27-alpine
    restart: unless-stopped
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./deploy/nginx.conf:/etc/nginx/conf.d/default.conf:ro
      - certbot_certs:/etc/letsencrypt:ro
      - acme_challenge:/var/www/acme:ro
    depends_on:
      - web
    logging:
      driver: json-file
      options: { max-size: "10m", max-file: "5" }

  # On-demand only: `docker compose run --rm certbot ...` (§9). Never started by `up -d`.
  certbot:
    image: certbot/certbot
    profiles: ["certbot"]
    entrypoint: ["certbot"]
    volumes:
      - certbot_certs:/etc/letsencrypt
      - acme_challenge:/var/www/acme

volumes:
  postgres_data:
  media_data:
  backup_data:
  backup_mgmt_data:
  certbot_certs:
  acme_challenge:
```

> **Why `env_file: .env` instead of copying `.env` into the image?** Secrets are injected as environment variables at runtime and never baked into image layers. `docker images` / a leaked image cannot reveal them. Django's `django-environ` also reads a `.env` file if present, but **environment variables win**, so the container does not need the file at all.

### 🔨 File 5 — `/opt/codeaxis/.env` (production)

Do **not** copy your development `.env`. Build a fresh one from the template in **§6 / Appendix A** (based on `.env.example`), then:

```bash
chmod 600 /opt/codeaxis/.env
```

## 4.3 Build the image

```bash
cd /opt/codeaxis
docker compose build web
```

✅ **Verify:**

```bash
docker compose images            # expect: codeaxis-web (created), postgres:18, nginx:1.27-alpine
docker compose config --quiet    # expect: no output = compose file + .env parse cleanly
```

If `docker compose config` errors, a variable referenced with `${...}` is missing from `.env` — the message names the variable (never its value).

## 4.4 Optional: keep compose files in git

`docker-compose.yml`, `Dockerfile`, `deploy/*` contain **no secrets** (secrets live only in `.env`, which is already git-ignored). You may commit them to the repository for reproducibility. That is a deliberate project decision — this guide does not change any tracked file.

---

# 5. PostgreSQL production database & migrations

## 5.1 Start the database first

```bash
cd /opt/codeaxis
docker compose up -d db
```

✅ **Verify:**

```bash
docker compose ps db
# expect: STATE "running (healthy)" after ~20 s

docker compose exec db pg_isready -U $POSTGRES_USER -d $POSTGRES_DB
# expect: accepting connections
```

> The values of `POSTGRES_USER` / `POSTGRES_DB` come from `.env` (see §6). For a quick manual check substitute the literal names you chose, e.g. `pg_isready -U codeaxis -d codeaxis`.

⚠️ **Password note:** `POSTGRES_PASSWORD` is applied only the **first** time the `postgres_data` volume is initialized. If you later change the value in `.env`, the database keeps the old password. Fix it inside the database instead of recreating the volume:

```bash
docker compose exec db psql -U <POSTGRES_USER> -d <POSTGRES_DB> \
  -c "ALTER USER <POSTGRES_USER> PASSWORD '<NEW_PASSWORD>';"
# then update .env to match
```

## 5.2 Run migrations 📦

Migrations already exist (78 migration files). Never create, edit or reset them outside a normal development change.

**Fresh database (no data transfer yet):**

```bash
cd /opt/codeaxis
docker compose exec web python manage.py migrate
```

**After restoring an existing local dump (§12):** run `migrate` anyway — it is a no-op when the schema is current, and it applies anything newer:

```bash
docker compose exec web python manage.py migrate
```

✅ **Verify:**

```bash
docker compose exec web python manage.py showmigrations | tail -5
# expect: no "[ ]" (unapplied) lines anywhere

docker compose exec web python manage.py makemigrations --check --dry-run
# expect: No changes detected

docker compose exec web python manage.py check
# expect: System check identified no issues (0 silenced).
```

## 5.3 Production Django checks (gate before going live)

```bash
docker compose exec web python manage.py check --deploy
```

Expected: only the warnings documented as accepted in `DEPLOYMENT_CHECKLIST.md` §8 (HSTS/SSL settings are intentionally on). Any **error** (missing `DJANGO_SECRET_KEY`, empty `DJANGO_ALLOWED_HOSTS`, `DEBUG=true`, missing `POSTGRES_PASSWORD`, missing `EMAIL_HOST`, non-HTTPS `DJANGO_CSRF_TRUSTED_ORIGINS` or `BACKUP_UPLOAD_URL`) must be fixed in `.env` first — the message names the variable.

Run the test suite once on the server (uses a separate `test_*` database; your data is untouched):

```bash
docker compose exec web python manage.py test
# expect: OK (all tests pass)
```

---

# 6. Environment variables, production `.env` and secrets management

## 6.1 How configuration works 📦

- `config/settings/base.py` loads `/app/.env` if present via `django-environ`, but **real environment variables take precedence** — in Docker they come from `env_file: .env` in compose.
- `config/settings/production.py` is selected by `DJANGO_SETTINGS_MODULE=config.settings.production` and **fails fast** through `config/env_validation.py`:

| Check | Rejection message names |
|---|---|
| Secret key missing / < 32 chars / contains `insecure`, `change-me`, `changeme`, `django-insecure` | `DJANGO_SECRET_KEY` |
| `DEBUG` true | `DJANGO_DEBUG` |
| `ALLOWED_HOSTS` empty or contains `*` | `DJANGO_ALLOWED_HOSTS` |
| Database engine not PostgreSQL, or missing `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | `POSTGRES_*` |
| `EMAIL_HOST` empty | `EMAIL_HOST` |
| Any `DJANGO_CSRF_TRUSTED_ORIGINS` entry not starting with `https://` | `DJANGO_CSRF_TRUSTED_ORIGINS` |
| `BACKUP_UPLOAD_URL` not `https://` (unless `BACKUP_ALLOW_INSECURE_UPLOAD=true`) | `BACKUP_UPLOAD_URL` |
| Login lockout values not positive integers | `LOGIN_MAX_ATTEMPTS`, `LOGIN_MAX_IP_ATTEMPTS`, `LOGIN_LOCKOUT_WINDOW_MINUTES` |

Error output lists **variable names only — never values**, so secrets cannot leak into logs.

⚠️ **Typo pitfall:** a misspelled key (e.g. `DJNGO_SECRET_KEY=...`) silently leaves `DJANGO_SECRET_KEY` unset and production refuses to boot with *"DJANGO_SECRET_KEY is not set."* Always copy names exactly from `.env.example` / Appendix A.

## 6.2 Generate secrets (development machine or server)

```bash
# Django secret key (64 hex chars — passes the >= 32 rule, no shell-hostile characters)
openssl rand -hex 32

# PostgreSQL password
openssl rand -hex 24

# Optional: backup upload token (only if you configure BACKUP_UPLOAD_URL)
openssl rand -hex 32
```

Rules:

- Values with spaces or `#` must be **single-quoted** in `.env`.
- Never commit `.env` (`.gitignore` already excludes it: `.env`, `.env.*`, `!.env.example`).
- Never print `.env` into shell history, screenshots or tickets: `chmod 600 .env`, and prefer `cat` → edit in `vi`/`nano` over `echo "SECRET=..."`.
- Treat **every** value in `.env.example` as an untrusted placeholder — replace all credentials (including any SMTP-looking example values) with your own.
- Rotate `DJANGO_SECRET_KEY` only with care: it encrypts Backup & Recovery Google Drive tokens (Fernet key derived from it) — changing it makes stored Drive tokens unreadable (reconnect Drive afterwards).

## 6.3 Production `.env` — the complete variable list

Create `/opt/codeaxis/.env` from the template in **Appendix A**. Summary of what each group does:

### Required (production will not boot without these)

| Variable | Example (placeholder) | Notes |
|---|---|---|
| `DJANGO_SETTINGS_MODULE` | `config.settings.production` | selects `config/settings/production.py` |
| `DJANGO_SECRET_KEY` | *(generated, ≥ 32 chars)* | validated at boot |
| `DJANGO_DEBUG` | `false` | `true` is rejected in production |
| `DJANGO_ALLOWED_HOSTS` | `<YOUR_DOMAIN>,www.<YOUR_DOMAIN>` | hostnames only, **no scheme, no `*`** |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://<YOUR_DOMAIN>,https://www.<YOUR_DOMAIN>` | **full https origins** (validated) |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | `codeaxis` / `codeaxis` / *(generated)* | never hard-coded in code |
| `POSTGRES_HOST` | `db` | **Docker service name**, not `localhost` |
| `POSTGRES_PORT` | `5432` | internal network only |
| `EMAIL_HOST` | `smtp.gmail.com` | validated non-empty |
| `EMAIL_PORT` / `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` / `EMAIL_USE_TLS` | `587` / *(your account)* / *(app password)* / `true` | see §10 |
| `DEFAULT_FROM_EMAIL` | `CodeAxis <no-reply@<YOUR_DOMAIN>>` | sender identity |
| `SITE_BASE_URL` | `https://<YOUR_DOMAIN>` | absolute base for certificate QR/verification links |

### Strongly recommended (production hardening — all already supported by `config/settings/production.py`)

| Variable | Value | Effect |
|---|---|---|
| `DJANGO_SECURE_SSL_REDIRECT` | `true` | redirect plain HTTP → HTTPS (default `true`) |
| `DJANGO_SECURE_HSTS_SECONDS` | `31536000` | 1-year HSTS (default) |
| `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` | `true` | covers `www` (default `true`) |
| `DJANGO_SECURE_HSTS_PRELOAD` | `false` | opt-in only; hard to undo |
| `DJANGO_TRUST_X_FORWARDED_PROTO` | `true` | trust Nginx's `X-Forwarded-Proto` (default `true`) |
| `DJANGO_SESSION_COOKIE_AGE` | `43200` | 12 h sessions (default) |
| `DJANGO_LOG_LEVEL` | `INFO` | console logging only |
| `DJANGO_TIME_ZONE` | `Asia/Kolkata` | default |
| `LOGIN_MAX_ATTEMPTS` / `LOGIN_MAX_IP_ATTEMPTS` / `LOGIN_LOCKOUT_WINDOW_MINUTES` | `5` / `20` / `15` | brute-force lockout (defaults) |

### Backups (see §11)

`BACKUP_ENABLED`, `BACKUP_STAGING_DIR=/app/var/backups`, `BACKUP_UPLOAD_URL` (empty = local-only), `BACKUP_UPLOAD_TOKEN`, `BACKUP_DELETE_AFTER_UPLOAD`, `BACKUP_DB_RETENTION_DAYS=14`, `BACKUP_MEDIA_RETENTION_DAYS=30`, `BACKUP_SCHEDULE_TIME=02:00`, `BACKUP_TIMEZONE=Asia/Kolkata`,
`CODEAXIS_BACKUP_ENABLED=true`, `CODEAXIS_BACKUP_STORAGE_PATH=/app/var/backup_management`, `CODEAXIS_BACKUP_TEMP_PATH=/app/var/backup_management/tmp`, `CODEAXIS_BACKUP_TIMEZONE=Asia/Kolkata`, `CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME=02:00`, plus optional `CODEAXIS_BACKUP_ENCRYPTION_*` (§11.6).

### Optional integrations

`PAYMENT_INSTRUCTIONS`, `PAYMENT_QR_IMAGE_URL=/static/payments/upi-qr.png` (file exists in `static/payments/`), `GOOGLE_DRIVE_CLIENT_ID`, `GOOGLE_DRIVE_CLIENT_SECRET`, `GOOGLE_DRIVE_REDIRECT_URI=https://<YOUR_DOMAIN>/system/backups/gdrive/callback/`, `AI_PROVIDER`/`AI_API_KEY` (defaults keep the built-in rules engines).

✅ **Verify the file loads (run after the stack is up):**

```bash
cd /opt/codeaxis
docker compose config --quiet && echo "compose OK"
docker compose exec web python -c "
import os
required = ['DJANGO_SETTINGS_MODULE','DJANGO_SECRET_KEY','DJANGO_ALLOWED_HOSTS',
            'DJANGO_CSRF_TRUSTED_ORIGINS','POSTGRES_DB','POSTGRES_USER',
            'POSTGRES_PASSWORD','EMAIL_HOST','SITE_BASE_URL']
missing = [k for k in required if not os.environ.get(k)]
print('MISSING:', missing) if missing else print('all required variables present')
"
# expect: all required variables present
```

---

# 7. Django production settings: hosts, CSRF, static, media

## 7.1 What production settings already do 📦

`config/settings/production.py` (no changes needed):

- `DEBUG = False`, requires a strong `DJANGO_SECRET_KEY`.
- Inserts **WhiteNoise** middleware at position 1 and sets
  `STORAGES["staticfiles"] = whitenoise.storage.CompressedManifestStaticFilesStorage` → **`collectstatic` is mandatory** (the `web` command in compose runs it on every start).
- `SECURE_SSL_REDIRECT` (default on), `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, HSTS (1 year, subdomains on, preload off), `X_FRAME_OPTIONS=DENY`, `SECURE_REFERRER_POLICY=same-origin`, `SECURE_CONTENT_TYPE_NOSNIFF`.
- `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")` when `DJANGO_TRUST_X_FORWARDED_PROTO=true` (default).
- Forces `EMAIL_BACKEND = smtp` and requires `EMAIL_HOST`.
- Ends with `assert_production_env(globals())`.

## 7.2 Allowed hosts & CSRF trusted origins

`.env`:

```dotenv
DJANGO_ALLOWED_HOSTS=<YOUR_DOMAIN>,www.<YOUR_DOMAIN>
DJANGO_CSRF_TRUSTED_ORIGINS=https://<YOUR_DOMAIN>,https://www.<YOUR_DOMAIN>
```

- `ALLOWED_HOSTS` entries are **hostnames without scheme** (validated: must be non-empty, no `*`).
- `CSRF_TRUSTED_ORIGINS` entries are **full origins with `https://`** (validated) — without them every login/POST returns **400 CSRF verification failed**.

✅ **Verify:**

```bash
docker compose exec web python -c "
from django.conf import settings
print('ALLOWED_HOSTS      :', settings.ALLOWED_HOSTS)
print('CSRF_TRUSTED_ORIGINS:', settings.CSRF_TRUSTED_ORIGINS)
print('DEBUG              :', settings.DEBUG)
print('SITE_BASE_URL      :', settings.SITE_BASE_URL)
"
# expect: your domain(s), DEBUG False, https:// SITE_BASE_URL
```

## 7.3 Static files

- Source: `static/` (14 files: CSS, JS, branding, `payments/upi-qr.png`).
- Output: `staticfiles/` (created by `collectstatic`, hashed + precompressed, served by WhiteNoise with long-lived cache headers).
- Runs automatically in the `web` container start command; run manually when needed:

```bash
docker compose exec web python manage.py collectstatic --noinput
# expect: "1xxx static files copied ..."
```

✅ **Verify after HTTPS is up (§9):**

```bash
curl -sI https://<YOUR_DOMAIN>/static/css/app.css | head -5
# expect: HTTP/2 200, cache-control with max-age (hashed filename in the URL)
```

> **Do not** point Nginx at `/app/staticfiles` with an `alias` unless you also mount the volume there. This guide proxies **everything** to Gunicorn and lets WhiteNoise serve static — simplest and correct (hashed immutable URLs make the extra hop cheap).

## 7.4 Media files (private by design) 📦

- `MEDIA_ROOT = <repo>/media` → volume `media_data` at `/app/media`.
- Private files are streamed only through authenticated endpoints; public thumbnails/banners go through guarded views.
- `media/` is **git-ignored** — it never ships with `git clone`; you transfer it separately (§12).

⚠️ **Nginx must not serve `/media/`.** Add only `client_max_body_size` (see §8) so upload limits are enforced as a second line of defence (app-level limits already exist: payment proofs 5 MB, photos 2 MB, AI tools 5 MB, project files per-template `maximum_file_size`).

✅ **Verify privacy after go-live:**

```bash
# Without login this must NOT return a file:
curl -sI https://<YOUR_DOMAIN>/media/payments/proofs/some-file.png
# expect: 301/404 from Django (no /media/ location in Nginx), never 200
```

---

# 8. Gunicorn configuration & Nginx reverse proxy

## 8.1 Gunicorn

Already provided in §4.2 (`deploy/gunicorn.conf.py`) and started by the `web` service:

- binds `0.0.0.0:8000` **inside the container only** (no host port published),
- `workers = 2×CPU + 1` (override with `GUNICORN_WORKERS`),
- `timeout = 120` (certificate rendering),
- logs to stdout → `docker compose logs web`,
- `forwarded_allow_ips = "*"` so Nginx's forwarded headers reach Django.

Manual run (debugging only):

```bash
docker compose exec web gunicorn --config deploy/gunicorn.conf.py config.wsgi:application --bind 127.0.0.1:8001
```

## 8.2 Nginx — stage 1: HTTP only (needed before certificates exist) 🔨

Create `/opt/codeaxis/deploy/nginx.conf` **with the HTTP-only version first** (the HTTPS version references certificate files that do not exist yet — starting Nginx with it would crash-loop):

```nginx
# ---------- Stage 1: HTTP only (before Let's Encrypt) ----------
server {
    listen 80;
    listen [::]:80;
    server_name <YOUR_DOMAIN> www.<YOUR_DOMAIN>;

    server_tokens off;

    # Let's Encrypt ACME challenge (webroot shared with the certbot service)
    location /.well-known/acme-challenge/ {
        root /var/www/acme;
    }

    # Everything else -> HTTPS once the certificate exists (§9 stage 2)
    location / {
        return 301 https://$host$request_uri;
    }
}
```

Bring the stack up:

```bash
cd /opt/codeaxis
docker compose up -d
```

✅ **Verify:**

```bash
docker compose ps
# expect: db (healthy), web (healthy), nginx (running), scheduler (running) — all "Up"

curl -sI http://<YOUR_DOMAIN>/ | head -3
# expect: HTTP/1.1 301 Moved Permanently -> Location: https://<YOUR_DOMAIN>/
# (once DNS has propagated; before that, test with: curl -sI http://<DROPLET_IP>/ )
```

## 8.3 Nginx — stage 2: full reverse proxy (after certificates, §9)

Replace `/opt/codeaxis/deploy/nginx.conf` with:

```nginx
# ---------- Stage 2: HTTP -> HTTPS + reverse proxy ----------
server {
    listen 80;
    listen [::]:80;
    server_name <YOUR_DOMAIN> www.<YOUR_DOMAIN>;

    server_tokens off;

    location /.well-known/acme-challenge/ {
        root /var/www/acme;
    }

    location / {
        return 301 https://$host$request_uri;
    }
}

server {
    listen 443 ssl;
    listen [::]:443 ssl;
    http2 on;
    server_name <YOUR_DOMAIN> www.<YOUR_DOMAIN>;

    server_tokens off;

    # --- TLS (paths created by certbot, §9) ---
    ssl_certificate     /etc/letsencrypt/live/<YOUR_DOMAIN>/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/<YOUR_DOMAIN>/privkey.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;
    ssl_session_cache   shared:SSL:10m;
    ssl_session_timeout 1d;

    # --- Upload limit (second line of defence; app enforces its own limits) ---
    client_max_body_size 100m;

    # --- Optional: basic rate limiting for the whole site ---
    # limit_req_zone $binary_remote_addr zone=general:10m rate=10r/s;

    location / {
        proxy_pass http://web:8000;
        proxy_http_version 1.1;

        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;   # REQUIRED by Django HTTPS logic
        proxy_set_header Connection        "";

        proxy_read_timeout    120s;
        proxy_send_timeout    120s;
        proxy_redirect        off;
        client_body_buffer_size 16k;
    }

    # NOTE: intentionally NO `location /static/` alias and NO `location /media/`.
    # Static is served by WhiteNoise through the proxy; media must stay private.
}
```

Reload:

```bash
docker compose exec nginx nginx -t        # expect: syntax is ok, test is successful
docker compose exec nginx nginx -s reload # expect: no output
```

⚠️ `proxy_set_header X-Forwarded-Proto $scheme;` is **required**. Without it Django sees plain HTTP while `SECURE_SSL_REDIRECT=True`, producing an infinite redirect loop.

## 8.4 Proxy behaviour checklist

| Header / setting | Nginx sets | Why |
|---|---|---|
| `Host` | `$host` | `ALLOWED_HOSTS` validation |
| `X-Forwarded-Proto` | `$scheme` | Django `SECURE_PROXY_SSL_HEADER`, secure cookies, redirects |
| `X-Forwarded-For` | `$proxy_add_x_forwarded_for` | client IP for login lockout (`REMOTE_ADDR` is set by the proxy) |
| `client_max_body_size` | `100m` | uploads (proofs ≤ 5 MB, project files per template) |
| `/media/` | **absent** | private files only via Django |

---

# 9. SSL/HTTPS with Let's Encrypt

## 9.1 Issue the certificate (DNS must already point at the droplet)

```bash
cd /opt/codeaxis

# Optional first attempt against the staging server (avoids rate limits while testing):
docker compose run --rm certbot certonly --staging \
  --webroot -w /var/www/acme \
  -d <YOUR_DOMAIN> -d www.<YOUR_DOMAIN> \
  --email <your-email@example.com> --agree-tos --non-interactive --no-eff-email

# Real issuance (drop --staging):
docker compose run --rm certbot certonly \
  --webroot -w /var/www/acme \
  -d <YOUR_DOMAIN> -d www.<YOUR_DOMAIN> \
  --email <your-email@example.com> --agree-tos --non-interactive --no-eff-email
```

✅ **Verify:**

```bash
docker compose run --rm certbot certificates
# expect: Certificate Name: live/<YOUR_DOMAIN>, Domains: <YOUR_DOMAIN> www.<YOUR_DOMAIN>

ls -l /opt/codeaxis  # (certs live in the certbot_certs volume)
docker compose exec nginx ls /etc/letsencrypt/live/
# expect: <YOUR_DOMAIN>
```

## 9.2 Switch Nginx to HTTPS

1. Replace `deploy/nginx.conf` with the **stage 2** file from §8.3.
2. `docker compose exec nginx nginx -t && docker compose exec nginx nginx -s reload`

✅ **Verify:**

```bash
curl -sI https://<YOUR_DOMAIN>/ | head -5
# expect: HTTP/2 200

curl -sI http://<YOUR_DOMAIN>/ | head -3
# expect: HTTP/1.1 301 ... Location: https://<YOUR_DOMAIN>/

echo | openssl s_client -connect <YOUR_DOMAIN>:443 -servername <YOUR_DOMAIN> 2>/dev/null \
  | openssl x509 -noout -subject -dates
# expect: subject = CN=<YOUR_DOMAIN>, notAfter = ~90 days from today
```

## 9.3 Automatic renewal

Certificates last 90 days. Use host cron (simplest — it can reload Nginx in the same command):

```bash
mkdir -p /var/log/codeaxis
crontab -e
```

Add:

```cron
# Let's Encrypt renewal (any time works; LE renews when < 30 days remain)
# Runs daily; `certbot renew` is a no-op when nothing is due, and the reload is harmless.
30 2 * * * cd /opt/codeaxis && docker compose run --rm certbot renew --webroot -w /var/www/acme --quiet && docker compose exec -T nginx nginx -s reload >> /var/log/codeaxis/letsencrypt.log 2>&1
```

> Alternative: a long-running `certbot` service looping `certbot renew` every 12 h — then add a separate daily `docker compose exec nginx nginx -s reload`. The cron approach above combines both safely.

✅ **Verify renewal logic:**

```bash
cd /opt/codeaxis
docker compose run --rm certbot renew --webroot -w /var/www/acme --dry-run
# expect: "... simulated renewal ...Congratulations, all simulated renewals succeeded"
```

---

# 10. Email configuration and testing

## 10.1 Existing behaviour 📦

- Development prints mail to the `runserver` console; **production forces** `django.core.mail.backends.smtp.EmailBackend` and refuses to boot without `EMAIL_HOST`.
- Used for: team-account **email OTP verification** (6 digits, 10-minute expiry, 5 attempts, resend cooldown), payment instructions, certificate delivery, contact/notifications. Delivery outcomes are recorded under **Email deliveries** in the administrator dashboard (`notifications` app).

## 10.2 Configure SMTP (Gmail example) 🔨

In `.env`:

```dotenv
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_HOST_USER=<your-gmail-or-domain-account>@example.com
EMAIL_HOST_PASSWORD=<16-char-Google-App-Password>
EMAIL_USE_TLS=true
EMAIL_TIMEOUT=10
DEFAULT_FROM_EMAIL=CodeAxis <no-reply@<YOUR_DOMAIN>>
```

Getting a Gmail App Password:

1. Enable **2-Step Verification** on the Google account.
2. Google Account → Security → **App passwords** → create one named `CodeAxis production`.
3. Copy the 16-character value into `EMAIL_HOST_PASSWORD` (never the account password).

For a transactional provider (SendGrid, Mailgun, Amazon SES, Postmark) use the same variables with that provider's host/port/user — no code changes.

⚠️ The sender address must be the account itself or an alias verified with the provider, or Gmail/your provider will reject the message.

## 10.3 Test email from the production container

```bash
cd /opt/codeaxis

# 1) Raw SMTP smoke test
docker compose exec web python manage.py shell -c "
from django.core.mail import send_mail
n = send_mail(
    'CodeAxis production SMTP test',
    'If you received this, SMTP is working.',
    None,                       # uses DEFAULT_FROM_EMAIL
    ['<your-personal-inbox@example.com>'],
)
print('sent:', n)
"
# expect: sent: 1   AND the message arrives in the inbox (check spam once)
```

```bash
# 2) Real product flow: create a team account as Super Administrator (§13),
#    then confirm the OTP email arrives and the account cannot sign in until verified.
#    Delivery row appears in the admin dashboard under "Email deliveries".
```

✅ **Verify:**

| Check | Expected |
|---|---|
| Shell test | `sent: 1`, inbox receives mail |
| Team account creation | OTP email received; sign-in blocked until verified at `/accounts/verify-email/` |
| Dashboard → Email deliveries | status `SENT` (not `FAILED`/`RETRYING`) |
| `docker compose logs web \| grep -i smtp` | no authentication errors |

If mail fails: confirm App Password (not account password), `EMAIL_USE_TLS=true` for port 587, outbound 587/tcp allowed by the firewall (default UFW allows all outbound), and that the sender matches the provider account.

---

# 11. Backups

CodeAxis ships **two independent backup systems**, both fully implemented 📦. This section shows how each runs under Docker.

## 11.1 System overview

| | **Phase 14 backups** (`core`) | **Backup & Recovery Manager** (`backup_management`) |
|---|---|---|
| Env namespace | `BACKUP_*` | `CODEAXIS_BACKUP_*` |
| Artifacts | `pg_dump` → `.sql.gz` (database), `tar.gz` of `MEDIA_ROOT` (media) | Encrypted database/media backups, destinations, transfers, retention gate, alerts |
| Storage | `BACKUP_STAGING_DIR` = `/app/var/backups` (volume `backup_data`) | `CODEAXIS_BACKUP_STORAGE_PATH` = `/app/var/backup_management` (volume `backup_mgmt_data`) |
| Schedule | Daily **02:00 `Asia/Kolkata`** (= 20:30 UTC previous day), timezone-aware even on UTC hosts | Daily `02:00` + weekly (Mon) + monthly (1st) in `CODEAXIS_BACKUP_TIMEZONE`; evaluated in-process |
| Run via | long-running `run_backup_scheduler` → compose **`scheduler`** service | `process_pending_backups` + friends → **host cron** (below) |
| Docs | `BACKUPS.md` | `backup_management/DEPLOYMENT.md`, `RESTORATION.md`, `RETENTION_POLICY.md` |

Both systems may run side by side (distinct namespaces, no collisions).

## 11.2 Phase 14 scheduler (compose service) 📦

Already defined in `docker-compose.yml`:

```yaml
scheduler:
  command: python manage.py run_backup_scheduler
```

✅ **Verify:**

```bash
docker compose logs scheduler | tail -5
docker compose exec web python manage.py run_backup_scheduler --dry-run
# expect: Next backup run: <tomorrow 02:00 +05:30> (today 20:30 UTC), ...
```

One-off run right now (exit code 1 if a backup fails):

```bash
docker compose exec web python manage.py run_backup_scheduler --once
```

## 11.3 Phase 14 status, manual runs and verification 📦

```bash
# Manual backups
docker compose exec web python manage.py backup_database   # pg_dump -> .sql.gz + BackupRecord
docker compose exec web python manage.py backup_media      # tar.gz of MEDIA_ROOT + BackupRecord

# Status (no secrets: filenames, timestamps, sizes only)
docker compose exec web python manage.py backup_status
docker compose exec web python manage.py backup_status --json

# Integrity (size + SHA-256 + gzip/tar readability)
docker compose exec web python manage.py verify_backup --record <ID>
```

HTTP endpoint (Super Administrator only): `GET https://<YOUR_DOMAIN>/system/backups/status/`.

✅ **Verify:** `backup_status` shows today's `database` and `media` successes; `verify_backup --record <ID>` prints **Backup OK**.

## 11.4 Backup & Recovery Manager scheduling (host cron) 📦

`process_pending_backups` both creates due scheduled backups (timezone-aware) and runs queued jobs; long jobs are spawned detached so web workers stay responsive.

```bash
mkdir -p /var/log/codeaxis
crontab -e
```

Add (times shown in **UTC**, identical instants to the Asia/Kolkata times documented in `backup_management/DEPLOYMENT.md`; Ubuntu's cron does not honour `CRON_TZ`, so convert instead):

```cron
# --- Backup & Recovery Manager (Docker equivalents of DEPLOYMENT.md §6) ---
# every 15 min: queue due scheduled backups + process queued jobs
*/15 * * * * cd /opt/codeaxis && docker compose exec -T web python manage.py process_pending_backups >> /var/log/codeaxis/backup_queue.log 2>&1
# every 15 min: Google Drive uploads (no-op when Drive is not configured/connected)
*/15 * * * * cd /opt/codeaxis && docker compose exec -T web python manage.py process_google_drive_uploads >> /var/log/codeaxis/backup_gdrive.log 2>&1
# daily 03:10 IST (21:40 UTC prev. day): verify stored files
40 21 * * * cd /opt/codeaxis && docker compose exec -T web python manage.py verify_backups --only-failed >> /var/log/codeaxis/backup_verify.log 2>&1
# weekly Mon 03:20 IST (Sun 21:50 UTC): health report (exit 1 when critical)
50 21 * * 0 cd /opt/codeaxis && docker compose exec -T web python manage.py check_backup_health >> /var/log/codeaxis/backup_health.log 2>&1
# daily 03:40 IST (22:10 UTC prev. day): sync destinations / stale flags
10 22 * * * cd /opt/codeaxis && docker compose exec -T web python manage.py synchronize_destinations >> /var/log/codeaxis/backup_sync.log 2>&1
# Sunday 04:30 IST (Sat 23:00 UTC): retention evaluation
0 23 * * 6 cd /opt/codeaxis && docker compose exec -T web python manage.py apply_retention >> /var/log/codeaxis/backup_retention.log 2>&1
```

⚠️ Every entry requires the stack to be running (`docker compose ps`). Alerting: append `|| curl -sS "$ALERT_WEBHOOK" -d "codeaxis backup job failed"` as documented in `backup_management/DEPLOYMENT.md` §7.

✅ **Verify:**

```bash
docker compose exec web python manage.py check_backup_health
# expect: healthy report, exit code 0

docker compose exec web python manage.py verify_backups --only-failed
docker compose exec web python manage.py backup_status --json | head -20
```

## 11.5 Volumes — where backups actually live

| Volume | Container path | Contents |
|---|---|---|
| `backup_data` | `/app/var/backups` | Phase-14 `.sql.gz` / `.tar.gz` artifacts |
| `backup_mgmt_data` | `/app/var/backup_management` (+ `tmp/`) | Backup & Recovery artifacts, manifests |

They survive `docker compose down`, image rebuilds and `git` updates. Inspect from the host:

```bash
docker volume ls | grep codeaxis
docker run --rm -v codeaxis_backup_data:/b busybox ls -l /b
```

⚠️ Artifacts contain the **entire database and private student files**. Volumes are only as safe as the droplet: keep §16 hardening and an **off-droplet copy** (SFTP destination and/or Google Drive, below).

## 11.6 Optional: backup encryption (recommended) 🔨

```bash
# On the HOST — key readable only by the container user (uid 10001), mode 0600
mkdir -p /opt/codeaxis/secrets
python3 -c "import secrets; print(secrets.token_hex(32))" > /opt/codeaxis/secrets/backup_encryption.key
chown 10001:10001 /opt/codeaxis/secrets/backup_encryption.key
chmod 600 /opt/codeaxis/secrets/backup_encryption.key
```

`.env`:

```dotenv
CODEAXIS_BACKUP_ENCRYPTION_ENABLED=true
CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE=/run/secrets/backup_encryption.key
CODEAXIS_BACKUP_ENCRYPTION_KEY_REFERENCE=primary
```

Mount it (add to **both** `web` and `scheduler` services in `docker-compose.yml`):

```yaml
    volumes:
      - media_data:/app/media
      - backup_data:/app/var/backups
      - backup_mgmt_data:/app/var/backup_management
      - ./secrets/backup_encryption.key:/run/secrets/backup_encryption.key:ro
```

⚠️ There is **no plaintext fallback**: with encryption enabled and the key missing, backups fail loudly and existing encrypted backups become unrestorable. **Back the key file up separately** (password manager / offline) — losing it means losing the backups. Accepted formats: 64-char hex, 44-char URL-safe base64, raw 32 bytes.

## 11.7 Optional: Google Drive second copy (existing feature) 📦🔨

Implemented in code; requires one-time manual Google Cloud setup (`backup_management/GOOGLE_DRIVE.md`):

1. Google Cloud Console → new project → enable **Google Drive API** → OAuth consent screen (External, add test users) → **Credentials → OAuth client ID (Web application)**.
2. Authorized redirect URI, character-for-character:
   `https://<YOUR_DOMAIN>/system/backups/gdrive/callback/`
3. `.env`:

```dotenv
GOOGLE_DRIVE_CLIENT_ID=<client-id>.apps.googleusercontent.com
GOOGLE_DRIVE_CLIENT_SECRET=<client-secret>
GOOGLE_DRIVE_REDIRECT_URI=https://<YOUR_DOMAIN>/system/backups/gdrive/callback/
```

4. `docker compose restart web scheduler`
5. Sign in as **Super Administrator** → `/system/backups/destinations/` → **Connect Google Drive** → consent → **Enable**.

Only backups completed **after** enabling are uploaded (no historical back-fill). Scope is least-privilege `drive.file`; tokens are Fernet-encrypted with `SECRET_KEY` and never displayed or logged. Without these variables the feature is simply inactive — backups are unaffected.

## 11.8 Restore drill (do this once before go-live, then periodically)

Documented and previously executed in `BACKUPS.md`:

```bash
# 1) Restore the database dump into a scratch database
docker compose exec db createdb restore_check
gunzip -c <path-to-codeaxis-database-*.sql.gz> \
  | docker compose exec -T db psql -d restore_check -v ON_ERROR_STOP=1

# 2) Compare row counts with the live database
docker compose exec db psql -tA -d restore_check \
  -c "SELECT (SELECT count(*) FROM accounts_user),(SELECT count(*) FROM certificates_certificate);"
docker compose exec db psql -tA -d <POSTGRES_DB> \
  -c "SELECT (SELECT count(*) FROM accounts_user),(SELECT count(*) FROM certificates_certificate);"
# expect: identical numbers

# 3) Extract a media backup into a scratch dir and compare file sets
docker compose exec web sh -c "mkdir -p /tmp/media-restore && tar -xzf /app/var/backups/<media-file>.tar.gz -C /tmp/media-restore && find /tmp/media-restore -type f | wc -l"
docker compose exec web sh -c "find /app/media -type f | wc -l"
# expect: same count (media may have grown since the backup — note the timestamps)

# 4) Clean up
docker compose exec db dropdb restore_check
docker compose exec web rm -rf /tmp/media-restore
```

Never pipe a Python `GzipFile` object into `psql` — always `gunzip -c` (as above).

---

# 12. Database migration & transferring local data to production

Goal: move your existing local data (PostgreSQL `codeaxis` + `media/` ~60 MB + optional backup artifacts) from `/home/codemate/Projects/certify` to the droplet.

## 12.1 Order of operations (important)

```text
1. Pre-flight on dev machine (tests pass)
2. Take a FRESH local backup (database + media)
3. Server: docker compose up -d db          (empty database)
4. Restore the dump into the empty database
5. Transfer media/ into the media volume
6. Server: docker compose up -d            (web, nginx, scheduler)
7. migrate → check → check --deploy → test
8. create_superadministrator (§13)
9. Point DNS / issue certificate / go live (§3, §9)
```

## 12.2 Step 1 — pre-flight on the development machine

```bash
cd /home/codemate/Projects/certify
source myenv/bin/activate
python manage.py makemigrations --check   # No changes detected
python manage.py check                    # no issues
python manage.py test                     # OK
```

## 12.3 Step 2 — fresh local backups

**Option A (recommended, uses the project's own tooling) 📦:**

```bash
cd /home/codemate/Projects/certify
python manage.py backup_database     # -> var/backups/codeaxis-database-<timestamp>.sql.gz
python manage.py backup_media        # -> var/backups/codeaxis-media-<timestamp>.tar.gz
python manage.py backup_status       # confirm both succeeded
```

**Option B (plain `pg_dump`, matches local PostgreSQL 18.6):**

```bash
pg_dump -Fc -h localhost -U codeaxis -d codeaxis \
  -f /tmp/codeaxis-$(date +%Y%m%d-%H%M%S).dump
```

## 12.4 Step 3 — ship files to the server

```bash
# Database dump
scp /tmp/codeaxis-YYYYmmdd-HHMMSS.dump root@<DROPLET_IP>:/tmp/
# or, if you used Option A:
scp /home/codemate/Projects/certify/var/backups/codeaxis-database-*.sql.gz root@<DROPLET_IP>:/tmp/

# Media (tar stream — no intermediate archive, preserves paths)
tar -C /home/codemate/Projects/certify/media -cf - . \
  | ssh root@<DROPLET_IP> "mkdir -p /tmp/media-incoming && tar -C /tmp/media-incoming -xf -"
```

## 12.5 Step 4 — restore the database into the empty production DB

```bash
ssh root@<DROPLET_IP>
cd /opt/codeaxis
docker compose up -d db
docker compose ps db          # expect: running (healthy)
```

**Custom-format dump (`.dump`):**

```bash
docker compose exec -T db pg_restore \
  -U <POSTGRES_USER> -d <POSTGRES_DB> \
  --no-owner --no-privileges --exit-on-error \
  < /tmp/codeaxis-YYYYmmdd-HHMMSS.dump
```

**Plain gzip SQL (from `backup_database`):**

```bash
gunzip -c /tmp/codeaxis-database-YYYYmmdd-HHMMSS-ffffff.sql.gz \
  | docker compose exec -T db psql -U <POSTGRES_USER> -d <POSTGRES_DB> -v ON_ERROR_STOP=1
```

✅ **Verify:**

```bash
docker compose exec db psql -U <POSTGRES_USER> -d <POSTGRES_DB> -tA \
  -c "SELECT count(*) FROM accounts_user;"
docker compose exec db psql -U <POSTGRES_USER> -d <POSTGRES_DB> -tA \
  -c "SELECT count(*) FROM certificates_certificate;"
# expect: the same counts as locally:
psql -tA -d codeaxis -c "SELECT count(*) FROM accounts_user;"
```

## 12.6 Step 5 — move media into the volume

```bash
cd /opt/codeaxis
docker compose up -d web      # start web so the container exists (collectstatic runs)

# Extract as the container user (files end up owned by uid 10001 = codeaxis)
docker compose exec -T web sh -c "mkdir -p /app/media && tar -C /app/media -xf -" \
  < <(tar -C /tmp/media-incoming -cf - .)

# Ownership safety net (runs as root inside the container)
docker compose exec -u root web chown -R codeaxis:codeaxis /app/media
```

Alternative using `docker compose cp` (writes as root, so follow with the `chown` line):

```bash
docker compose cp /tmp/media-incoming/. web:/app/media/
docker compose exec -u root web chown -R codeaxis:codeaxis /app/media
rm -rf /tmp/media-incoming
```

✅ **Verify:**

```bash
docker compose exec web sh -c "find /app/media -type f | wc -l"
find /home/codemate/Projects/certify/media -type f | wc -l
# expect: identical counts
docker compose exec web sh -c "ls -la /app/media"
# expect: owner codeaxis (10001), directories drwxr-xr-x
```

## 12.7 Step 6–7 — start everything and re-check

```bash
cd /opt/codeaxis
docker compose up -d
docker compose exec web python manage.py migrate
docker compose exec web python manage.py makemigrations --check --dry-run   # No changes detected
docker compose exec web python manage.py check                             # no issues
docker compose exec web python manage.py check --deploy                     # only accepted warnings
```

## 12.8 Optional — bring existing backup artifacts along

They are not required (the app works without them), but they preserve history:

```bash
# Phase-14 artifacts -> backup_data volume
tar -C /home/codemate/Projects/certify/var/backups -cf - . \
  | docker compose exec -T web sh -c "mkdir -p /app/var/backups && tar -C /app/var/backups -xf -"

# Backup & Recovery manifests/artifacts -> backup_mgmt_data volume
tar -C /home/codemate/Projects/certify/var/backup_management -cf - . \
  | docker compose exec -T web sh -c "mkdir -p /app/var/backup_management && tar -C /app/var/backup_management -xf -"
```

Then run `docker compose exec web python manage.py backup_status` — records read from the database should line up with the files now present.

---

# 13. Initial Super Administrator & deployment verification

## 13.1 Create the first Super Administrator 📦

The project provides a dedicated interactive command (no hard-coded passwords anywhere):

```bash
cd /opt/codeaxis
docker compose exec web python manage.py create_superadministrator
```

It prompts for Username, Email, First/Last name and Password **twice** (hidden input, validated against Django's password validators), then sets `role=SUPER_ADMINISTRATOR`, `account_status=ACTIVE`, `must_change_password=False`.

- It refuses to run if a Super Administrator already exists (further super admins are created from the team management UI).
- ⚠️ Do **not** use plain `createsuperuser`: it would not set the CodeAxis `role`/`account_status` fields the authorization layer expects.
- ⚠️ Never pass a password on the command line (it would land in shell history / `ps`).

✅ **Verify:**

```bash
docker compose exec web python manage.py shell -c "
from accounts.models import User
u = User.objects.filter(role=User.Role.SUPER_ADMINISTRATOR).first()
print(u.username, u.email, u.role, u.account_status)
"
# expect: <your-username> <your-email> SUPER_ADMINISTRATOR ACTIVE
```

Then log in at `https://<YOUR_DOMAIN>/accounts/login/` — you should land on the Super Administrator dashboard.

## 13.2 Deployment verification checklist

Run everything in order; each row states the expected outcome.

### A. Infrastructure

| # | Command | Expected |
|---|---|---|
| 1 | `docker compose ps` | `db` healthy, `web` healthy, `nginx` running, `scheduler` running; all `Up` |
| 2 | `docker compose logs web --tail 20` | Gunicorn booting, no tracebacks |
| 3 | `docker compose logs scheduler --tail 20` | scheduler waiting for next `02:00 Asia/Kolkata` run |
| 4 | `curl -sI https://<YOUR_DOMAIN>/` | `HTTP/2 200` |
| 5 | `curl -sI http://<YOUR_DOMAIN>/` | `301` → `https://` |
| 6 | `echo \| openssl s_client -connect <YOUR_DOMAIN>:443 -servername <YOUR_DOMAIN> \| openssl x509 -noout -issuer -enddate` | issuer `Let's Encrypt`, notAfter ≈ +90 days |

### B. Django

| # | Command | Expected |
|---|---|---|
| 7 | `docker compose exec web python manage.py check` | `System check identified no issues (0 silenced).` |
| 8 | `docker compose exec web python manage.py check --deploy` | only the accepted HSTS/SSL warnings |
| 9 | `docker compose exec web python manage.py makemigrations --check --dry-run` | `No changes detected` |
| 10 | `docker compose exec web python manage.py showmigrations \| grep "\[ \]"` | no output (nothing unapplied) |
| 11 | `docker compose exec web python manage.py test` | `OK` (0 failures) |

### C. Data

| # | Check | Expected |
|---|---|---|
| 12 | user/certificate row counts vs local (§12.5) | identical |
| 13 | media file count vs local (§12.6) | identical |
| 14 | `GET /media/...` without login (§7.4) | not served |

### D. Application flows (browser)

1. **Login** as Super Administrator → role dashboard renders, navigation matches the role.
2. **Register a student** at the public site → administrator activation → enrollment happy path.
3. **Upload a payment proof** (≤ 5 MB) → verify the file downloads **only** through its authenticated endpoint.
4. **Generate a certificate** → QR/verification link resolves over **https** (`SITE_BASE_URL`).
5. **Create a team account** → OTP email arrives → sign-in blocked until `/accounts/verify-email/` succeeds (§10.3).
6. **Role enforcement spot-check** (from `DEPLOYMENT_CHECKLIST.md` §9): non-reviewer roles get **403** on payment verification / project review / exam assignment / certificate generation; reporting role only reaches `/reports/`; student endpoints 404/403 on foreign IDs.
7. **Backups:** `docker compose exec web python manage.py backup_status` → today's success; as Super Admin open `https://<YOUR_DOMAIN>/system/backups/status/` and `https://<YOUR_DOMAIN>/system/health/`.
8. **Audit:** login and a sensitive action appear in `/audit/` (role-scoped).

### E. Operational

| # | Command | Expected |
|---|---|---|
| 15 | `docker compose exec web python manage.py run_backup_scheduler --dry-run` | next run `02:00 +05:30` / `20:30 UTC` |
| 16 | `docker compose exec web python manage.py backup_database && docker compose exec web python manage.py backup_media` | exit 0; both show in `backup_status` |
| 17 | `docker compose exec web python manage.py verify_backup --record <ID>` | `Backup OK` |
| 18 | `docker compose exec web pg_dump --version` | `pg_dump (PostgreSQL) 18.x` |
| 19 | `crontab -l` | renewal + backup entries present (§9.3, §11.4) |
| 20 | `ufw status` | only OpenSSH/80/443 |

🎉 When every row passes, the deployment is complete. Update your own notes/`IMPLEMENTATION_STATUS.md` only if you deliberately choose to (this guide changes no project files).

---

# 14. Logs, monitoring, restart policies and troubleshooting

## 14.1 Restart policies 🔨

Every service sets `restart: unless-stopped` → containers come back after crashes, daemon restarts and host reboots. Verify:

```bash
docker inspect -f '{{.Name}} {{.HostConfig.RestartPolicy.Name}}' $(docker compose ps -q)
# expect: ... unless-stopped for each container
```

## 14.2 Logs

```bash
docker compose ps                       # status table
docker compose logs -f --tail 100 web    # follow Gunicorn/Django
docker compose logs --tail 50 db        # PostgreSQL
docker compose logs --tail 50 scheduler # backup scheduler
docker compose logs --tail 50 nginx     # access/errors from Nginx

# Rotate: compose already caps logs at 10 MB × 5 files per service (docker-compose.yml)
docker stats --no-stream                 # CPU/RAM snapshot
```

Django logs to **stdout only** (console handler, `DJANGO_LOG_LEVEL=INFO`) — exactly where `docker compose logs` reads. Error text is scrubbed before it reaches logs/records (`core.audit`, backup records), so secrets do not appear.

Application log destinations on the host (cron jobs): `/var/log/codeaxis/*.log` (§9.3, §11.4).

## 14.3 Monitoring

| Tool | Where | Notes |
|---|---|---|
| Compose health | `docker compose ps` | `db` and `web` have healthchecks (§4.2) |
| System Health Center 📦 | `https://<YOUR_DOMAIN>/system/health/` | Super Admin: database, email, storage, backups, scheduled jobs, performance, background tasks, security, alerts, diagnostics |
| Backup status 📦 | `https://<YOUR_DOMAIN>/system/backups/status/` | JSON, no secrets |
| Backup dashboard 📦 | `https://<YOUR_DOMAIN>/system/backups/` | health, fleet, transfers, alerts, storage |
| CLI health 📦 | `docker compose exec web python manage.py check_backup_health` | exit 1 when critical |
| Host checks 📦 | `docker compose exec web python manage.py run_health_checks` | runs all health checks |
| External uptime | any monitor on `https://<YOUR_DOMAIN>/` | home page is public (200) |
| Disk | `df -h /` | backups stop below 10 % free (`CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD`) |

## 14.4 Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `ImproperlyConfigured: Production environment validation failed: - DJANGO_...` | missing/typo'd variable in `.env` | message names the variable; fix `.env`, `docker compose up -d --force-recreate web` |
| Container exits immediately, logs show `DJANGO_SECRET_KEY must be set...` | empty/weak/placeholder key | `openssl rand -hex 32`, update `.env` |
| `502 Bad Gateway` | web container down / Gunicorn crashed | `docker compose ps`, `docker compose logs web`, restart `web` |
| Infinite `301` redirect loop | Nginx missing `X-Forwarded-Proto` | ensure `proxy_set_header X-Forwarded-Proto $scheme;` (§8.3), reload |
| `400 Bad Request` on login/POST | `DJANGO_CSRF_TRUSTED_ORIGINS` wrong or missing `https://` | fix `.env`, recreate `web` |
| `DisallowedHost` error page | `DJANGO_ALLOWED_HOSTS` missing your domain | add hostname (no scheme), recreate `web` |
| Static 404 / `ValueError: Missing staticfiles manifest entry` | `collectstatic` not run or stale manifest | `docker compose exec web python manage.py collectstatic --noinput`, then reload |
| `/media/...` 404 | **Expected** — media is private | use the authenticated endpoints; never add a `/media/` Nginx location |
| `password authentication failed for user "codeaxis"` | password changed in `.env` after volume init | `ALTER USER` (§5.1) or keep old password in `.env` |
| `pg_dump: server version: 18; pg_dump version: 17; aborting...` | client older than server | use the image built from `Dockerfile` (installs `postgresql-client-18`); never run backups with an older host client |
| Backups stay `QUEUED` | cron not running / stack down | `crontab -l`, run `docker compose exec web python manage.py process_pending_backups` manually, check `/var/log/codeaxis/backup_queue.log` |
| `check_disk_space` failure / low storage | disk ≥ 90 % full | `docker system prune` (careful), rotate logs, run `apply_retention`, expand volume |
| Encryption errors on backup | key file missing/mode wrong/owner wrong | key must exist, mode `0600`, owner uid `10001` (§11.6) |
| Google Drive uploads pending | env not set / not connected / not enabled / cron missing | `backup_management/GOOGLE_DRIVE.md` troubleshooting table |
| Email `FAILED` in Email deliveries | App Password/2FA/sender mismatch | §10.3 |
| Nginx crash-loop after editing conf | typo, or HTTPS conf before certificates exist | `docker compose exec nginx nginx -t` shows the exact line; revert to stage-1 conf (§8.2) until certs exist |
| `certbot: ... connection refused` during issuance | DNS not pointing here, or port 80 blocked | `dig +short <YOUR_DOMAIN>` = droplet IP; `ufw status`; `curl http://<YOUR_DOMAIN>/.well-known/acme-challenge/test` |
| Login lockout surprises | IP seen as proxy | expected behind Nginx: `REMOTE_ADDR` is the proxy; `X-Forwarded-For` is honoured via `forwarded_allow_ips` (§4.2) |
| `docker: permission denied ... /var/run/docker.sock` | user not in `docker` group | `usermod -aG docker $USER` + re-login, or run as root |

**General recovery loop:**

```bash
docker compose ps
docker compose logs --tail 100 <service>
docker compose restart <service>
docker compose exec web python manage.py check
```

---

# 15. Updating the application through Git and Docker

## 15.1 Principles

- Code is updated with `git pull`; images are rebuilt; containers are recreated.
- **Data lives in volumes** — rebuilds and `down` never touch it.
- **Back up first, every time** (database + media).
- **Migrations run explicitly** after a pull, before you confirm the release.
- Never `git reset --hard` over uncommitted local server changes; never delete/re-apply migrations that were already applied.

## 15.2 Standard update procedure

On the **development machine** (make sure the branch you want is pushed and checks pass):

```bash
cd /home/codemate/Projects/certify
git status
git log --oneline -3
python manage.py makemigrations --check && python manage.py check && python manage.py test
git push origin <branch>
```

On the **server**:

```bash
ssh root@<DROPLET_IP>
cd /opt/codeaxis

# 1) Pre-update safety backup
docker compose exec web python manage.py backup_database
docker compose exec web python manage.py backup_media
docker compose exec web python manage.py backup_status      # both green?

# 2) Fetch the new code (code lives in /opt/codeaxis — see §15.3)
git fetch --tags && git status
git pull --ff-only origin <branch>        # or: git checkout <tag>

# 3) Rebuild the image with the new code
docker compose build web

# 4) Recreate containers (web + scheduler share the image)
docker compose up -d --force-recreate web scheduler

# 5) Apply any new migrations (no-op when none exist)
docker compose exec web python manage.py migrate
docker compose exec web python manage.py makemigrations --check --dry-run   # No changes detected

# 6) Verify
docker compose exec web python manage.py check
docker compose exec web python manage.py test
docker compose ps
curl -sI https://<YOUR_DOMAIN>/ | head -1        # HTTP/2 200
docker compose logs --tail 50 web
```

`collectstatic` runs automatically in the `web` start command, so static always matches the new code.

✅ **Verify:** login works, one core flow works (e.g. student list / certificate page), `docker compose ps` all Up, no errors in `docker compose logs web`.

## 15.3 Where the code lives (choose one approach)

**Approach A — Git checkout at `/opt/codeaxis` (recommended):**

```bash
# One-time: clone your repository (media/staticfiles/.env are NOT in git)
cd /opt && rm -rf codeaxis && git clone https://github.com/<your-org>/codeAxis.git codeaxis
cd codeaxis
# then create .env, deploy/, docker-compose.yml as in §4–§6 (they are untracked until you commit them)
```

⚠️ After a clone you must recreate the deployment files (`.env`, `docker-compose.yml`, `Dockerfile`, `deploy/*`) — they are not in the repository. Keep a private copy (e.g. an encrypted archive or a private ops repo) so a fresh server can be rebuilt.

**Approach B — `scp`/`rsync` the working tree** (if you prefer not to clone): sync only code directories, never `.env`, `media/`, `var/`, `myenv/`, `staticfiles/`:

```bash
rsync -av --delete \
  --exclude '.env' --exclude 'media/' --exclude 'var/' \
  --exclude 'myenv/' --exclude 'staticfiles/' --exclude '.git/' \
  /home/codemate/Projects/certify/ root@<DROPLET_IP>:/opt/codeaxis/
```

⚠️ `--delete` removes files deleted locally — run the pre-update backup first, and never point it at `.env` or `media/`.

## 15.4 Deploying new environment variables

```bash
# 1. Edit /opt/codeaxis/.env on the server (keep chmod 600)
# 2. Recreate every service that reads it:
docker compose up -d --force-recreate web scheduler
docker compose ps
```

Changing `.env` does **not** require an image rebuild (secrets are injected at runtime), but **does** require container recreation.

---

# 16. Rollback, recovery, security hardening and maintenance

## 16.1 Roll back a bad release (code)

```bash
ssh root@<DROPLET_IP>
cd /opt/codeaxis

git log --oneline -10              # find the last good commit/tag
git checkout <last-good-tag>       # or: git checkout <commit-sha>

docker compose build web
docker compose up -d --force-recreate web scheduler

# If the bad release already applied migrations, do NOT reset them:
# roll FORWARD with a corrective migration instead (project rule:
# never delete/reset migrations after they have been applied).
docker compose exec web python manage.py migrate
docker compose exec web python manage.py check && docker compose exec web python manage.py test
```

## 16.2 Roll back data (database & media)

**Stop writes first** when doing in-place disaster recovery:

```bash
docker compose stop web scheduler      # keep db running
```

**Database** (from a verified artifact):

```bash
# Snapshot current state BEFORE overwriting it
docker compose exec db pg_dump -U <POSTGRES_USER> -d <POSTGRES_DB> -Fc \
  -f /tmp/pre-restore-$(date +%s).dump
docker compose exec db mv /tmp/pre-restore-*.dump /var/lib/postgresql/data/ 2>/dev/null || true

# Restore the chosen backup into a scratch DB first (preferred - §11.8),
# or directly into production only when you accept the overwrite:
gunzip -c /app/var/backups/codeaxis-database-YYYYmmdd-HHMMSS-ffffff.sql.gz \
  | docker compose exec -T db psql -U <POSTGRES_USER> -d <POSTGRES_DB> -v ON_ERROR_STOP=1

docker compose exec web python manage.py migrate     # if the dump is older than the code
```

**Media:**

```bash
docker compose exec web sh -c "mkdir -p /tmp/media-restore && tar -xzf /app/var/backups/codeaxis-media-YYYYmmdd-HHMMSS-ffffff.tar.gz -C /tmp/media-restore"
docker compose exec -u root web rsync -a --delete /tmp/media-restore/media/ /app/media/
docker compose exec -u root web chown -R codeaxis:codeaxis /app/media
docker compose exec web rm -rf /tmp/media-restore
```

**Bring the app back:**

```bash
docker compose up -d
docker compose exec web python manage.py backup_status   # last success must postdate the incident
```

## 16.3 Never do this in production

| Command / action | Why |
|---|---|
| `docker compose down -v` | **Deletes all volumes** (database, media, backups, certs) |
| `docker volume rm codeaxis_*` | same data loss |
| `dropdb` / `DROP TABLE` / manual SQL outside migrations | violates the project's data rules |
| Editing or re-creating applied migrations | breaks every environment already migrated |
| Committing `.env`, printing secrets, hard-coding passwords | secret exposure |
| Publishing port `5432` or mounting `/var/run/docker.sock` into `web` | remote code execution / database exposure |
| Serving `/media/` from Nginx | exposes payment proofs, submissions, documents |
| Running tests with production data as fixtures | fake production data is forbidden |
| `git reset --hard` on the server without a backup | unrecoverable local changes |

## 16.4 Security hardening checklist 🔨

- [ ] SSH key-only auth, `PasswordAuthentication no`, root key login only (§3.4)
- [ ] UFW + DigitalOcean Cloud Firewall: only 22/80/443 inbound (§3.2–3.3)
- [ ] `fail2ban` installed and enabled: `apt-get install -y fail2ban && systemctl enable --now fail2ban`
- [ ] Unattended security updates: `apt-get install -y unattended-upgrades && dpkg-reconfigure -y unattended-upgrades`
- [ ] `chmod 600 /opt/codeaxis/.env`; never `cat` it into logs
- [ ] `DEBUG=false`, strong `DJANGO_SECRET_KEY`, no `*` in hosts (validated at boot)
- [ ] HTTPS-only cookies + HSTS + SSL redirect (production defaults)
- [ ] PostgreSQL not reachable from the internet (no published port)
- [ ] Backups encrypted (§11.6) **and** copied off-droplet (SFTP and/or Google Drive)
- [ ] Encryption key backed up **outside** the droplet
- [ ] Containers run as non-root (`USER codeaxis` in the Dockerfile)
- [ ] Log rotation enabled (compose `max-size`/`max-file`) — logs contain no secrets
- [ ] Login lockout enabled (defaults 5 / 20 / 15)
- [ ] Private media never publicly served; verify with `curl` (§7.4)
- [ ] Server time sync (`timedatectl`) — backup schedules depend on it
- [ ] DigitalOcean **Snapshots/Backups** enabled for the droplet (infrastructure-level safety net)

## 16.5 Ongoing maintenance schedule

| Cadence | Task | Command / place |
|---|---|---|
| Every deploy | Pre-update backup, checks, tests | §15.2 |
| Daily (automated) | Phase-14 backups 02:00 IST, queue processing, ACME renewal | compose `scheduler` + cron (§9.3, §11.4) |
| Daily (manual glance) | `docker compose ps`, disk space, backup status | `df -h /`, `backup_status` |
| Weekly | `check_backup_health`, review `/system/health/`, cert expiry | `docker compose exec web python manage.py check_backup_health` |
| Weekly | Apply OS updates, restart if kernel updated | `apt-get update && apt-get upgrade`, then `docker compose restart` |
| Monthly | Restore drill on a scratch DB (§11.8), verify `verify_backup` | `BACKUPS.md` |
| Monthly | Review `docker system df`, prune dangling images only | `docker image prune` (never `docker system prune --volumes`) |
| Quarterly | Dependency/security review on a branch, full test suite, DR rehearsal | `pip index versions` / open a PR; run `manage.py test` |
| As needed | Rotate SMTP App Password, backup upload token, Drive credentials | update `.env`, recreate containers |

## 16.6 Disaster recovery summary

| Loss | Recovery |
|---|---|
| One bad deploy | §16.1 code rollback |
| Corrupted DB rows | restore a `backup_database` artifact (§16.2) into scratch DB, diff, then restore |
| Lost `media/` | restore latest `backup_media` artifact (§16.2) |
| Whole droplet | New droplet → §2–§6 scaffolding → restore DB dump + media from **off-droplet** copy → `migrate` → point DNS |
| Lost Let's Encrypt certs | re-issue: `docker compose run --rm certbot certonly --webroot ...` (§9.1) |
| Lost backup encryption key | **Encrypted backups are unrecoverable** — this is why the key is backed up separately (§11.6) |

---

# Appendix A — Full production `.env` template

Create `/opt/codeaxis/.env` (then `chmod 600`). **Every value below is a placeholder — replace all of them.** Based on `.env.example`; grouped exactly like the project's template.

```dotenv
# ===========================================================================
# CodeAxis PRODUCTION environment  —  see production_deploy_guide.md §6
# chmod 600 .env   |   NEVER commit, never print, never share
# ===========================================================================

# --- Django ----------------------------------------------------------------
DJANGO_SETTINGS_MODULE=config.settings.production
DJANGO_SECRET_KEY=<openssl-rand-hex-32-output>
DJANGO_DEBUG=false
DJANGO_ALLOWED_HOSTS=<YOUR_DOMAIN>,www.<YOUR_DOMAIN>
DJANGO_CSRF_TRUSTED_ORIGINS=https://<YOUR_DOMAIN>,https://www.<YOUR_DOMAIN>

# --- PostgreSQL (Docker service name = db; never localhost inside compose) --
POSTGRES_DB=codeaxis
POSTGRES_USER=codeaxis
POSTGRES_PASSWORD=<openssl-rand-hex-24-output>
POSTGRES_HOST=db
POSTGRES_PORT=5432
POSTGRES_CONN_MAX_AGE=60

# --- Email (production forces SMTP; required by env validation) -------------
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_HOST_USER=<your-account@example.com>
EMAIL_HOST_PASSWORD=<google-app-password-16-chars>
EMAIL_USE_TLS=true
EMAIL_TIMEOUT=10
DEFAULT_FROM_EMAIL=CodeAxis <no-reply@<YOUR_DOMAIN>>

# --- Timezone --------------------------------------------------------------
DJANGO_TIME_ZONE=Asia/Kolkata
TZ=Asia/Kolkata

# --- Public site base (certificate QR + verification links) ---------------
SITE_BASE_URL=https://<YOUR_DOMAIN>

# --- Production security hardening ----------------------------------------
DJANGO_SECURE_SSL_REDIRECT=true
DJANGO_SECURE_HSTS_SECONDS=31536000
DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS=true
DJANGO_SECURE_HSTS_PRELOAD=false
DJANGO_TRUST_X_FORWARDED_PROTO=true
DJANGO_SESSION_COOKIE_AGE=43200
DJANGO_LOG_LEVEL=INFO

# --- Login brute-force protection -----------------------------------------
LOGIN_MAX_ATTEMPTS=5
LOGIN_MAX_IP_ATTEMPTS=20
LOGIN_LOCKOUT_WINDOW_MINUTES=15

# --- Payments (optional copy/QR shown to students) ------------------------
# PAYMENT_INSTRUCTIONS=Pay the final amount using the QR code below, then upload your proof.
PAYMENT_QR_IMAGE_URL=/static/payments/upi-qr.png

# --- Phase 14 backups (BACKUPS.md) ----------------------------------------
BACKUP_ENABLED=true
BACKUP_STAGING_DIR=/app/var/backups
BACKUP_UPLOAD_URL=
BACKUP_UPLOAD_TOKEN=
BACKUP_ALLOW_INSECURE_UPLOAD=false
BACKUP_DELETE_AFTER_UPLOAD=true
BACKUP_DB_RETENTION_DAYS=14
BACKUP_MEDIA_RETENTION_DAYS=30
BACKUP_TIMEOUT_SECONDS=3600
BACKUP_SCHEDULE_TIME=02:00
BACKUP_TIMEZONE=Asia/Kolkata

# --- Backup & Recovery Manager (backup_management/DEPLOYMENT.md) ----------
CODEAXIS_BACKUP_ENABLED=true
CODEAXIS_BACKUP_STORAGE_PATH=/app/var/backup_management
CODEAXIS_BACKUP_TEMP_PATH=/app/var/backup_management/tmp
CODEAXIS_BACKUP_TIMEZONE=Asia/Kolkata
CODEAXIS_BACKUP_ENCRYPTION_ENABLED=false
# CODEAXIS_BACKUP_ENCRYPTION_KEY_FILE=/run/secrets/backup_encryption.key
# CODEAXIS_BACKUP_ENCRYPTION_KEY_REFERENCE=primary
CODEAXIS_BACKUP_SFTP_ENABLED=true
CODEAXIS_BACKUP_AGENT_INTERVAL=300
CODEAXIS_BACKUP_DEVICE_HEARTBEAT_TIMEOUT=900
CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD=10
CODEAXIS_BACKUP_PROCESS_TIMEOUT=3600
CODEAXIS_BACKUP_MAX_RETRIES=5
CODEAXIS_BACKUP_SCHEDULE_DAILY_TIME=02:00
CODEAXIS_BACKUP_SCHEDULE_WEEKLY_DAY=0
CODEAXIS_BACKUP_SCHEDULE_MONTHLY_DAY=1

# --- Google Drive second destination (optional) ----------------------------
# GOOGLE_DRIVE_CLIENT_ID=<client-id>.apps.googleusercontent.com
# GOOGLE_DRIVE_CLIENT_SECRET=<client-secret>
# GOOGLE_DRIVE_REDIRECT_URI=https://<YOUR_DOMAIN>/system/backups/gdrive/callback/
# GOOGLE_DRIVE_UPLOAD_CHUNK_BYTES=8388608

# --- AI tools (defaults use the built-in rules engine) --------------------
AI_PROVIDER=none
AI_API_KEY=
AI_MODEL=
```

---

# Appendix B — Command cheat sheet

All commands run from `/opt/codeaxis` on the server unless noted.

```bash
# ---- Stack lifecycle -------------------------------------------------------
docker compose up -d                 # start everything
docker compose ps                    # status + health
docker compose down                  # stop (KEEPS volumes)
docker compose build web             # rebuild image after git pull
docker compose up -d --force-recreate web scheduler   # apply .env/code changes
docker compose restart nginx         # reload-only changes
docker compose logs -f --tail 100 web

# ---- Django (inside the web container) ------------------------------------
docker compose exec web python manage.py check
docker compose exec web python manage.py check --deploy
docker compose exec web python manage.py migrate
docker compose exec web python manage.py showmigrations
docker compose exec web python manage.py makemigrations --check --dry-run
docker compose exec web python manage.py test
docker compose exec web python manage.py collectstatic --noinput
docker compose exec web python manage.py createsuperuser   # NOT recommended - use create_superadministrator
docker compose exec web python manage.py create_superadministrator
docker compose exec web python manage.py shell

# ---- Backups ---------------------------------------------------------------
docker compose exec web python manage.py backup_database
docker compose exec web python manage.py backup_media
docker compose exec web python manage.py backup_status [--json]
docker compose exec web python manage.py verify_backup --record <ID>
docker compose exec web python manage.py run_backup_scheduler --dry-run|--once
docker compose exec web python manage.py process_pending_backups
docker compose exec web python manage.py check_backup_health
docker compose exec web python manage.py run_health_checks

# ---- TLS -------------------------------------------------------------------
docker compose run --rm certbot certonly --webroot -w /var/www/acme -d <YOUR_DOMAIN> -d www.<YOUR_DOMAIN> --email <you@example.com> --agree-tos --non-interactive
docker compose run --rm certbot certificates
docker compose run --rm certbot renew --webroot -w /var/www/acme --dry-run
docker compose exec nginx nginx -t && docker compose exec nginx nginx -s reload

# ---- Database shell --------------------------------------------------------
docker compose exec db psql -U <POSTGRES_USER> -d <POSTGRES_DB>

# ---- From the development machine -----------------------------------------
ssh root@<DROPLET_IP>
scp /tmp/dump.dump root@<DROPLET_IP>:/tmp/
rsync -avz media/ root@<DROPLET_IP>:/tmp/media-incoming/    # see §12.4 for the tar method
```

---

# Appendix C — End-to-end verification checklist

Print this and tick every box before announcing the site as live:

**Infrastructure**
- [ ] `docker compose ps` — db (healthy), web (healthy), nginx, scheduler all Up
- [ ] `restart: unless-stopped` on every service; survives a host reboot
- [ ] UFW active: OpenSSH, 80, 443 only; DO firewall attached
- [ ] SSH password auth disabled; key login works

**DNS & TLS**
- [ ] `dig +short A <YOUR_DOMAIN>` and `www` → `<DROPLET_IP>`
- [ ] `https://<YOUR_DOMAIN>/` → 200; `http://` → 301 to https
- [ ] Certificate issuer Let's Encrypt, ~90-day expiry, renewal cron installed and `--dry-run` passes

**Django**
- [ ] `check`, `check --deploy`, `makemigrations --check --dry-run`, `showmigrations` (no unapplied), `test` all pass
- [ ] `DEBUG=False`, allowed hosts/CSRF origins correct, `SITE_BASE_URL=https://...`
- [ ] Static served (`/static/css/app.css` 200); `/media/...` not publicly served

**Data**
- [ ] Row counts match local (users, certificates, …)
- [ ] Media file count matches local; files owned by uid 10001
- [ ] Pre-transfer backups stored and `verify_backup` OK

**Accounts & flows**
- [ ] Super Administrator created via `create_superadministrator`; login works
- [ ] Student registration → activation → enrollment path works
- [ ] Payment proof upload/download only through its protected endpoint
- [ ] Certificate QR verification resolves over https
- [ ] OTP email delivered; team sign-in blocked until verified; Email deliveries shows SENT

**Backups & ops**
- [ ] `run_backup_scheduler --dry-run` shows 02:00 Asia/Kolkata (20:30 UTC)
- [ ] Manual `backup_database` + `backup_media` succeed; `backup_status` green; `verify_backup` OK
- [ ] Backup cron entries installed (`crontab -l`); logs in `/var/log/codeaxis/`
- [ ] `/system/health/` and `/system/backups/status/` reachable as Super Administrator
- [ ] Encryption key (if enabled) backed up off-droplet with mode 0600, owner 10001

---

# Appendix D — Related project documentation

| Need | Read |
|---|---|
| Functional source of truth | `CODEAXIS_MASTER_SPEC.md` |
| Progress / what exists | `IMPLEMENTATION_STATUS.md`, `README.md` |
| Bare-metal deployment checklist (mirrors this guide's checks) | `DEPLOYMENT_CHECKLIST.md` |
| Phase-14 backups: schedule, env table, restore, failure recovery | `BACKUPS.md` |
| Backup & Recovery Manager: env, encryption, cron, monitoring | `backup_management/DEPLOYMENT.md` |
| Google Drive OAuth setup (beginner steps) | `backup_management/GOOGLE_DRIVE.md` |
| Restore drills / retention gate / security / SFTP agent | `backup_management/RESTORATION.md`, `RETENTION_POLICY.md`, `SECURITY.md`, `UBUNTU_AGENT_SETUP.md` |
| Super-admin backup recovery manual | `docs/BACKUP_RECOVERY_SUPER_ADMIN_MANUAL.md` |
| ER diagram & data flows | `docs/entity-relationship-and-data-flow.md` |
| End-to-end test checklist | `TESTING_CHECKLIST.md` |
| Env variable reference | `.env.example` |

---

*This document describes the CodeAxis repository as it exists today (Django 6.1.2, PostgreSQL 18, WhiteNoise, Gunicorn, Phase-14 and Backup & Recovery backup systems). Deployment scaffolding marked 🔨 — `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `deploy/gunicorn.conf.py`, `deploy/nginx.conf`, production `.env`, cron entries and firewall rules — is created manually by the operator and does not modify any application code, settings, models, URLs or dependencies.*
