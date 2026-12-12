# CodeAxis

**Tagline:** \*Learn \*Build \*Grow

CodeAxis is an internship, project assessment, examination, payment and
certification management platform built with Django and PostgreSQL.

This repository is developed phase-by-phase. The functional source of truth is
`CODEAXIS_MASTER_SPEC.md`. Phase instructions live in `PHASE_PROMPTS.md`.
Progress is tracked in `IMPLEMENTATION_STATUS.md`.

---

## 1. Technology stack

| Layer | Choice |
|---|---|
| Language | Python 3.14 |
| Backend | Django 6.1 (LTS-line, supports Python 3.12-3.14) |
| ORM | Django ORM |
| Database | PostgreSQL 18 (only database: dev, test, production) |
| Frontend | HTML5, Bootstrap 5, JavaScript, Django Template Language |
| Certificate rendering | ReportLab, pypdf, PyMuPDF (300-DPI JPG output) |
| Certificate images | Pillow |
| QR codes | qrcode[pil] |
| Email | Django email backend (console in dev, SMTP-ready for production) |
| Env config | django-environ (all secrets from environment variables) |
| Static files | WhiteNoise |
| Production server | Gunicorn |

---

## 2. Setup instructions

### Prerequisites

- Python 3.14 (project virtual environment `myenv` already exists - do not
  create another one)
- PostgreSQL 18 server running locally (or a reachable instance)
- `pg_dump` / `pg_restore` client tools (used by the Phase 14 backup workflow)

### First-time setup

```bash
# 1. Activate the existing virtual environment
source myenv/bin/activate

# 2. Install pinned dependencies
pip install -r requirements.txt

# 3. Create your local environment file
cp .env.example .env
#    then edit .env: set DJANGO_SECRET_KEY and POSTGRES_* values

# 4. Create the PostgreSQL role and database (once)
sudo -u postgres psql -c "CREATE ROLE codeaxis LOGIN PASSWORD '<password>';"
sudo -u postgres psql -c "CREATE DATABASE codeaxis OWNER codeaxis;"

# 5. (Phase 1 onward) Apply migrations
python manage.py migrate

# 6. (Phase 2 onward) Create the first Super Administrator securely
python manage.py create_superadministrator   # interactive; never hard-code a password
```

### Environment-based PostgreSQL connection settings

PostgreSQL is the **only** database. All connection details come from
environment variables loaded from `.env` - never hard-coded, never committed:

| Variable | Purpose | Example |
|---|---|---|
| `POSTGRES_DB` | Database name | `codeaxis` |
| `POSTGRES_USER` | Role name | `codeaxis` |
| `POSTGRES_PASSWORD` | Role password | *(secret)* |
| `POSTGRES_HOST` | Server host | `localhost` |
| `POSTGRES_PORT` | Server port | `5432` |
| `POSTGRES_CONN_MAX_AGE` | Persistent connection age (seconds) | `60` |
| `POSTGRES_URL` | Optional full DSN (overrides the above) | `postgres://...` |

The concrete Django `DATABASES` wiring lives in
`config/settings/base.py` and is implemented in Phase 1.

### Email delivery and team-account verification

Development uses Django's console email backend, which prints messages to the
terminal running `runserver`; it does **not** deliver to an inbox. For actual
delivery, configure your email provider's SMTP values through environment
variables (or the ignored local `.env`) and use
`django.core.mail.backends.smtp.EmailBackend` for `EMAIL_BACKEND`. Never put
SMTP credentials in source control. Production settings select SMTP and expect
the host and provider credentials to be configured:

```dotenv
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.example.com
EMAIL_PORT=587
EMAIL_HOST_USER=your-provider-account
EMAIL_HOST_PASSWORD=your-provider-app-password
EMAIL_USE_TLS=true
DEFAULT_FROM_EMAIL=CodeAxis <noreply@example.com>
```

When a Super Administrator creates a team account, the app emails a separate
six-digit verification code to the new account's email address. Team members
verify it at `/accounts/verify-email/` before signing in. Codes expire after
10 minutes, allow at most five attempts, and can be used only once; resend is
available there with a cooldown. Delivery status is recorded under
**Email deliveries** in the administrator dashboard. For local development,
read the OTP from the runserver console; to test actual inbox delivery, set up
SMTP as above.

---

## 3. Development commands

Run every command from the repository root with `myenv` activated.

```bash
# Verification commands (run all four after every phase)
python manage.py makemigrations --check
python manage.py migrate
python manage.py check
python manage.py test

# Focused tests for a single app
python manage.py test <app_name>

# Development server
python manage.py runserver

# Static files (production build)
python manage.py collectstatic

# Database / media backups (Phase 14 - see BACKUPS.md)
python manage.py backup_database            # pg_dump -> gzip, records the run
python manage.py backup_media                # tar.gz of MEDIA_ROOT, records the run
python manage.py backup_status               # last success/failure per kind (no secrets)
python manage.py backup_status --json        # machine-readable health check
python manage.py verify_backup --record 1    # integrity: size + SHA-256 + archive readability
python manage.py run_backup_scheduler --once # unattended run right now (02:00 IST schedule)
python manage.py run_backup_scheduler --dry-run  # show next run in local time + UTC
```

### Shared loading UI

The base layout includes a reusable, event-driven loading toolkit. Include
`components/loading/skeleton.html` in a template where delayed content is
expected, then control it by element or selector:

```django
{% include "components/loading/skeleton.html" with skeleton_id="program-results" loading_label="Loading programs" %}
```

```javascript
CodeAxisLoading.showSkeleton("#program-results");
// After the request completes:
CodeAxisLoading.hideSkeleton("#program-results");
```

`CodeAxisLoading.start(button, { label: "Saving…" })` and
`CodeAxisLoading.stop(button)` provide button feedback;
`CodeAxisLoading.startProgress()` and `CodeAxisLoading.stopProgress()`
control the top-bar indicator. These operations can be called from any feature without
coupling it to the component markup. POST forms already show button and
top-bar loading states; opt out with `data-no-loading`, or suppress just the
top bar with `data-no-progress`. The components use CSS-only animation,
respect reduced-motion preferences, and do no polling or DOM observation.

---

## 4. Planned Django app structure

Flat layout - project package `config/` plus reusable apps at repository root:

```text
certify/
|-- manage.py
|-- requirements.txt
|-- .env.example
|-- README.md
|-- config/
|   |-- settings/
|   |   |-- base.py
|   |   |-- development.py
|   |   `-- production.py
|   |-- urls.py
|   |-- asgi.py
|   `-- wsgi.py
|-- core/            # shared helpers, public site pages/services, breadcrumbs
|-- accounts/        # custom user, roles, team accounts, auth
|-- students/        # StudentProfile, registration/activation workflow
|-- programs/        # Branch, Program catalogue
|-- campaigns/       # InternshipCampaign, InternshipBatch
|-- pricing/         # BatchPrice, InternshipOffer, price services
|-- enrollments/     # InternshipApplication, Enrollment
|-- projects/        # ProjectTemplate, ProjectAllocation, ProjectSubmission
|-- examinations/    # categories, question bank, templates, attempts
|-- payments/        # Payment model, QR, manual verification
|-- certificates/    # templates, issuance, QR, public verification
|-- notifications/   # EmailTemplate, Notification, EmailDeliveryLog
|-- reports/         # read-only reporting portal, CSV export, saved filters
|-- audit/           # AuditLog, logging service, read-only audit viewer
|-- marketing/       # homepage banners, public campaign previews
|-- templates/
|-- static/
`-- media/
```

Each app uses `services.py`, `permissions.py`, `validators.py`,
`selectors.py` and `tests/` where appropriate. Views stay thin:

```text
URL -> View -> Form validation -> service -> Model -> Template or redirect
```

---

## 5. Initial planned model relationships

The relationship outline below records the original project plan. The complete
ER diagram of the implemented schema and the system DFDs are maintained in
[docs/entity-relationship-and-data-flow.md](docs/entity-relationship-and-data-flow.md).

```text
accounts.User (custom user, role, account_status)
  `-- 1:1 students.StudentProfile (status PENDING -> ACTIVE, qualification)

programs.Branch 1--* programs.Program
programs.Program 1--* campaigns.InternshipBatch

campaigns.InternshipCampaign 1--* campaigns.InternshipBatch
  |-- batch *--1 programs.Program
  |-- batch 1--1 pricing.BatchPrice (original/base price, DecimalField)
  |-- batch 1--* pricing.InternshipOffer (type, discount, limits)
  `-- batch 1--* marketing banners / public previews

students.StudentProfile 1--* enrollments.InternshipApplication (student + batch)
students.StudentProfile 1--* enrollments.Enrollment (unique student+batch;
                              price/offer snapshots preserved)
enrollments.Enrollment *--1 campaigns.InternshipBatch

projects.ProjectTemplate *--1 programs.Program, *--1 programs.Branch
  |-- applicable_qualifications (DIPLOMA/BCA/BTECH/OTHER, multi-select)
  |-- difficulty (EASY/MEDIUM/HARD)  [distinct from qualification]
  `-- content_status (DRAFT -> ... -> ACTIVE)
enrollments.Enrollment 1--* projects.ProjectAllocation (selected_difficulty,
                              chosen template, student-specific due_date)
projects.ProjectAllocation 1--* projects.ProjectSubmission (versioned,
                              status, marks, reviewer_feedback)

examinations.QuestionCategory 1--* examinations.QuestionBank
examinations.QuestionBank 1--* examinations.QuestionOption (one is_correct)
  |-- question: program, branch, qualifications, difficulty, content_status
  `-- correct answers never exposed before submission
examinations.ExaminationTemplate *--1 QuestionCategory (exactly 20 questions)
examinations.ExaminationAssignment *--1 Enrollment
  |-- stores selected_difficulty + persisted 20-question snapshot
  `-- 1--* examinations.ExamAttempt 1--* AttemptQuestion 1--* StudentAnswer
      (server-side grading only)

payments.Payment 1--1 enrollments.Enrollment
  |-- snapshots: original/discount/final amount
  `-- status NOT_REQUIRED | PENDING | ... | VERIFIED (manual admin check)

certificates.CertificateTemplate (placeholders, colors, show_* flags)
certificates.Certificate 1--1 enrollments.Enrollment
  |-- number: CZ-(YEAR)-(PROGRAM-CODE)-(SEQUENCE), verification_code
  |-- historical snapshots (student/program/campaign/batch names)
  `-- files: pdf, jpg, qr_code; status VALID/REVOKED/EXPIRED/REISSUED

notifications.EmailTemplate / Notification / EmailDeliveryLog
  `-- statuses PENDING/SENT/FAILED/RETRYING; failure never corrupts workflow

audit.AuditLog (user, role, action, entity_type/id, old/new value, result)
reports.SavedFilter / ExportHistory (read-only reporting portal)
core.ContactMessage (public contact form: name, email, subject, message)
```

Eligibility and workflow rules are implemented as reusable services
(campaign lifecycle, pricing, enrollment eligibility, project allocation,
exam selection/grading, payment eligibility, certificate eligibility,
certificate numbering, certificate rendering, email delivery, audit logging,
report aggregation).

---

## 6. Roles

`SUPER_ADMINISTRATOR`, `ADMINISTRATOR`, `INTERNSHIP_OFFER_MANAGER`,
`ACADEMIC_CONTENT_MANAGER`, `REPORTING_AUDIT_VIEWER`, `STUDENT`.

Every role has separate credentials, a role-specific dashboard and navigation,
server-side authorization (never navigation-only), and audit logging.

---

## 7. Phase roadmap

| Phase | Scope | Status |
|---|---|---|
| 0 | Planning and environment | Complete |
| 1 | Django foundation (settings, apps, templates) | Complete |
| 2 | Accounts and role management | Complete |
| 3 | Student and program management | Complete |
| 4 | Campaigns, batches, pricing, offers | Complete |
| 5 | Applications and enrollments | Complete |
| 6 | Academic content management | Complete |
| 7 | Project allocation and submissions | Complete |
| 8 | Examination system | Complete |
| 9 | Payment system | Complete |
| 10 | Certification system | Complete |
| 11 | Email and notifications | Complete |
| 12 | Reporting and audit portal | Complete |
| 13 | Public website and UI | Complete |
| 14 | Security, testing, backups, deployment readiness | Complete |

One phase at a time: a phase is complete only when its code works, migrations
succeed, `python manage.py check` passes, tests pass, previous features still
work, and `IMPLEMENTATION_STATUS.md` is updated.

---

## 8. Security notes

- Secrets only via environment variables; `.env` is git-ignored
  (`.env.example` documents every variable, including backup and
  login-lockout settings).
- No hard-coded passwords, prices, dates, campaign names or offers.
- Private files (payment proofs, submissions, application documents) are
  never linked as raw `/media/` URLs; they download only through
  authenticated, ownership/role-checked endpoints. Public images
  (program thumbnails, campaign banners) go through guarded views.
- Correct MCQ answers are never exposed before grading; attempt payloads
  exclude correctness until results exist.
- Login brute force protection: per-username and per-IP attempt counters
  with a lockout window, DB-backed (`accounts.LoginAttempt`), audited.
- Production settings refuse to boot with weak secrets, `DEBUG=true`,
  wildcard hosts, missing PostgreSQL/SMTP config or non-HTTPS backup
  upload URLs (`config/env_validation.py`).
- CSRF protection, Django password hashing, server-side permissions, object
  ownership checks, upload validation, and audit logging throughout.
- Unattended PostgreSQL + media backups with integrity verification,
  retention and secret-free status reporting - runbook in
  [BACKUPS.md](BACKUPS.md).

---

## 9. Operations and deployment

- **End-to-end testing checklist** (clean setup through release verification):
  [TESTING_CHECKLIST.md](TESTING_CHECKLIST.md)
- **Backup runbook** (scheduling, env vars, restore procedures, failure
  recovery): [BACKUPS.md](BACKUPS.md)
- **Deployment checklist** (env, HTTPS, static/media, first super admin,
  `check --deploy` guidance, post-deploy verification):
  [DEPLOYMENT_CHECKLIST.md](DEPLOYMENT_CHECKLIST.md)
- **Certificate PDF templates and student downloads** (upload, configure,
  preview, activate and secure storage):
  [CERTIFICATE_TEMPLATES.md](CERTIFICATE_TEMPLATES.md)
- Protected health endpoint: `GET /system/backups/status/`
  (super administrator; filenames/timestamps/sizes only).
