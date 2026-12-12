# CodeAxis Implementation Status

## Project State

Foundation, accounts/roles, student registration, program catalogue, the
campaign/pricing domain, applications/enrollments, academic content
management, student project allocation/submissions, the examination
system (assignment, attempts, server-side grading), the payment
system (snapshots, proof upload, manual verification), the
certification system (templates, issuance with PDF/JPG/QR rendering,
public verification, revocation/reissue) and the email/notification
system (central email service, HTML layouts, attachments, delivery
logging, retry, in-app notifications), the reporting/audit portals
(read-only reports, CSV export, saved filters, audit viewer) and the
public website with the role-scoped responsive UI shell are in place
(Phases 0-14 complete), together with the Phase 14 hardening: private
media delivery, login lockout, production settings validation and the
unattended backup/restore system - plus the separate Backup &
Recovery Management System (`backup_management`, Phases 0-10 of
`backup_mngment.md`): automated encrypted backups, Ubuntu pull-agent
offsite sync, integrity verification, safe retention, protected
recovery points and manual disaster restoration, Super Administrator
only.

## Phase Status

### Phase 0: Planning and Environment

Status: **Complete**

- Inspected working directory and confirmed environment: Python 3.14.4,
  PostgreSQL 18 (server active, client tools available), existing `myenv`
  virtual environment (empty except pip).
- Proposed final Django app structure (16 apps + `config` package) - see
  `README.md` section 4.
- Created `requirements.txt` (Django 6.1.2, psycopg 3.3.6, django-environ
  0.14.0, ReportLab 5.0.1, Pillow 12.3.0, qrcode 8.2, gunicorn 26.2.0,
  whitenoise 6.12.0 - all verified compatible with Python 3.14).
- Created `.gitignore`.
- Created `.env.example` with Django, PostgreSQL, email, timezone and backup
  (Phase 14) environment variables.
- Created `README.md`: setup instructions, development commands, documented
  environment-based PostgreSQL connection settings, planned app structure and
  planned model relationships.
- PostgreSQL configured as the only database (connection details documented
  via environment variables; `DATABASES` wiring lands in Phase 1 settings).
- No application code, no business models, no migrations created.

### Phase 1: Django Foundation

Status: **Complete**

- Created Django project (`config` package) with split settings:
  `config/settings/base.py`, `development.py`, `production.py`.
- PostgreSQL is the only database; all connection details (or a full
  `POSTGRES_URL` DSN) come from environment variables via django-environ;
  `.env` is git-ignored and holds the local credentials.
- Production settings fail loudly without `DJANGO_SECRET_KEY`,
  `DJANGO_ALLOWED_HOSTS` and `EMAIL_HOST`; WhiteNoise + HTTPS/HSTS security
  settings enabled there.
- Created all 16 apps: core, accounts, students, programs, campaigns,
  enrollments, pricing, projects, examinations, payments, certificates,
  notifications, reports, audit, marketing.
- Static/media configuration with `STATICFILES_DIRS`, `STATIC_ROOT`,
  `MEDIA_ROOT`; local `.env` created (git-ignored, random `SECRET_KEY`).
- Base public layout `templates/base.html` (Bootstrap 5.3 + Bootstrap Icons
  via CDN, CodeAxis navy/royal-blue/gold brand), landing placeholder
  `templates/home.html`, custom `403.html`/`404.html`/`500.html`
  (500 renders standalone with a bare context), `static/css/app.css`,
  `static/js/app.js`, skip-link and focus styles for accessibility.
- Root URLs wired (`/` -> `core:home`); admin URL present; per-app namespaces
  ready (`core` namespace used).
- Local PostgreSQL role/database `codeaxis` created (role has CREATEDB for
  test databases); initial migrations (contenttypes, auth, admin, sessions)
  applied.
- Foundation tests in `core/tests.py`: 13 tests covering PostgreSQL-only
  settings, env-driven DB name, installed apps, timezone, templates/static/
  media config, home page rendering, brand navbar/footer, Bootstrap include,
  and custom 403/404/500 pages.
- Verification: `makemigrations --check` clean, `migrate` applied,
  `python manage.py check` -> 0 issues, `python manage.py test` -> 13/13 OK,
  manual smoke test (home 200, static CSS 200, unknown URL 404).
- No role/business models created (per Phase 1 scope).

### Phase 2: Accounts and Role Management

Status: **Complete**

- Custom user model `accounts.User` (`AUTH_USER_MODEL`) with role choices
  (SUPER_ADMINISTRATOR, ADMINISTRATOR, INTERNSHIP_OFFER_MANAGER,
  ACADEMIC_CONTENT_MANAGER, REPORTING_AUDIT_VIEWER, STUDENT), account statuses
  (ACTIVE, INACTIVE, SUSPENDED, LOCKED), `must_change_password`, unique email.
- Custom auth backend `AccountStatusBackend`: only ACTIVE accounts can
  authenticate, enforced at login and on every session load.
- `ForcePasswordChangeMiddleware`: users with temporary passwords are forced
  to the change-password page until they choose a real password (logout and
  the change page stay reachable).
- Reusable account services (services.py): team account creation with
  runtime-generated temporary passwords, status changes with automatic
  session revocation, password reset (temp password + revoke), role changes,
  session revocation (decodes live django_session rows).
- Audit logging: `audit.AuditLog` model + reusable `log_audit` service with
  recursive secret scrubbing (passwords/tokens/OTPs never stored). Login,
  logout and failed-login records via auth signals (failed attempts include
  the attempted username only).
- Login (`/accounts/login/`) with role-based redirects; POST-only logout;
  change password; password-reset foundation (form, email with token, done,
  confirm, complete) using the console email backend in development.
- Role dashboards at the spec URLs: `/super-admin-dashboard/`,
  `/admin-dashboard/`, `/internship_manager/`, `/content-manager/`,
  `/reports-dashboard/`, `/student-dashboard/` - each server-side protected
  with RoleRequiredMixin (anonymous -> login redirect, wrong role -> custom
  403 page).
- Team account management (SUPER_ADMINISTRATOR only): list with search,
  role/status filters and pagination; create (temp password shown once);
  edit email/name/role; activate/deactivate/suspend/lock; reset password;
  revoke sessions; per-user audit trail display. Destructive actions are
  POST-only with confirmation dialogs.
- Six Django groups (one per role) created by data migration
  `accounts.0002_create_role_groups` as the anchor for future permissions.
- Management command `create_superadministrator`: fully interactive
  (getpass, validation, duplicate checks); no hard-coded credentials.
- Newly provisioned team accounts must verify their email with a short-lived,
  single-use OTP sent to the address supplied by the Super Administrator.
  OTPs are stored as password hashes, limited to five verification attempts,
  and cannot be used to log in before verification. The public verification
  page supports resend with a cooldown. SMTP environment configuration is
  required for actual inbox delivery; the development default prints email
  content in the server console.
- Migration ordering fix: Phase 1 had applied auth/admin migrations before
  `accounts.User` existed; the empty built-in migrations (auth/admin/sessions)
  were unapplied via Django's MigrationExecutor and re-applied in correct
  dependency order. No migration files were deleted or edited.
- Verification: `makemigrations --check` clean; `python manage.py check` ->
  0 issues; `python manage.py test` -> 47/47 OK (34 new accounts/audit tests
  covering login, logout, role redirects, unauthorized access, deactivated
  accounts, forced password change, team management permissions, session
  revocation, reset flow and the super-admin command); live smoke test
  (login 200, anonymous dashboard 302 to login, reset 200).

### Phase 3: Student and Program Management

Status: **Complete**

- `programs.Branch` (uppercased unique code, unique name, active flag) and
  `programs.Program` (unique name with auto-generated unique slug, program
  code, short/full description, duration label + weeks, thumbnail/banner,
  eligibility/prerequisites/learning outcomes, branch FK PROTECT, difficulty,
  featured/active flags).
- `students.StudentProfile` (OneToOne user with `related_name=student_profile`,
  full name/phone, unique nullable enrollment number, required academic
  qualification - Diploma/BCA/B.Tech/Other with course name enforced for
  Other, college fields, academic year/semester, branch FK SET_NULL, profile
  photo, status PENDING/ACTIVE/REJECT/SUSPENDED/INACTIVE, `status_reason`,
  activated_by/activated_at, model-level `clean()` validation, display_course).
  Qualification is explicitly separate from Program/Branch taxonomy.
- Reusable services (`students/services.py`): `register_student` (atomic,
  duplicate email/username checks, PENDING profile, STUDENT_REGISTERED audit,
  registration-received email event), `generate_enrollment_number`
  (CA-YYYY-NNNNN, per-year sequence), `activate_student` (assigns enrollment
  number, STUDENT_ACTIVATED audit + approval email), `reject_student`
  (profile REJECT + user INACTIVE + session revoke + reason + audit +
  rejection email), `suspend_student` (SUSPENDED + session revoke + audit),
  `reinstate_student` (ACTIVE + enrollment number if missing + audit).
- Notification event foundation (`notifications/services.py`):
  `WorkflowEvent` constants for all spec workflow emails and
  `emit_workflow_event()` (simple `send_mail`, failures logged, never raised
  so they cannot corrupt workflow). Phase 11 replaces the internals.
- Public registration `/students/register/` (account + profile in one form,
  PENDING status, auto-login, duplicate-email/username validation, required
  qualification with Other course-name validation, 2 MB JPEG/PNG/WebP photo
  rules) -> redirects to student dashboard; authenticated users are bounced
  to their dashboard.
- Student profile ownership: `/student-profile/` restricted to STUDENT role
  server-side; students can only ever see/edit their own profile (no object
  ID in the URL). Qualification fields lock after leaving PENDING.
- Administrator student review (ADMINISTRATOR + SUPER_ADMINISTRATOR):
  `/students/` list with search (name/username/email/enrollment) + status,
  qualification and branch filters + pagination; `/students/<pk>/` detail;
  POST-only activate / reject (reason) / suspend (reason) / reinstate
  actions with confirmation dialogs.
- Program management (SUPER_ADMINISTRATOR + INTERNSHIP_OFFER_MANAGER via
  `PROGRAM_MANAGERS`): `/programs/manage/` list, add/edit program,
  `/programs/branches/` list, add/edit branch - all server-side protected.
- Student dashboard foundation: profile card (status, qualification,
  enrollment number, link to own profile); role-based quick links added to
  all dashboards (student registrations, program management, team accounts).
- Navbar is now auth-aware: Sign in / Student Registration for anonymous
  users, My Dashboard for signed-in users.
- Verification: `makemigrations --check` clean (programs.0001,
  students.0001); `migrate` applied; `python manage.py check` -> 0 issues;
  `python manage.py test` -> 94/94 OK (47 new Phase 3 tests covering
  registration, required qualification + Other course-name validation,
  duplicate email/username, pending access, activation with enrollment
  numbers, rejection, suspension/reinstatement, profile ownership,
  admin list filters and program/branch management permissions).

### Phase 4: Campaigns, Batches, Pricing and Offers

Status: **Complete**

- `campaigns.InternshipCampaign` (name, auto-unique slug, uppercased unique
  code, 6 campaign types, descriptions, banner/mobile-banner images,
  display and registration windows, featured/published/paused/cancelled
  flags with reasons, derived `status`, `created_by`) with ordered-window
  DB check constraints and model-level validation (registration window must
  sit inside the display window; cancelled campaigns require a reason).
- `campaigns.InternshipBatch` (campaign + program FKs, unique batch code,
  dates, registration window, `maximum_students` with DB >0 constraint,
  `allow_waitlist`, UPCOMING/ACTIVE/COMPLETED/CANCELLED status, is_active).
  Template FKs (certificate/project/examination) deferred until those
  models exist (Phases 6/8/10) - noted in the model.
- Date-based lifecycle service (`campaigns/services.py`):
  `calculate_campaign_status(at=...)` deriving DRAFT / SCHEDULED /
  REGISTRATION_OPEN / REGISTRATION_CLOSED / IN_PROGRESS / COMPLETED /
  CANCELLED from flags + dates; status is recomputed on every save and
  bulk-refreshed by manager list views so it never goes stale;
  `refresh_campaign_status`.
- Workflow services: `set_campaign_published` (publish/unpublish with
  audit `CAMPAIGN_PUBLISHED`/`CAMPAIGN_UNPUBLISHED`, rejects cancelled or
  display-ended campaigns, unpublish resumes the paused flag),
  `set_registration_paused` (audit `CAMPAIGN_REGISTRATION_PAUSED`/
  `_RESUMED`, only published campaigns), `duplicate_campaign` (deep copy
  of campaign + batches + current prices as an unpublished draft with
  unique `-COPY` codes, audit `CAMPAIGN_DUPLICATED`; offers not copied).
- Enrollment-eligibility foundation (`batch_enrollment_eligibility`)
  implementing every spec block: batch inactive/cancelled, program
  inactive, campaign unpublished/cancelled/paused, registration not open /
  closed, batch full (with waitlist flag) - returns a typed
  `EligibilityResult(allowed, code, reason, waitlist_available)`.
  `enrolled_count`/`remaining_capacity` count only seat-holding
  enrollments (ACTIVE/COMPLETED, the `SEAT_HOLDING_STATUSES` set exported
  by `enrollments.models` since Phase 5).
- `pricing.BatchPrice` (currency, Decimal original/base prices, is_free,
  effective_until, is_active) with non-negative DB constraint and
  base<=original validation; **versioned price history**: `set_batch_price`
  closes the previous version (`effective_until=now`, `is_active=False`)
  and creates a new one, with `PRICE_CREATED`/`PRICE_CHANGED` audit;
  `get_active_price(at=...)` answers historical queries.
- `pricing.InternshipOffer` (scope campaign and/or batch, EARLY_BIRD/
  PROMOTIONAL/FESTIVAL/SPECIAL/COUPON, FLAT/PERCENTAGE/FIXED_PRICE,
  Decimal discount/minimum/max-cap, datetime window, total and per-student
  usage limits, usage_count, auto_apply, priority, is_active, created_by)
  with DB constraints (ordered window, positive discount, non-negative
  amounts) and validation (scope required, batch/campaign match,
  percentage <=100).
- Price/offer services (`pricing/services.py`): `calculate_price` (auto
  offer selection by priority, manual coupon via `offer_code`, minimum
  amount, percentage cap via `maximum_discount`, FLAT/FIXED/PCT maths,
  negative-price clamp, **original-price fallback when no eligible offer**,
  free batches, `PriceNotConfigured`), `is_offer_eligible` (inactive /
  future / expired / total-usage / scope / per-student codes),
  `find_eligible_offers`, `get_offer_by_code`. Per-student usage is
  counted from confirmed enrollments (`Enrollment.offer`, Phase 5).
- Internship manager portal (SUPER_ADMINISTRATOR + INTERNSHIP_OFFER_MANAGER
  via `CAMPAIGN_MANAGERS`, server-side enforced): campaign list with
  search/status/type filters + status refresh, create/edit, detail with
  batch table (capacity + price), POST-only publish/unpublish,
  pause/resume registration, duplicate, batch create/edit, batch price
  form (versioned), offer list with search/type/status-window filters,
  offer create/edit, activate/deactivate toggle - all audited.
- Public campaign pages: `/campaigns/` (published, inside display window,
  not cancelled; featured first) and `/campaigns/<slug>/` (batches with
  price + best auto-offer quote). Non-public campaigns 404 for everyone
  except managers previewing with `?preview=1` (preview banner shown).
- Dashboard: "Manage campaigns" quick link added for campaign managers;
  admin registrations for all four models.
- Verification: `makemigrations --check` clean (campaigns.0001,
  pricing.0001 with check constraints); `migrate` applied;
  `python manage.py check` -> 0 issues; `python manage.py test` ->
  174/174 OK (80 new Phase 4 tests: lifecycle transitions, draft
  visibility incl. preview rules, registration opening/closing/paused,
  capacity with waitlist, campaign/batch actions + audits, duplicate,
  batch management + window validation + DB constraint, flat/pct/fixed
  offers, caps, minimums, negative clamp, priority, coupon, scoping,
  future/expired/deactivated/usage-limited offers, no-offer fallback,
  price snapshots + historical calculation, offer form validation,
  manager permissions); live smoke test (public list/detail 200,
  protected pages 302 to login).

### Phase 5: Applications and Enrollments

Status: **Complete**

- `enrollments.InternshipApplication` (student -> StudentProfile, batch FK,
  unique `APP-YYYY-NNNNN` number, auto `application_date`, statement,
  supporting document upload, SUBMITTED/UNDER_REVIEW/APPROVED/REJECTED/
  WAITLISTED/WITHDRAWN statuses, reviewed_by/at, review_notes) with a
  partial unique constraint on (student, batch) for open statuses.
- `enrollments.Enrollment` (unique `ENR-YYYY-NNNNN`, enrollment_date,
  historical snapshots: original price / offer name / discount / final
  price / currency, `offer` FK for per-student usage, payment_status with
  the full spec section 13 choices incl. NOT_REQUIRED for free batches,
  placeholder project/exam/certificate statuses, ACTIVE/COMPLETED/WITHDRAWN/
  CANCELLED) with a partial unique constraint on (student, batch) where
  status is seat-holding (`SEAT_HOLDING_STATUSES`).
- Application services (`enrollments/services.py`):
  `submit_application` (profile must be ACTIVE, full eligibility check,
  auto-WAITLISTED when the batch is full but accepts a waitlist, blocks
  duplicate open applications and existing enrollments, audit
  APPLICATION_SUBMITTED), `withdraw_application` (only from SUBMITTED/
  UNDER_REVIEW/WAITLISTED), `start_review` (audit
  APPLICATION_UNDER_REVIEW), `reject_application` (reason + reviewer +
  audit APPLICATION_REJECTED), `waitlist_application` (audit
  APPLICATION_WAITLISTED).
- Enrollment confirmation: `approve_application` is atomic - re-checks
  capacity with the registration window waived (window may have closed
  while the application was under review), calculates the price with
  `pricing.calculate_price`, snapshots original/offer/discount/final/
  currency onto the Enrollment, sets payment_status NOT_REQUIRED for free
  batches else PENDING, increments the offer usage_count, marks the
  application APPROVED with reviewer + timestamp, audits
  APPLICATION_APPROVED and ENROLLMENT_CREATED, and emits the
  ENROLLMENT_CONFIRMED workflow email.
- Phase 4 hooks completed: `enrolled_count` counts only seat-holding
  statuses; `batch_enrollment_eligibility` gained
  `enforce_registration_window=False` for approval-time checks;
  `pricing._per_student_usage` counts `Enrollment` rows by offer + student.
- Student pages (STUDENT only, server-side): `/internships/apply/<pk>/`
  (statement + optional document with 5 MB / extension / MIME validation),
  `/my-applications/` (own list + withdraw), `/my-enrollments/` (own
  confirmed enrollments with price snapshot).
- Administrator review (SUPER_ADMINISTRATOR + ADMINISTRATOR only):
  `/applications/` (search by student/email/number, status and batch
  filters, pagination), `/applications/<pk>/` detail with document
  download + student profile link, POST-only review/approve/reject
  (reason required)/waitlist actions - all audited, wrong-role users get
  403 and students get 404 on other students' applications.
- Public campaign detail batches now show Apply now / Join waitlist
  buttons (or a disabled reason) from live eligibility; dashboard quick
  links: "Applications" for admins, "My applications"/"My enrollments" for
  students; Django admin registered for both models.
- Verification: `makemigrations --check` clean (enrollments.0001 with
  partial unique constraints); `migrate` applied; `check` -> 0 issues;
  `test` -> 228/228 OK (54 new Phase 5 tests: numbering, submission,
  pending/duplicate/closed-window/unpublished/full blocks,
  approval + snapshots + audit + email + free NOT_REQUIRED + window-waived
  approval + capacity re-check + offer usage + per-student limit,
  price-snapshot persistence, review/reject/waitlist/withdraw workflow,
  waitlist auto-status + seat release, seat-holding counts, apply view
  flow, student ownership (404/403/list isolation), admin review views
  incl. reject-reason required).

### Phase 6: Academic Content Management

Status: **Complete**

- Shared qualification/difficulty taxonomy (`programs/qualifications.py`):
  `Qualification` (DIPLOMA/BCA/BTECH/OTHER with codes/CHOICES),
  `Difficulty` (EASY/MEDIUM/HARD), `DEFAULT_DIFFICULTY_BY_QUALIFICATION`
  map, `validate_qualifications`, and `resolve_difficulty` (a single
  qualification with a blank difficulty is auto-suggested; multiple
  qualifications or ALL with a blank difficulty raise a ValidationError).
- `projects.ProjectCategory` (unique name, auto-unique slug, is_active) and
  `projects.ProjectTemplate` (unique uppercase project code, title,
  description, program/branch/category FKs, JSON list of applicable
  qualifications, difficulty with resolve_difficulty in clean(),
  difficulty level, duration estimate, tools/technologies,
  submission requirements, evaluation criteria, reference material upload,
  DRAFT/UNDER_REVIEW/APPROVED/ACTIVE/INACTIVE/ARCHIVED `content_status`
  shared with examinations, created_by/approved_by, DB check constraint
  `project_passing_marks_within_maximum`).
- Project lifecycle services (`projects/services.py`): `TRANSITIONS` map
  (submit/approve/reject/activate/deactivate/archive/revert with allowed
  source statuses + audit actions), `transition_project` (validates,
  sets approved_by on approve, audits PROJECT_*), create/update services
  that full_clean() and audit PROJECT_CREATED/PROJECT_UPDATED.
- Project content portal (CONTENT_MANAGERS = SUPER_ADMINISTRATOR +
  ACADEMIC_CONTENT_MANAGER, server-side): `/content/projects/` list with
  search + status/program/branch/qualification/difficulty/category
  filters, add/edit form with all_qualifications checkbox expanding to the
  full set, detail with allowed lifecycle actions + POST-only action view,
  category management pages - all audited.
- `examinations.QuestionCategory`, `examinations.QuestionBank` (program/
  branch/category FKs, question text, explanation, JSON applicable
  qualifications, resolve_difficulty in clean(), marks >= 0,
  negative_marks >= 0, content lifecycle fields, `correct_option`
  property), `examinations.QuestionOption` (option text, is_correct flag).
- `examinations.ExaminationTemplate` (title, program/branch/question
  category, instructions, time limit, passing percentage 1-100,
  maximum attempts, randomize questions/options, total_questions fixed at
  20 via CheckConstraint, is_active default False) with audit
  EXAM_TEMPLATE_CREATED/UPDATED.
- Question lifecycle services (`examinations/services.py`): same TRANSITIONS
  pattern as projects (QUESTION_* audits), CSV import
  `import_questions_from_csv` (14 required columns, ALL or pipe-separated
  qualifications, correct option A-D/1-4, validate-all-then-import
  atomically - one invalid row aborts the whole import with per-row
  errors, QUESTION_CSV_IMPORTED audit), and coverage helpers
  (`question_pool_filter` approved+active only, `content_coverage_rows`
  per program/branch/difficulty with approved+active question counts per
  qualification and approved+active project-template counts).
- Question bank portal (CONTENT_MANAGERS only): `/content/questions/`
  list with the same filter set as projects, add/edit with inline option
  formset (BaseQuestionOptionFormSet: at least two options, exactly one
  is_correct), detail preview (the ONLY place correct answers are
  rendered, with a manager-only warning), CSV import page with error
  report, question category management, examination template
  list/add/edit with program/branch filters, content coverage report at
  `/content/coverage/`.
- Correct-answer protection (Phase 6 level): every content URL is
  CONTENT_MANAGERS-only server-side (students, offer managers and report
  viewers get 403, anonymous users get a login redirect); the correct
  answer never appears in list pages or public surfaces.
- Dashboard quick links for content managers: Manage projects, Question
  bank, Examination templates, Content coverage.
- Verification: `makemigrations --check` clean (projects.0001,
  examinations.0001); `migrate` applied; `check` -> 0 issues; `test` ->
  315/315 OK (87 new Phase 6 tests: content-manager access control on
  every surface, project creation with created_by, single/multiple
  qualification difficulty suggestion + explicit-difficulty requirement,
  question creation with options via the view, model/form validation,
  option formset rules (zero/two correct, single option), correct-answer
  protection (student/anonymous 403/redirect, manager preview shows the
  answer), lifecycle happy paths + audits + invalid transitions + view
  actions, list filters by program/branch/qualification/difficulty/
  status/search, CSV import (valid rows, ALL expansion, unknown program
  abort, bad correct option, missing columns, unknown category/branch,
  single option, non-CSV upload rejected, view import flow), examination
  template creation with total_questions=20, passing-percentage 1-100
  validation, is_active toggle + count helper, template list filters,
  coverage counts including approved-only pool and coverage page rows).

### Phase 7: Project Allocation and Submissions

Status: **Complete**

- `projects.ProjectAllocation` (enrollment FK, project_template FK,
  selected_difficulty, allocated_by, allocation_date, start_date,
  due_date, special_instructions, ASSIGNED/SUBMITTED/UNDER_REVIEW/
  REVISION_REQUESTED/APPROVED/REJECTED/CANCELLED status) with a partial
  unique constraint `unique_open_allocation_per_enrollment` and a DB
  check constraint `allocation_due_after_start`.
- `projects.ProjectSubmission` (allocation FK, submission_file,
  source_code_link, live_project_link, student_notes, version_number,
  submitted_at, DRAFT/SUBMITTED/UNDER_REVIEW/REVISION_REQUESTED/
  RESUBMITTED/APPROVED/REJECTED status, `is_late` snapshot,
  marks_awarded, reviewer_feedback, reviewed_by/at, revision_deadline)
  with a unique constraint on (allocation, version_number) - every
  resubmission is preserved as a new version.
- Allocation services (`projects/services.py`):
  `suggest_allocation_difficulty` (Diploma->Easy, BCA/Other->Medium,
  B.Tech->Hard), `eligible_project_pool` (approved+active templates
  matching program, branch, registered qualification via JSON contains
  and difficulty), `allocate_project` (requires an active enrollment,
  an explicit Easy/Medium/Hard choice and a student branch; randomly
  picks one eligible template via `random.choice`; records the chosen
  template and difficulty; defaults start=now and due=start+the
  template's suggested duration; refuses duplicate open allocations;
  raises an actionable ValueError when nothing matches so no allocation
  is created; updates `enrollment.project_status` to IN_PROGRESS; audits
  PROJECT_ALLOCATED; emits the PROJECT_ALLOCATED workflow email).
- Submission services: `submit_project_submission` (only from
  ASSIGNED/REVISION_REQUESTED allocations; validates the file extension
  against the template's `allowed_file_types` and size against
  `maximum_file_size`; auto-versions 1,2,3...; RESUBMITTED status from
  version 2; snapshots `is_late` against the due date at submission
  time; allocation -> SUBMITTED; audits SUBMISSION_RECEIVED; emits
  PROJECT_SUBMISSION_RECEIVED), `start_submission_review` (audit
  SUBMISSION_UNDER_REVIEW), `approve_submission` (optional marks
  validated against the template maximum; allocation -> APPROVED;
  `enrollment.project_status` -> APPROVED; audit SUBMISSION_APPROVED;
  emits PROJECT_APPROVED), `request_revision` (feedback + future
  revision_deadline required; allocation -> REVISION_REQUESTED and the
  allocation due date is moved to the revision deadline; audit
  SUBMISSION_REVISION_REQUESTED; emits REVISION_REQUESTED),
  `reject_submission` (feedback required; allocation -> REJECTED;
  `enrollment.project_status` -> REJECTED; audit SUBMISSION_REJECTED;
  emits PROJECT_REJECTED).
- Administrator allocation portal (SUPER_ADMINISTRATOR + ADMINISTRATOR
  via `REVIEWER_ROLES`, same as Phase 5 student operations, server-side):
  `/projects/allocations/` list with search (student name/username/
  enrollment number/project code) + status/difficulty filters,
  `/projects/allocations/add/` form (enrollment limited to seat-holding
  enrollments without an open allocation, difficulty required with a
  client-side per-enrollment suggestion from the qualification mapping,
  optional start/due dates and special instructions),
  `/projects/allocations/<pk>/` detail (allocation info, student link,
  project brief, submission history with late/marks/feedback badges and
  inline review forms).
- Submission review actions (POST-only): mark under review, approve
  (marks 0..maximum + optional feedback), request revision (feedback +
  future deadline), reject (reason required) - all audited, wrong roles
  get 403.
- Student project pages (STUDENT only, object-ownership enforced - other
  students' allocations 404): `/my-project/` list, `/my-project/<pk>/`
  detail (full brief, objectives, requirements, expected output,
  submission instructions, special instructions, submission history with
  reviewer feedback) and `/my-project/<pk>/submit/` (file + optional
  source/live links + notes; accepts submissions only while the
  allocation is ASSIGNED or REVISION_REQUESTED).
- Dashboard quick links: "Project allocations" for SUPER_ADMINISTRATOR
  and ADMINISTRATOR, "My project" for STUDENT; both models registered in
  Django admin.
- Shared `core.context_processors.now_processor` provides timezone-aware
  `now` for deadline highlighting in templates.
- Verification: `makemigrations --check` clean (projects.0002 with the
  partial unique + check constraints); `migrate` applied; `check` -> 0
  issues; `test` -> 363/363 OK (48 new Phase 7 tests: allocation
  permissions incl. student/offer-manager/content-manager 403 and
  anonymous redirect, qualification->difficulty suggestion mapping +
  form-context suggestion, pool filtering by difficulty/qualification/
  branch with admin override, no-match / draft-template / no-branch /
  invalid-difficulty / duplicate-open / inactive-enrollment blocks,
  deadline default from suggested duration + custom dates + due-before-
  start rejection + persistence, audit + email + project_status hook,
  file extension/size validation, version numbering v1->v2 after
  revision, ownership 404s, student submit view (valid + invalid file),
  closed-allocation rejection, late detection (late and on-time),
  approve (marks cap + audit + email + project_status), revision
  (deadline + feedback rules + due-date move), reject (feedback rule +
  audit), start-review-then-approve, invalid approve-after-reject,
  review actions via views + 403 for students).

### Phase 8: Examination System

Status: **Complete**

- `examinations.ExaminationAssignment` (enrollment FK, template FK,
  selected_difficulty, assigned_by/at, `question_snapshot` JSONField -
  the ordered list of question PKs fixed at assignment time - and
  ASSIGNED/IN_PROGRESS/COMPLETED/EXPIRED/CANCELLED status) with a
  partial unique constraint `unique_open_assignment_per_enrollment`.
- `examinations.ExamAttempt` (assignment FK, attempt_number, started_at,
  expires_at, submitted_at, IN_PROGRESS/SUBMITTED/GRADED/EXPIRED/
  ABANDONED status, total_marks, marks_obtained, percentage, passed)
  with a unique constraint on (assignment, attempt_number).
- `examinations.AttemptQuestion` (attempt FK, question FK,
  question_order, per-question marks/negative_marks snapshots; unique
  order per attempt and unique question per attempt) and
  `examinations.StudentAnswer` (attempt FK, question FK, selected_option
  FK; unique (attempt, question)) - answers never store correctness.
- Examination services (`examinations/services.py`):
  `suggest_exam_difficulty` (same Diploma/BCA/B.Tech/Other mapping as
  projects), `eligible_question_pool` (approved+active questions
  matching program, branch, registered qualification via JSON contains,
  difficulty and the template's question category),
  `eligible_enrollments_for_assignment` (seat-holding enrollments with
  an APPROVED project allocation and no open assignment),
  `create_examination_assignment` (guards: active enrollment, approved
  project allocation, no open assignment, active template whose program
  matches the enrollment batch, a student branch, a valid difficulty and
  at least 20 eligible questions - raises an actionable ValueError and
  creates nothing on failure; randomly samples exactly 20 questions via
  `random.sample` into the immutable snapshot; audits EXAMINATION_ASSIGNED;
  emits the EXAMINATION_ASSIGNED workflow email).
- Attempt services: `remaining_attempts`, `start_exam_attempt` (only
  from ASSIGNED/IN_PROGRESS; enforces the attempt limit; sets the
  assignment and `enrollment.examination_status` to IN_PROGRESS;
  expires_at = now + the template's time limit; materializes
  AttemptQuestions from the snapshot - later pool changes are ignored;
  optional question shuffling when the template randomizes; audits
  EXAM_ATTEMPT_STARTED), `save_answer` (rejects non-IN_PROGRESS
  attempts and expired timers with "Time is up for this attempt.";
  validates the question belongs to the attempt and the option belongs
  to the question; `update_or_create` so re-answering replaces),
  `submit_attempt` (grades server-side: correct +marks, wrong
  -negative_marks, unanswered 0, total clamped at 0; percentage vs the
  template's passing_percentage; an attempt past its deadline is graded
  as EXPIRED; assignment -> COMPLETED when passed or no attempts left;
  `enrollment.examination_status` -> COMPLETED; audits
  EXAM_ATTEMPT_GRADED; emits the EXAMINATION_RESULT workflow email),
  `attempt_result_context` (refuses before grading; returns per-question
  rows with the selected/correct option, is_correct and the explanation).
- Administrator assignment portal (SUPER_ADMINISTRATOR + ADMINISTRATOR
  via `REVIEWER_ROLES`, server-side):
  `/exams/assignments/` list with search (student name/username/
  enrollment number/template title) + status/difficulty filters,
  `/exams/assignments/add/` form (enrollment limited to
  `eligible_enrollments_for_assignment`, active templates only with a
  program-match check, required difficulty with the same client-side
  suggestion mapping as project allocations),
  `/exams/assignments/<pk>/` detail (assignment info, student link,
  template settings, the 20-question snapshot list).
- Student examination pages (STUDENT only, object-ownership enforced -
  other students' assignments/attempts 404): `/my-exams/` list,
  `/my-exams/<pk>/` detail (POST starts the next attempt),
  `/my-exams/attempt/<pk>/` (dynamic radio-answer form built from the
  attempt's AttemptQuestions; each POST saves every answer via
  `save_answer` then grades on final submit; client-side countdown
  timer auto-submits at 0; server enforces expiry independently),
  `/my-exams/attempt/<pk>/result/` (score, pass/fail and the full
  review with correct answers and explanations - only reachable after
  grading, never during the attempt, so correct answers are never
  exposed to students before submission).
- Dashboard quick links: "Exam assignments" for SUPER_ADMINISTRATOR
  and ADMINISTRATOR, "My exams" for STUDENT; all four new models
  registered in Django admin (AttemptQuestion as an inline).
- Verification: `makemigrations --check` clean (examinations.0002 with
  the partial unique constraint); `migrate` applied; `check` -> 0
  issues; `test` -> 401/401 OK (38 new Phase 8 tests: admin page
  permissions incl. student/offer-manager 403 and anonymous redirect,
  eligibility blocks for withdrawn enrollments / unapproved projects /
  inactive templates / program mismatch / missing branch / insufficient
  questions / duplicate open assignments, snapshot size and uniqueness
  + persistence across pool growth + attempt materialization from the
  snapshot, pool filtering by program/branch/qualification/category/
  difficulty, suggestion mapping, start-attempt audit/status/email,
  attempt-limit and retake rules, server grading (all correct, all
  wrong with negative marks, unanswered, clamp at zero, percentage and
  pass/fail), timer expiry, answer ownership/validation, correct-answer
  protection on the attempt page, result reveal after grading only,
  result email and refusal before grading).

### Phase 9: Payment System

Status: **Complete**

- `payments.Payment` (1:1 with Enrollment; `transaction_id`,
  original_amount/discount_amount/final_amount/amount_paid/currency
  snapshots taken from the enrollment at record creation,
  payment_method (UPI/Bank transfer/Card/Cash/Other),
  payment_reference, `payment_proof` FileField
  (payments/proofs/), status (NOT_REQUIRED/PENDING/SUBMITTED/
  UNDER_REVIEW/VERIFIED/REJECTED/REFUNDED/FAILED),
  rejection_reason, submitted_at, verified_by/at) with a partial
  unique constraint `unique_payment_transaction_id` so duplicate
  transaction references are rejected at the database level.
- Payment services (`payments/services.py`):
  `payment_eligibility` (free enrollments are NOT_REQUIRED, verified
  already verified, inactive enrollments blocked),
  `get_or_create_payment` (free enrollments never get a record and
  raise an actionable ValueError; paid enrollments get a PENDING
  record carrying the enrollment's price snapshots; emits the
  PAYMENT_INSTRUCTIONS email - with the configured instructions and
  QR URL - exactly once, at creation; audits PAYMENT_CREATED),
  `submit_payment_proof` (only from PENDING/REJECTED/FAILED;
  requires a transaction reference, method and proof file; validates
  the proof extension (pdf/jpg/jpeg/png) and size (max 5 MB);
  amount_paid defaults to the amount due and may never be below it;
  duplicate transaction references - on any other payment - are
  rejected with a ValueError plus an IntegrityError guard;
  REJECTED -> SUBMITTED clears the old rejection reason; mirrors the
  enrollment's payment_status to SUBMITTED; audits
  PAYMENT_PROOF_SUBMITTED; emits PAYMENT_PROOF_RECEIVED - uploading
  a proof NEVER auto-verifies),
  `start_payment_review` (SUBMITTED -> UNDER_REVIEW, audit
  PAYMENT_UNDER_REVIEW), `verify_payment` (only from SUBMITTED/
  UNDER_REVIEW; amount_paid >= final_amount enforced; records
  verified_by/at; enrollment payment_status -> VERIFIED - the flag
  certificate eligibility requires; audits PAYMENT_VERIFIED; emits
  PAYMENT_VERIFIED), `reject_payment` (reason required; REJECTED;
  enrollment payment_status -> REJECTED; audits PAYMENT_REJECTED;
  emits PAYMENT_REJECTED).
- Operator-configured payment instructions and QR image via
  environment variables `PAYMENT_INSTRUCTIONS` and
  `PAYMENT_QR_IMAGE_URL` (settings + `.env.example`), exposed to all
  templates through `payments.context_processors.payment_settings`
  and shown on the payment pages and in the instructions email.
- Student payment pages (STUDENT only, object-ownership enforced -
  other students' enrollments 404): `/my-payments/` history list
  (per-enrollment amounts due, status badges, Pay now/View links),
  `/my-payments/<enrollment pk>/` detail (amount breakdown
  original/discount/final, configured QR image + instructions,
  status card with rejection reason, proof upload form while
  PENDING/REJECTED/FAILED - "Upload a corrected proof" after a
  rejection; free enrollments show "No payment required" with no
  record created). Dashboard quick link "My payments"; a "Pay now"
  button on the My enrollments cards for unpaid enrollments.
- Administrator verification portal (SUPER_ADMINISTRATOR +
  ADMINISTRATOR via REVIEWER_ROLES, server-side): `/payments/` list
  with search (student name/username/enrollment number/transaction
  ID) + status filter, `/payments/<pk>/` detail (full amount
  breakdown, transaction details, protected proof download link,
  verification trail) with POST-only actions `/payments/<pk>/review/`
  (mark under review), `/payments/<pk>/verify/` (manual verify) and
  `/payments/<pk>/reject/` (reason required via form). Students get
  403, anonymous users are redirected to login. Dashboard quick
  link "Payments"; model registered in Django admin.
- Verification: `makemigrations --check` clean (payments.0001 with
  the partial unique constraint); `migrate` applied; `check` -> 0
  issues; `test` -> 428/428 OK (27 new Phase 9 tests: original-
  amount snapshot, offer-amount snapshot, free-program
  NOT_REQUIRED (service + view), proof submission status/enrollment
  hook/audit/email, proof-never-auto-verifies, transaction/proof
  requirement, disallowed file type, oversized file, duplicate
  transaction reference, underpaid amount, corrected-proof
  resubmission after rejection, verified-payment resubmission
  block, manual verification (service + view + audit + email),
  under-review-then-verify, rejection with reason (service + view +
  audit + email), rejection reason required, unauthorized
  verification (student 403, anonymous redirect), certificate
  eligibility flag update (VERIFIED/NOT_REQUIRED), student list
  ownership, detail-creates-record + single instructions email,
  proof upload via view, other-student 404, admin list/detail
  permissions, student 403 on all admin payment pages).

### Phase 10: Certification System

Status: **Complete**

- `certificates.CertificateTemplate` (unique template_code, name,
  CertificateType choices (Internship/Course/Project/Bootcamp/Participation/
  Custom), title/subtitle/body/footer text with a controlled placeholder
  system (14 controlled placeholders including student_name, college_name,
  duration_days, and verification_url), three hex color fields with
  validation, background/logo/signature
  ImageFields, signatory name/designation, organization name, show_* display
  flags, page orientation landscape/portrait, DRAFT/UNDER_REVIEW/APPROVED/
  ACTIVE/INACTIVE/ARCHIVED `content_status` shared with projects/exams,
  created_by/approved_by/approved_at). `clean()` validates `{{token}}`
  placeholders against `ALLOWED_PLACEHOLDERS`.
- `certificates.Certificate` (enrollment FK CASCADE, template FK PROTECT,
  unique `certificate_number` CA-{YEAR}-{PROGRAM_CODE}-{NNNNN}, unique
  `verification_code` via `secrets.token_urlsafe(16)` default,
  historical snapshots: student/program/program_code/campaign/batch/project
  names, issue_date DateField, pdf_file/jpg_file/qr_code FileFields,
  status VALID/REVOKED/EXPIRED/REISSUED, issued_by/at, revoked_by/at/
  reason, `reissued_by_certificate` self-FK) with a partial unique
  constraint `unique_live_certificate_per_enrollment` on enrollment where
  status is in LIVE_STATUSES (VALID/EXPIRED).
- Certificate rendering (`certificates/rendering.py`): placeholder
  resolution via regex, DejaVu/Liberation/system font loading with
  fallback, landscape (1754x1240) and portrait (1240x1754) page sizes,
  cover/wrap/draw helpers, QR PNG generation via `qrcode.make`,
  `render_certificate_image` (white A4 landscape layout with navy/gold
  double border, centered CodeAxis/logo/title, prominent student name,
  wrapped details, left-side signatory and right-side verification QR,
  issue date and certificate ID),
  `render_certificate_files` (renders the image once then embeds the JPEG
  into a one-page ReportLab PDF at the matching page size; returns
  (pdf_bytes, jpg_bytes, qr_png_bytes)).
- Certificate services (`certificates/services.py`):
  `certificate_eligibility(enrollment)` returning an EligibilityResult
  dataclass with missing codes (student_active, enrollment_confirmed,
  project_approved, examination_passed, payment_verified,
  no_live_certificate) and human-readable labels,
  `eligible_enrollments_queryset()` (ORM Exists annotations matching the
  Python rules),
  `next_certificate_number(program_code, at=)` (counts by
  program_code_snapshot + issue_date__year),
  `build_placeholder_context(enrollment, certificate=)` (project from the
  APPROVED allocation, score from the passed ExamAttempt percentage,
  college from the student profile, inclusive duration in days alongside
  the existing date-range placeholder, verification_url = SITE_BASE_URL +
  reverse + "?code=" + verification_code),
  `issue_certificate` (eligibility + active template guard; creates the row;
  renders files; saves pdf/jpg/qr; enrollment certificate_status=ISSUED;
  audit CERTIFICATE_ISSUED; emits CERTIFICATE_ISSUED),
  `revoke_certificate` (VALID only; reason required; enrollment
  certificate_status=REVOKED; audit CERTIFICATE_REVOKED; emits
  CERTIFICATE_REVOKED),
  `reissue_certificate` (VALID/REVOKED only; old certificate status becomes
  REISSUED; new certificate linked via reissued_by_certificate; audit
  CERTIFICATE_REISSUED; emits CERTIFICATE_REISSUED),
  `transition_template` (submit/approve/reject/activate/deactivate/archive/
  revert with audit CERTIFICATE_TEMPLATE_*),
  `render_template_preview(template)` returning a demo JPEG without
  creating a database record.
- Template portal (CONTENT_MANAGERS only, server-side): template list,
  create/edit form (all fields, Bootstrap widgets, template_code uniqueness
  + uppercase normalization), detail (settings + lifecycle action forms +
  placeholder badges + JPEG preview), POST-only action view, preview view
  returning a JPEG response. New templates start with the training
  certificate copy, A4 landscape orientation, date/day placeholders, and
  authorized-signatory footer; existing template records are unchanged.
  Fixed the create/edit form's invalid Django template syntax and now render
  the placeholder help list from the allowed-token constant. Regression test
  confirms Super Administrators can open the form and create a template.
- Issuance portal (SUPER_ADMINISTRATOR + ADMINISTRATOR via REVIEWER_ROLES,
  server-side): certificate list with search (student/program/certificate
  number) + status filter + pagination, issue form (enrollment limited to
  the eligible queryset, template limited to ACTIVE templates), detail
  (full snapshot details + JPEG preview + revoke/reissue forms +
  download links), POST-only revoke (reason required) and reissue actions,
  download view serving PDF/JPG as attachments.
- Student certificate pages (STUDENT only, ownership enforced): list of own
  certificates via enrollment, download view for PDF/JPG.
- Public verification (`/verify-certificate/?q=<number>` or `?code=<QR
  code>`): shows only snapshot fields (name, program, campaign, batch,
  project, score, issue date, number, issuer, status display) - never
  exposes private student information (email, enrollment number, internal
  notes); results VALID / REVOKED / EXPIRED / NOT FOUND per spec section 16.
- Settings: `SITE_BASE_URL` environment variable (default
  http://localhost:8000) for verification URL generation.
- Dashboard quick links: "Certificate templates" for content managers,
  "Certificates" for admins, "My certificates" for students; both models
  registered in Django admin.
- Migration `certificates.0001` created and applied.
- Verification: `makemigrations --check` clean; `migrate` applied; `check`
  -> 0 issues; focused certificate tests -> 47/47 OK (including the
  Super Administrator create-template regression); full test suite before
  that regression test -> 688/688 OK (certificate tests cover placeholder
  validation, training
  certificate defaults, A4 landscape/QR layout, template lifecycle transitions + audits, preview JPEG +
  student 403, eligibility (happy path + each missing reason + existing
  certificate block), issuance (files created, PDF/JPG magic bytes, QR
  PNG, placeholders, audit + email), sequential numbering per
  program+year, historical snapshot preservation across catalogue edits,
  template edits do not change issued files, duplicate prevention
  (ValueError + DB constraint), inactive template rejection, paid
  verified-payment eligibility, revocation (reason required + audit +
  email + enrollment hook), reissue (old REISSUED, new VALID, audit +
  email + reissued_by_certificate link), reissue from revoked,
  reissue-blocked on inactive template, public verification by number and
  by QR code, revoked verification, unknown number, no private info leak,
  student download ownership + anonymous redirect + admin download,
  my-certificates list isolation, admin list permissions, issue view
  eligible queryset + POST issuance).

### Phase 11: Email and Notification

Status: **Complete**

- `notifications.EmailTemplate` (event with 22 spec workflow choices, name,
  subject, html_body, text_body, is_active, created_by) with a partial
  unique constraint `unique_active_template_per_event` so only one template
  can be ACTIVE per event; the central service renders the active template
  when available and falls back to the caller-supplied plain-text
  subject/message when no active template exists.
- `notifications.Notification` (personal via `recipient` FK or role-wide via
  `recipient_role`, event, title, message, link, is_read, created_at) with
  indexes on (recipient, is_read) and (recipient_role, is_read); role-wide
  rows have a null recipient and are visible to every user holding that role.
- `notifications.EmailDeliveryLog` (event, recipient, subject, status with
  PENDING/SENT/FAILED/RETRYING, attempts, last_error, attachment_names,
  optional email_template and notification FKs, sent_at) with indexes on
  (status, created_at) and (event, status) - one row per attempt.
- Central email service (`notifications/services.py`):
  `WorkflowEvent` now defines all 22 spec events (adds
  PROJECT_DEADLINE_CHANGED, RESUBMISSION_RECEIVED, CERTIFICATE_REISSUED,
  TEAM_ACCOUNT_CREATED, PASSWORD_RESET), `render_placeholders`
  (`{{token}}` substitution, unknown tokens become blank),
  `emit_workflow_event` (renders the active EmailTemplate's subject/html/
  text with the caller's context, wraps HTML in the branded
  `notifications/email_base.html` layout, attaches files, writes a
  EmailDeliveryLog row, creates an in-app Notification when a recipient or
  role is supplied; failures are logged and NEVER raised so they cannot
  corrupt workflow state), `_deliver` (plain EmailMessage or
  EmailMultiAlternatives with an HTML alternative plus attachments;
  updates the log row to SENT with sent_at or FAILED with last_error),
  `retry_email_delivery` (sets RETRYING, re-renders from the active
  template or sends a short re-send notice, audits EMAIL_DELIVERY_RETRIED,
  preserves the original subject), `notifications_for` (personal OR
  role-wide visibility), `unread_count`, `mark_notification_read`
  (ownership enforced server-side), `mark_all_read`.
- Workflow call sites upgraded across students, enrollments, projects,
  examinations, payments, accounts and certificates: every emit now passes a
  `context` dict (powers template placeholders) and `notification_recipient`
  (creates the in-app notification) plus `notification_link`. New events
  wired: `submit_project_submission` fires RESUBMISSION_RECEIVED for version
  2+ (PROJECT_SUBMISSION_RECEIVED for v1), `request_revision` fires both
  REVISION_REQUESTED and PROJECT_DEADLINE_CHANGED when the due date moves,
  `reissue_certificate` fires CERTIFICATE_REISSUED (was CERTIFICATE_ISSUED),
  `create_team_account` fires TEAM_ACCOUNT_CREATED with the generated
  temporary password and first-login instructions (the password is not stored
  in the notification or delivery log), and `reset_user_password` fires
  PASSWORD_RESET without including the temporary password in email.
- Certificate emails now carry real attachments: `issue_certificate` and
  `reissue_certificate` attach the rendered PDF, JPG and QR PNG
  (`_certificate_attachments` helper); the delivery log records the
  attachment names for audit.
- HTML email layout: `templates/notifications/email_base.html` (CodeAxis
  navy header, branded footer, `body_html|safe` content slot) wraps every
  template-rendered HTML email.
- Administrator delivery panel (SUPER_ADMINISTRATOR + ADMINISTRATOR,
  server-side): `/notifications/deliveries/` list with search (recipient/
  subject/event) + status filter + event filter + pagination, showing
  status badges, attempts, sent time, attachment names, inline last_error,
  and a POST-only `/notifications/deliveries/<pk>/retry/` action with
  success/failure messages and an EMAIL_DELIVERY_RETRIED audit entry.
- Student/staff notifications (all roles, server-side): `/my-notifications/`
  list (personal + role-wide, unread count, pagination, read badges),
  POST-only mark-one-read (ownership enforced, other users' notifications
  show an error message) and mark-all-read actions.
- Dashboard quick links: "Email deliveries" for SUPER_ADMINISTRATOR and
  ADMINISTRATOR, "My notifications" for STUDENT; all three models registered
  in Django admin.
- Migration `notifications.0001` (three models + constraint + indexes)
  and `certificates.0002` (verification_code default to the serializable
  `default_verification_code` function) created and applied.
- Verification: `makemigrations --check` clean; `migrate` applied; `check`
  -> 0 issues; `test` -> 499/499 OK (27 new Phase 11 tests: placeholder
  rendering, event creation with log + notification, template rendering
  with HTML alternative + branded wrap, single-active-template constraint,
  inactive-template plain fallback, failure handling with FAILED log +
  error text, no workflow corruption after email failure, retry of failed
  delivery -> SENT + audit + original subject, retry of delivered row,
  empty-recipient skip, certificate issue email with PDF/JPG/QR
  attachments and real PDF bytes, revoke notification, reissue using the
  correct CERTIFICATE_REISSUED event, my-notifications ownership
  isolation, role-wide visibility, mark-read ownership enforcement,
  mark-all-read, delivery panel 403 for students + 200 for admins,
  retry 403 for students, all 22 spec WorkflowEvent constants present,
  team-account-created and password-reset emails without password
  leakage, first submission not firing RESUBMISSION_RECEIVED, second
  submission firing it, revision firing PROJECT_DEADLINE_CHANGED).

### Phase 12: Reporting and Audit Portal

Status: **Complete**

- `reports.SavedFilter` (user FK, report_key, report_title, name, params
  JSON, created/updated) with a unique constraint
  `unique_saved_filter_per_user_report`; `querystring` property re-applies
  the stored filters. `reports.ExportHistory` (user SET_NULL, report_key,
  report_title, format CSV, row_count, params JSON, generated_at) with
  `filter_summary`; ExportHistory admin is strictly read-only.
- Reusable reporting engine (`reports/services.py`):
  `ReportDefinition` registry of 20 reports in 8 categories (students &
  registrations, programs/campaigns/offers, enrollments, projects,
  examinations, finance, certificates, email); `parse_filters` (lenient
  date/int/status validation - invalid query values are ignored, never a
  500); `filters_to_params`/`clean_saved_params` for JSON-safe storage;
  `generate_csv` with spreadsheet formula-injection protection
  (`csv_safe_cell` prefixes `=`, `+`, `-`, `@`, tab/CR strings with an
  apostrophe while plain numbers stay numeric).
- Reports: student-registrations (+ by-branch, by-date), programs,
  campaign-enrollment (capacity/occupied/available seats via
  `campaigns.services.enrolled_count`/`remaining_capacity`), offer-usage,
  enrollments, project-templates (by program), project-delivery (pending/
  revision/approval/rejection/late counts), examinations (assignments,
  attempts, pass rate, average score, approved-question pool),
  question-coverage (reuses `examinations.services.content_coverage_rows`),
  revenue (VERIFIED payments only - the sole realised-revenue rule),
  revenue by program/campaign/batch, payments (no proof column),
  payment-methods, discounts (granted discount per offer), certificates
  (status breakdown + eligible-but-not-issued via
  `certificates.services.eligible_enrollments_queryset`), email-deliveries.
  Summary cards are computed from date+scope filters; the status filter
  narrows the table only.
- Portal (`reports/views.py`, mounted at `/reports/`): menu, report detail
  with filter form (date/program/campaign/batch/status per report), summary
  cards, table, Export CSV, print layout (`reports/report_print.html`,
  print-only CSS hides navbar/footer), save/delete/list personal filters,
  export history (super administrator sees all rows, others see their own).
  Report detail and print renderings audit `REPORT_GENERATED`; every CSV
  export creates an `ExportHistory` row and audits `REPORT_EXPORTED`.
- Audit viewer (`audit/views.py`, mounted at `/audit/`): read-only log list
  with q/action/role/entity/result/date filters and pagination, entry
  detail (old/new JSON shown scrubbed), CSV export (fixed safe column set:
  timestamp, user, role, action, entity, entity id, result, IP,
  description - old_value/new_value are NEVER exported), same
  ExportHistory + REPORT_EXPORTED audit trail. All audit routes are GET-only.
- Access: both portals allow SUPER_ADMINISTRATOR and REPORTING_AUDIT_VIEWER
  only (anonymous -> login, everyone else -> 403); reporting role remains
  read-only - tests assert 403 on every operational portal (students,
  enrollments, projects, examinations, payments, certificates, campaigns,
  programs, deliveries, team) and 405 on POSTs to read views.
- Dashboards: quick links (Report portal, Audit log, Saved filters, Export
  history) for super administrator and reporting role; phase notes updated.
- Fixed latent bug in `accounts.permissions.role_required`: it wrapped views
  with `method_decorator(sensitive_post_parameters())`, which broke plain
  function views (argument shift). It now applies
  `sensitive_post_parameters()` directly, matching Django's function-view
  decorator.
- Tests: 64 new (reports 52 + audit 12) covering aggregation for every
  report, empty datasets (all 20 reports render and export headers-only on
  a blank database), revenue rules (verified-only, rejected excluded),
  date/status/program/campaign/batch filters, invalid params, CSV shape,
  formula-injection sanitisation, export history + REPORT_EXPORTED/
  REPORT_GENERATED audit records, sensitive-field exclusion (no
  payment_proof column or filenames, no password strings, audit value
  columns never exported, secrets scrubbed as `***redacted***`), saved
  filter lifecycle with per-user privacy, and role restrictions.

### Phase 13: Public Website and UI

Status: **Complete**

- Public site in `core` (mounted at `/` before the app routes): home
  (hero, live figures band, featured programs, open internships,
  how-it-works, certificate verify strip, contact CTA), programs list +
  program detail (404 for inactive/unknown slugs), how-it-works, about,
  contact, and legal pages (privacy, terms, certificate policy, refunds).
  `core.ContactMessage` (name, email, subject, message, handled,
  created_at) with admin that blocks add permission; the contact form
  saves, flashes a success message and redirects. Every page has a
  single `<h1>` and labelled landmarks.
- `core/services.py`: `open_campaigns_qs` (published, within display
  window), `home_stats` (live counts of published programs, open
  campaigns, issued certificates - no fabricated statistics) and
  `home_context` for the home page. `core/navigation.py` derives
  breadcrumbs from the URL path (segment label map, identifier segments
  skipped, trailing identifier rendered as "Details", Home first);
  views can override via a `breadcrumbs` context variable.
- App shell in `templates/base.html` behind `{% if show_app_shell %}`:
  `aside#appSidebar` with role-scoped nav groups, `#sidebarBackdrop`,
  topbar with breadcrumb nav, role badge and account dropdown (change
  password + POST logout); anonymous visitors keep a plain wrapper.
  Provided by `core.context_processors.app_shell` (registered after the
  now processor) and `accounts.services.sidebar_groups` (groups per
  role: Overview, People, Catalogue, Campaigns & pricing, Content,
  Operations, Reports & audit, Learning/Account); dashboard quick links
  are derived from the same grouping so they never drift.
- Responsive UI (`static/css/app.css`, `static/js/app.js`): mobile
  off-canvas sidebar (toggle button with aria-expanded/aria-label,
  backdrop, Escape, link-click close, body scroll lock), loading
  indicators on submits (spinner, disable, aria-busy; skipped for GET,
  `data-no-loading` and native `form.submit()`), `data-confirm`
  confirmation dialogs on destructive actions (payment verify/reject,
  student reject/suspend, allocation revise/reject, enrollment reject,
  certificate revoke/reissue, project/question reject-archive), 6 s
  auto-dismiss alerts, unified dark card surfaces (light-card
  templates re-tinted in reports/audit) with light auth/list-group
  overrides, `pageshow` reset of stuck buttons, print stylesheet hiding
  navbar/sidebar/topbar/footer/breadcrumbs.
- Public chrome: primary nav (Home, Programs, Internships, How it
  works, About, Contact, Verify; My Dashboard for authenticated users;
  Sign in + Student Registration otherwise) and footer with Explore /
  Company / Legal columns, all `no-print`.
- Shared site branding uses the supplied CodeAxis logo in the navigation,
  footer and standalone server-error page; device-specific favicon, Apple
  touch icon and web manifest assets are linked from the shared head include.
  Manifest icon paths resolve relative to the manifest in collected static
  files. Focused layout/error tests pass (8 tests), and Django system checks
  pass; no database schema changes were needed.
- Dashboard list UX: search/filter forms + pagination that preserve
  query params on programs (q/status/branch with selected state),
  branches, question categories (q + paged at 50), my notifications
  (q filter, unread count unaffected by the filter) and the reports
  menu (q across title/description/category with an empty state),
  alongside the searchable/paginated operational lists from earlier
  phases; empty states and status badges throughout; confirmation
  dialogs and loading states on every destructive form found.
- Accessible markup: skip link, viewport meta, labelled forms
  (visually-hidden labels for search inputs), aria-labels on nav,
  breadcrumb, sidebar, pagination and pagination/landmark roles.
- Tests: 37 new (29 in `core` covering every public page, live
  figures, contact POST flow, role-specific shells for all five
  dashboard roles, anonymous shell suppression, breadcrumb derivation,
  frontend asset presence; 8 for the new search/pagination filters in
  programs, examinations, notifications and reports).
- Loading UI extension: shared Django partials for button spinner,
  skeleton screen, and top-bar progress; `CodeAxisLoading` exposes
  event-backed start/stop and skeleton/progress triggers. Existing POST
  feedback uses the shared spinner template and top-bar indicator. CSS-only
  motion honors reduced-motion preferences, with no polling or DOM observers.
  Added focused frontend component/API tests and documented usage in
  `README.md`. Verification: all 9 frontend asset tests, Django system checks,
  migration checks, and JavaScript syntax validation pass. A local browser
  probe verified all component start/stop transitions and measured a 0.02 ms
  average button start/stop cycle over 1,000 iterations. The full suite could
  not start because the existing PostgreSQL `test_codeaxis` database already
  exists; it was not deleted or reset.

### Phase 14: Security, Testing, Backups and Deployment Readiness

Status: **Complete**

- Security review sweep (all apps): confirmed server-side gating on every
  view (`RoleRequiredMixin`/`role_required`), reviewer powers limited to
  `REVIEWER_ROLES` (SUPER_ADMINISTRATOR, ADMINISTRATOR), reporting role
  limited to `REPORT_ROLES` with 403s on operational portals, object
  ownership enforced on every student endpoint (payments, projects,
  exams, certificates, notifications, enrollments), MCQ correctness
  revealed only after grading, audit log append-only with value scrubbing,
  certificate downloads admin/owner-only. Found and fixed: private files
  were linked via raw `.media.url` paths (broken in dev, publicly
  exposed if `/media/` were served) and a URL catch-all
  (`projects/<pk>/<action>/`) swallowed the `supporting/` path.
- Private media delivery: `core/files.py::protected_file_response`
  (FileResponse, attachment disposition, `nosniff`, `private, no-store`)
  behind six endpoints - `payments:proof_file`,
  `projects:submission_file`, `projects:supporting_file`,
  `enrollments:application_document` (owner student + reviewers),
  `campaigns:banner` and `core:program_thumbnail` (guarded public
  images). Templates that used `.media.url` (payment detail, allocation
  detail, my/project detail, enrollment admin detail, programs list,
  public campaign list) now link the protected endpoints; no `/media/`
  route is mounted.
- Login brute-force protection: DB-backed `accounts.LoginAttempt`
  (migration `accounts` 0003) + `accounts/security.py` (per-username and
  per-IP counters, lockout window, pruning, failure recording, generic
  error message). `RoleLoginView` checks lockout before authentication
  (no password oracle), audits `LOGIN_LOCKED` denials, records successes
  (clearing failures) and failures; already-blocked requests do not count as
  new failures or extend the lockout window. `login.html` renders a lockout
  notice. Settings/env: `LOGIN_MAX_ATTEMPTS=5`,
  `LOGIN_MAX_IP_ATTEMPTS=20`, `LOGIN_LOCKOUT_WINDOW_MINUTES=15`.
- Production settings + environment validation:
  `config/env_validation.py` (`validate_production_env` /
  `assert_production_env`, module- or dict-aware, messages name
  variables never values) enforced at the end of
  `config/settings/production.py`, covering secret strength, DEBUG,
  wildcard hosts, PostgreSQL/SMTP completeness, https CSRF origins,
  https backup upload URL (unless `BACKUP_ALLOW_INSECURE_UPLOAD`) and
  lockout integers. Hardening: HSTS incl. `include_subdomains`
  (preload opt-in), `DJANGO_TRUST_X_FORWARDED_PROTO` proxy gate,
  `SESSION_COOKIE_AGE` (12 h), `SECURE_REFERRER_POLICY=same-origin`.
- Unattended backups: `BACKUP_*` settings block (staging dir, optional
  HTTPS upload URL + bearer token, delete-after-upload, per-kind
  retention, 02:00 `Asia/Kolkata` schedule) and `core.BackupRecord`
  (migration `core` 0002). `core/backups.py` services: `pg_dump` -> gzip,
  `tar.gz` of `MEDIA_ROOT`, SHA-256 + size, streamed HTTP(S) PUT upload,
  staged file preserved on upload failure (deleted only after success),
  local retention (DB 14 d / media 30 d), error scrubbing, timezone-aware
  schedule math (02:00 IST == 20:30 UTC, proven by tests), archive
  integrity verification, secret-free status reporting.
- Backup commands: `backup_database`, `backup_media`, `backup_status`
  (`--json`), `verify_backup` (`--record`/`--file --kind`),
  `run_backup_scheduler` (`--once`, `--dry-run`). Protected health
  endpoint `GET /system/backups/status/` (super administrator only) and
  read-only `BackupRecordAdmin`.
- Real smokes performed: DB + media backups created and verified
  (`verify_backup` -> "Backup OK", matching SHA-256), `run_backup_scheduler
  --dry-run` prints `02:00 Asia/Kolkata (20:30 UTC)`, forced upload
  failure produced a FAILED record with the staged file preserved and no
  token leakage, and a full restore drill passed (empty DB <- `gunzip -c
  | psql` with identical row counts; media tar extract with identical
  SHA-256 sets; scratch DB dropped afterwards). Clean-setup verification:
  `migrate` + `check` from an empty scratch database succeeded.
- Documentation: `BACKUPS.md` (schedule incl. systemd/cron, env vars,
  manual creation, status, verification, restore procedures + executed
  restore test, retention, failure recovery, security notes),
  `DEPLOYMENT_CHECKLIST.md` (prereqs, env, gate commands, super admin,
  static/media rules, backup smoke, process management, `check --deploy`
  guidance, access-control spot checks, post-deploy verification),
  `.env.example` refreshed to the real backup/lockout/production
  variable names, README (correct backup commands, security notes,
  Operations section linking both docs, roadmap).
- Verification: `makemigrations --check` clean, `migrate` no-op on dev
  (full apply from an empty DB verified), `check` 0 issues,
  `check --deploy` under production settings shows only W021 (HSTS
  preload, deliberately opt-in), full suite **676/676 passing**.
- Tests: 76 new (10 lockout in `accounts`, 10 env validation in
  `config`, 27 backup services/commands/schedule/verification in `core`,
  29 private-file access tests across payments, projects, enrollments,
  campaigns and core).

## Known Bugs

None currently known.

## Database Migrations

Applied: `accounts` 0001-0003, `audit` 0001, `campaigns` 0001,
`certificates` 0001-0002, `core` 0001-0002, `enrollments` 0001,
`examinations` 0001-0002, `notifications` 0001, `payments` 0001,
`programs` 0001, `pricing` 0001, `projects` 0001-0002, `reports` 0001,
`students` 0001, plus built-in `contenttypes`, `auth`, `admin`,
`sessions`.

## Test status

1047/1047 passing (`python manage.py test --noinput`).

## Notes

- Opencode must update this file at the end of every completed phase.
- Branding assumption: `AGENTS.md` defines the brand as **CodeAxis**; parts of
  `CODEAXIS_MASTER_SPEC.md` still say "CoderZone" from an earlier draft.
  CodeAxis branding is used for all new files.
- Dependencies are pinned in `requirements.txt`; install with
  `pip install -r requirements.txt` inside the existing `myenv`.

## Post-Phase 14: Query Management

Status: **Implemented**

- Added the Super Administrator-only Query Management dashboard section using
  the existing `core.ContactMessage` model and `core_contactmessage` table;
  no model or migration changes were made. The section supports message search,
  reply-status filtering, paginated listing and query inspection.
- Replies validate the saved contact email, use Django's configured email
  backend, and are reported successful only when it confirms one message sent.
  Delivery failures are logged and shown to the administrator without marking
  the query handled. Confirmed POST-only deletion and successful replies are
  recorded in the audit log.
- Added focused workflow/access tests and ran the full test suite, Django
  checks and migration checks against a separate verification database; the
  existing test and application databases were not reset or deleted.

## Post-Phase: Ambassador Program (ambassador_guide.md)

Status: **Implemented**

- New reusable app `ambassadors` with models (`AmbassadorProfile`,
  `AmbassadorProgramConfig`, `Referral`, `RewardTransaction`,
  `WithdrawalClaim`, `AmbassadorCertificate`), authoritative reward policy
  (`policy.py`), services for registration, referral attribution, idempotent
  reward processing, ledger, withdrawals and milestone certificates,
  views/urls for public pages, ambassador dashboard and manager dashboard,
  admin, and a 56-test suite covering every reward boundary in the guide.
- Reward rules (single source in `ambassadors/policy.py`): Student Ambassador
  1-5 → ₹0 + one-time ₹500 milestone bonus at exactly 5; 6-20 → ₹30; 21+ →
  ₹50; certificate eligible at 6. Other Ambassador 1-20 → ₹50; 21+ → ₹80.
- New roles `AMBASSADOR` and `AMBASSADOR_MANAGER` added to `accounts.User.Role`
  with group migration, dashboard routing, sidebar navigation and
  server-side authorization on every ambassador/manager view.
- Student registration accepts an optional referral code with server-side
  validation and attribution; homepage ambassador banner and program-info
  page added.
- Ambassador registration category is assigned server-side from the
  certificate-eligibility answer: Yes → Student Ambassador, No → Other
  Ambassador. Existing reward rules are unchanged.
- Ambassador card tables now inherit their card surface, with consistent
  foreground colors in normal, hover and active states.
- Reward processing is idempotent (keyed on referral attribution and ledger
  transactions) and hooked into payment verification, project approval and
  exam grading so a referral is credited exactly once when all milestones
  complete; reward failures are isolated from the parent workflow.
- Ambassador milestone certificate reuses the existing ReportLab/Pillow/QR
  rendering stack with its own model and public verification endpoint
  (the intern `Certificate` model requires a non-null enrollment FK).
- Verified: `makemigrations --check` clean, `manage.py check` 0 issues,
  full suite **759/759 passing** including 56 new ambassador tests.

## Post-Phase: AI Tools Suite (tools_suit.md)

Status: **Complete** (Phase 7 of 7 complete)

### Phase 1: Audit, app skeleton, navbar and landing page

- New reusable app `ai_tools` registered in `INSTALLED_APPS` and mounted at
  `/ai-tools/` via `config.urls`. No models or migrations (guest tools must
  not create persistent records in this phase).
- `ai_tools.tools` registry: single source of truth for tool metadata
  (name, icon, description, benefit, availability, meta description) so new
  tools can be added without restructuring the app.
- Public landing page `ai_tools/landing.html` with responsive Bootstrap
  cards for all five tools, scoped CSS in
  `ai_tools/static/ai_tools/ai_tools.css`, empty-state handling, and SEO
  meta description + canonical URL.
- Dedicated scaffold pages for all five tools (ATS Resume Checker, Resume
  Analyzer, Career Roadmap, Internship Readiness, CGPA Calculator) with
  breadcrumb, availability badge, real explanatory content and working
  internal links; interactive backends arrive in phases 2-6.
- Navbar: one new `AI Tools` item in `templates/base.html` (desktop and
  mobile collapse) using Django URL reversing; no other navbar items or
  role navigation changed.
- Tests: 9 new tests in `ai_tools/tests/test_landing.py` covering public
  access, tool-card links (no dead links), per-tool page rendering, meta
  descriptions, login link on the readiness page, and preservation of all
  existing navbar links.
- Verified: `manage.py check` 0 issues, `makemigrations --check` clean,
  full suite **770/770 passing** (761 pre-existing + 9 new).

### Phase 2: ATS Resume Checker

- New dependencies (pinned in `requirements.txt`): `pypdf==6.1.1` (PDF text
  extraction) and `python-docx==1.2.0` (DOCX extraction). Both are free,
  open-source, pure-Python libraries; no AI API key is required.
- `ai_tools.services.resume_parser`: secure in-memory extraction. Validates
  extension, magic bytes (`%PDF` / `PK`), rejects empty, encrypted,
  macro-bearing and unreadable documents with user-safe messages. Never
  writes uploads to disk, media storage or the database; caps extracted
  text at 100k characters; parses DOCX tables as text lines.
- `ai_tools.services.ats_scoring`: deterministic, documented scoring
  engine. Components (0-100 each) with fixed overall weights - ATS
  compatibility 0.20, formatting 0.15, skills 0.25, keywords 0.15,
  experience 0.15, education 0.10 - each with a written explanation.
  Reports detected skills, weak/missing keywords, missing sections,
  parsing warnings and prioritised suggestions. Explicitly labelled as a
  CodeAxis estimate, not an employer ATS score. No role-specific claims
  for general scans.
- `ai_tools.services.rate_limits`: cache-backed hourly per-IP limit for
  public uploads (`AI_TOOLS_UPLOAD_RATE_LIMIT`, default 10/hour).
- Settings: `AI_TOOLS_UPLOAD_MAX_BYTES` (default 5 MB),
  `AI_TOOLS_UPLOAD_RATE_LIMIT`, and optional `AI_PROVIDER` / `AI_API_KEY`
  / `AI_MODEL` placeholders (default provider `none` - rules engines only).
- `ATSResumeUploadForm` validates type and size; the guest view processes
  the upload fully in memory, renders scores/suggestions, and never
  persists files, extracted text or reports. Unexpected errors are mapped
  to a generic message (no stack traces to guests).
- Results page shows overall + per-component scores, explanations,
  detected skills, keyword gaps, missing sections, suggestions, warnings
  and a privacy note; links to the Resume Analyzer.
- Tests: 26 new tests in `ai_tools/tests/test_ats_checker.py` covering
  valid PDF/DOCX extraction, unsupported/malformed/empty/oversized
  rejection, deterministic scoring, weight sum, component bounds, no
  database records after guest scans, no media-root writes, rate limiting
  and filename non-echo.
- Verified: `manage.py check` 0 issues, `makemigrations --check` clean,
  `ai_tools` suite **35/35 passing**.

### Phase 3: AI Resume Analyzer

- `ai_tools.services.role_profiles`: configurable profiles for the five
  initial roles (Python Developer, Java Developer, Data Analyst, Cloud
  Engineer, DevOps Engineer) with required/preferred skills, experience
  keywords, portfolio project ideas, certification pointers and program
  keywords. New roles are added as dictionary entries only.
- `ai_tools.services.resume_analysis`: rule-based analysis. Role match
  (0-100) = required coverage 40 + preferred 25 + experience relevance 15
  + project evidence 10 (+ JD keyword coverage 10 when supplied; the JD
  points are redistributed when absent so the scale stays comparable).
  Wording uses "not demonstrated in the provided resume" rather than
  claiming a student lacks a skill. Overall resume score reuses the ATS
  engine output (no double-counting).
- Star priorities (1-5) use a documented mapping
  (`importance*2 + gap_severity*2 + actionable + JD-relevant` with fixed
  thresholds); each rating includes a written explanation. Priority
  indicates recommended action priority, not hiring probability.
- `ai_tools.services.program_matching`: reads only active
  `programs.Program` rows, matches role keywords and actual skill gaps,
  links via `core:program_detail` reversing; never invents programs,
  prices or offers; falls back to free next steps when nothing matches.
- `ai_tools.services.ai_provider`: optional provider seam
  (`AI_PROVIDER`/`AI_API_KEY`/`AI_MODEL`, default `none`). Disabled by
  default; `enhance_analysis` returns None so the rules engine always
  serves the request; no paid service is contacted. Resume text would
  only be sent when a provider is explicitly enabled (future work).
- `ResumeAnalyzerForm` (resume + role + optional experience level and job
  description, JD capped at 8000 chars); guest view reuses the same
  in-memory parse/rate-limit/privacy guarantees as the ATS checker.
- Results page: overall score, role-match estimate, strengths, gaps,
  keyword suggestions, star-priority next steps, portfolio projects,
  certification options, real program recommendations or free steps,
  ATS component breakdown, and disclaimers.
- Tests: 24 new tests in `ai_tools/tests/test_resume_analyzer.py`
  covering all five roles, missing-skill detection, JD matching, stable
  normalisation, star bounds, no fabricated programs, provider fallback
  and guest non-persistence.
- Verified: `manage.py check` 0 issues, `makemigrations --check` clean,
  `ai_tools` suite **59/59 passing**.

### Phase 4: Career Roadmap Generator

- `ai_tools.services.roadmap_templates`: structured stage templates for
  the five initial roles (DevOps includes the 12-stage sequence from the
  spec). Every stage carries what-to-learn, why it matters, practice
  tasks, a suggested project and completion criteria; optional
  certification strings only reference CodeAxis "if configured" (never
  fabricated external links).
- `ai_tools.services.roadmap_generator`: rules-based adaptation to level
  (beginner/intermediate/advanced skip 0/1/2 foundation stages) and daily
  study minutes (15-600, clamped). Stage weeks scale from relative
  weights and intensity vs a 60 min/day baseline; total weeks clamped to
  1-104. Optional target-completion weeks produce an honest overrun or
  fit note. No AI API required.
- Guests generate and preview roadmaps for free with no database rows.
- Optional authenticated persistence: new model `ai_tools.SavedRoadmap`
  (user FK with cascade, JSON payload snapshot, completed-stage tracking,
  index on user+updated_at). Migration `ai_tools.0001_initial`.
  Server-side regeneration on save (posted payload is not trusted).
  Owner-only list/detail/delete/toggle-stage views with `login_required`
  and `get_object_or_404(..., user=request.user)` ownership checks;
  cross-user access returns 404. Private pages set `noindex`.
- Tests: 26 new tests in `ai_tools/tests/test_roadmap.py` covering all
  five templates, level skipping, time clamping, intensity scaling,
  target overrun/fit notes, guest preview without persistence, login
  redirects, owner-only detail/list/delete and stage toggling.
- Verified: `manage.py check` 0 issues, migration applies cleanly,
  `ai_tools` suite **85/85 passing**.

### Phase 5: Internship Readiness Score

- `ai_tools.services.readiness_scoring`: weighted engine using the
  specified weights (resume 0.20, skills 0.25, assessments 0.20,
  projects 0.20, certifications 0.10, profile completion 0.05). Each
  component scores 0-100 from verified CodeAxis data only:
  - Skills and assessments from graded `ExamAttempt` rows (never claimed
    profile skills).
  - Projects from `ProjectAllocation` approval rate plus marks percentage
    on approved `ProjectSubmission` rows.
  - Certifications from live `Certificate` rows (VALID/EXPIRED).
  - Profile completion from actual `StudentProfile` fields filled.
  - Resume stays unassessed until a consented saved-report workflow
    exists (guest scans are never stored).
- Components without qualifying evidence are marked `assessed=False`
  with explanations; the overall score is the weighted average of
  assessed components only, with unassessed weight reported and
  re-normalised - no silent zero or full marks.
- Improvement steps sorted by theoretical weighted upside (no arbitrary
  bonus points). Recalculation is dynamic on each request.
- View restricted with `role_required(STUDENT)`; personal results are
  only computed for `request.user` (no cross-user identifiers in the
  URL). Non-students receive 403; anonymous users are redirected to
  login.
- Tests: 16 new tests in `ai_tools/tests/test_readiness.py` covering
  weight constants, exact weighted calculations, boundary 0/100
  percentages, unassessed handling, recalculation after new evidence,
  cross-user isolation, role enforcement and improvement-point
  derivation. Landing tests updated for the authenticated readiness page.
- Verified: `manage.py check` 0 issues, `ai_tools` suite **101/101
  passing**.

### Phase 6: CGPA Calculator Suite

- `ai_tools.services.cgpa_calculator`: exact `Decimal` arithmetic for all
  conversions; rounding only at display time. Functions:
  `cgpa_to_percentage`, `percentage_to_cgpa`, `semester_gpa` (credit-
  weighted SGPA), `overall_cgpa` (credit-weighted cumulative CGPA across
  semesters), `target_cgpa` (solves required average over remaining
  credits), plus `get_conversion_preset` and `CGPAError` for user-safe
  validation errors. Institution rules are selectable presets
  (multiplier 9.5/10, divisor 10, custom) - no single universal
  conversion is asserted anywhere.
- Five forms appended to `ai_tools/forms.py` (`CgpaToPercentageForm`,
  `PercentageToCgpaForm`, `SemesterGpaForm`, `OverallCgpaForm`,
  `TargetCgpaForm`): range validation (CGPA/GPA 0-10, percentage 0-100),
  positive credits, dynamic subject/semester rows (up to 10/8), custom
  multiplier/divisor required only when that rule is chosen, and
  non-field errors for missing rows.
- Five public calculator views under `ai-tools/cgpa-calculator/`
  (`cgpa_to_percentage_view`, `percentage_to_cgpa_view`,
  `semester_gpa_view`, `overall_cgpa_view`, `target_cgpa_view`) - all
  login-free, POST results rendered inline with the exact formula,
  explanation and results; no data persisted.
- Templates: shared `cgpa_base.html` shell (breadcrumb, intro, cross-
  links to sibling calculators), rewritten `cgpa_calculator.html` hub
  listing all five calculators with formula notes, plus one template per
  calculator. Dynamic rows and custom-rule toggles via small vanilla JS;
  server remains the source of truth for validation.
- `target_cgpa` notes honestly when a target is unreachable (required
  average > 10) or already exceeded (clamped to 0 with explanation).
- Tests: 34 new tests in `ai_tools/tests/test_cgpa.py` covering decimal
  precision, inverse conversions, out-of-range rejection, custom rule
  requirements, preset lookup, credit-weighted SGPA/CGPA vs simple
  average, zero/empty credit rejection, target math (achievable,
  unreachable, already-exceeded), all page renders with meta
  descriptions, POST results, form errors and no-login access.
- Verified: `manage.py check` 0 issues, `makemigrations --check` clean,
  `ai_tools` suite **135/135 passing**.

### Phase 7: Final security and regression review

- Full regression suite executed: **896/896 passing** (761 pre-existing
  + 135 new `ai_tools` tests); `manage.py check` 0 issues;
  `makemigrations --check` clean.
- Changed-file review: diffs limited to `config/settings/base.py` (new
  `AI_TOOLS_*` / `AI_*` env settings), `config/urls.py` (one include),
  `templates/base.html` (one navbar item), `requirements.txt` (two
  pins) plus the new `ai_tools/` package. No existing feature,
  migration or view modified.
- Privacy review: no guest path writes uploads, extracted text, scores
  or reports - no `open()`/`default_storage`/`.save()` on upload data
  anywhere in `ai_tools`; the only `.save()` is the authenticated
  user's own `SavedRoadmap`. Secrets (`AI_API_KEY`) are read from
  environment only and never rendered, logged or sent to the browser.
- Dependencies: `pypdf==6.1.1` and `python-docx==1.2.0` installed and
  pinned; both pure-Python, offline processing, no API keys.
- URLs/templates verified: all 16 `ai-tools` routes resolve
  (landing, 5 tools, 5 CGPA calculators, roadmap save/list/detail/
  delete/toggle); every page rendered in tests with meta descriptions
  where required; personal pages remain `noindex`.
- Documentation: new `docs/ai-tools.md` covering setup, environment
  variables, migrations, testing, scoring rules, limitations and
  future AI integration.
- No external AI API key is required to run any tool.

---

## Feature: Team Greetings & Announcements

Source of truth: `greetings.md`. Isolated app `team_announcements`; existing
workflows untouched.

### Feature Phase 1: Architecture analysis and implementation plan

Status: **Complete**

- Audited auth/roles (`accounts.models.User` TextChoices, 8 roles; no dynamic
  role table — role targeting reads `User.Role.choices` at runtime), Super
  Admin surface (`sidebar_groups`, `RoleRequiredMixin` / `super_administrator_required`),
  audit (`audit.services.log_audit`), media (`protected_file_response`,
  no UUID helper yet), lifecycle pattern (campaign on-read status), tests
  (plain `TestCase` + `override_settings(MEDIA_ROOT)`).
- No pre-existing announcement/greeting/popup code — no conflicts.
- Plan: new isolated `team_announcements` app; free-text occasion; UUID
  image uploads under `media/team_announcements/`; three targeting modes;
  DRAFT/SCHEDULED/ACTIVE/EXPIRED derived on read; recipient dismissal via
  `AnnouncementRecipient`; audit reuses `AuditLog`; async dashboard feed.

### Feature Phase 2: Database models, relationships, indexes and migrations

Status: **Complete**

- Created app `team_announcements` (`apps.py`, `models.py`, `utils.py`,
  `admin.py`, `migrations/`).
- Registered in `config/settings/base.py` `INSTALLED_APPS`.
- **`TeamAnnouncement`**: free-text `occasion` (no choices); title/message/
  subtitle/CTA; `image` with UUID `upload_to` (`team_announcements/…`);
  `display_style` POPUP/CARD/BANNER; `targeting_mode` ALL/ROLES/INDIVIDUALS/
  ROLES_AND_INDIVIDUALS; `target_roles` JSON list of role keys (dynamic,
  schema-free for new roles); `target_users` M2M; timezone-aware
  `start_at`/`expires_at`; `status` DRAFT/SCHEDULED/ACTIVE/EXPIRED;
  `priority`, `is_dismissible`, `internal_notes` (admin-only);
  `created_by` SET_NULL. Constraints/indexes: window check
  (`start_at <= expires_at`), status+window index, display_style+status,
  priority+status.
- **`AnnouncementRecipient`**: per-user `dismissed_at`/`first_seen_at`,
  unique `(announcement, user)`, indexes on user/announcement + dismissed_at.
  CASCADE with announcement; does not touch unrelated user data.
- **`team_announcements/utils.py`**: `announcement_image_upload_to` UUID
  rename; allowed extensions and 5 MB constant (validation expands in
  Feature Phase 3).
- Migration: `team_announcements/migrations/0001_initial.py` (create both
  models, indexes, constraints). Applied cleanly.
- Verification: `makemigrations --check` clean, `migrate` OK,
  `manage.py check` 0 issues, regression sample
  (`accounts.tests.test_auth`, `core.tests`) **79/79 OK** with `--keepdb`.

### Feature Phase 3: Secure image upload and validation

Status: **Complete**

- `team_announcements/services.py`: `validate_announcement_image()` enforces
  allowed extensions (`.jpg/.jpeg/.png/.webp`), 5 MB server-side max,
  declared content-type allow-list, extension↔MIME consistency, magic-byte
  sniffing (JPEG/PNG/RIFF+WEBP), and a full Pillow `verify()` + `load()` pass
  so corrupt/malformed/zip-disguised files are rejected. Raises user-safe
  `AnnouncementImageError` (a `ValidationError`).
- `team_announcements/utils.py`: UUID `upload_to` (`team_announcements/<uuid4>.<ext>`);
  original/path-traversal filenames never retained; unknown extensions fall
  back to `.jpg` after validation has already rejected them at the form layer.
- `team_announcements/forms.py`: `TeamAnnouncementForm` wires
  `clean_image` → `validate_announcement_image`, free-text `occasion`
  (datalist suggestions, never choices), dynamic role choices from
  `User.Role` excluding STUDENT/AMBASSADOR, targeting-mode cross-field
  validation, and required title/message/occasion/start/expiry checks.
- Tests: 22 new tests in `team_announcements/tests.py` — JPG/JPEG/PNG/WEBP
  accepted; GIF/PDF content-type/extension mismatch/magic mismatch/malformed/
  empty/oversized/zip-disguised rejected; UUID rename + path-traversal name
  safety + uniqueness of generated paths + model field wiring.
- Verification: `team_announcements` suite **22/22 OK**, `manage.py check`
  0 issues, `makemigrations --check` clean; manual shell check confirmed
  `team_announcements/<32-hex>.png` storage name for an `../../evil-name.png`
  upload.

### Feature Phase 4: Super Administrator permissions and management views

Status: **Complete**

- **Views** (`team_announcements/views.py`), all gated by
  `RoleRequiredMixin.allowed_roles = (SUPER_ADMINISTRATOR,)`:
  `AnnouncementListView` (stats cards + status/style/search filters,
  page size 20), `AnnouncementCreateView` (saves as DRAFT, audit
  `ANNOUNCEMENT_CREATED`), `AnnouncementUpdateView` (audit with old/new
  values), `AnnouncementDetailView` (recipient-style preview, targeting
  summary, lifecycle actions, audit trail, delete card),
  `AnnouncementPublishView` (publish / schedule / unpublish with audit),
  `AnnouncementDeleteView` (POST-only; audit before delete so history
  survives), `announcement_image` (role-checked private image stream via
  `protected_file_response`).
- **URLs** (`team_announcements/urls.py`, `app_name="team_announcements"`,
  included from `config/urls.py`):
  `/super-administrator/team-announcements/` (+ `create/`, `<pk>/`,
  `edit/`, `publish/`, `delete/`) and `/announcements/image/<pk>/`.
- **Templates**: `announcement_list.html`, `announcement_form.html`
  (sectioned Content/Occasion/Image/Recipients/Scheduling/Display +
  live text preview + client image preview; server remains source of
  truth), `announcement_detail.html` (preview, details, lifecycle,
  audit history, confirmed delete).
- **Navigation**: Super Admin sidebar Support group now includes
  “Team greetings & announcements” (`accounts/services.py`); breadcrumb
  segment labels added (`core/navigation.py`).
- **Form UX**: timezone-aware `datetime-local` widgets
  (`_LocalDateTimeInput`); free-text occasion with datalist suggestions;
  dynamic role choices; targeting-mode cross-field validation.
- **Model helpers**: `target_role_labels`, `targeting_summary`.
- Tests: 13 new tests in `team_announcements/tests_phase4.py` —
  login redirect, non-super-admin 403 on list/create/delete, super-admin
  list/detail 200, sidebar link only for super admin, create draft +
  audit, invalid date range rejected, role-mode requires roles, update +
  audit, delete preserves audit + POST-only, publish/schedule actions,
  list stats/filters.
- Verification: `team_announcements` **35/35 OK**, regression sample
  (`accounts.tests.test_auth`, `core.tests`) **79/79 OK**,
  `manage.py check` 0 issues, `makemigrations --check` clean.

### Feature Phase 5: Dynamic recipient targeting

Status: **Complete**

- **Services** (`team_announcements/services.py`):
  - `eligible_authorities()` — live queryset of active authority accounts
    (`is_active` + `account_status=ACTIVE`), excluding STUDENT and
    AMBASSADOR per project policy.
  - `eligible_role_choices()` — role list read from `User.Role.choices`
    at call time (new roles appear without code/schema changes).
  - `resolve_recipients(announcement, at=None)` — evaluated at
    publication/display time against the live User table (not a creation
    snapshot). Supports ALL / ROLES / INDIVIDUALS /
    ROLES_AND_INDIVIDUALS; ignores stale role keys safely; `.distinct()`
    prevents duplicate recipients on combined targeting.
  - `recipient_count()`, `user_is_recipient()` helpers.
- **Form**: `target_users` queryset and `target_roles` choices both come
  from the eligibility helpers; posting a student/inactive PK as an
  individual is rejected server-side; ALL mode clears role/individual
  selections.
- **Detail view/template**: shows “Resolved right now” count plus a
  sample of the live-resolved recipient list (first 50).
- Tests: 18 new tests in `team_announcements/tests_phase5.py` —
  eligibility exclusion (student/ambassador/inactive/suspended), dynamic
  role choices parity with `User.Role`, all/role/multi-role/individual/
  combined targeting, deduplication, newly eligible authority included
  without re-save, newly registered role honoured, stale role key ignored,
  inactive individual excluded, `user_is_recipient`, empty combined
  targeting, form queryset/choice exclusions, student PK rejected,
  ALL mode clears selections.
- Verification: `team_announcements` **53/53 OK**, regression sample
  **79/79 OK**, `manage.py check` 0 issues, `makemigrations --check` clean.

### Feature Phase 6: Lifecycle — draft, scheduled, active, expired

Status: **Complete**

- **Services** (`team_announcements/services.py`), all timezone-aware with
  injectable `at` (campaign pattern; no background cron required):
  - `calculate_announcement_status()` — DRAFT is sticky (only explicit
    publish/schedule leaves it); published items derive
    SCHEDULED (`at < start_at`), ACTIVE (`start <= at < expires`),
    EXPIRED (`at >= expires_at`). Window is half-open; exact expiry
    boundary counts as expired.
  - `refresh_announcement_status()` — persists a changed status.
  - `refresh_all_announcement_statuses()` — bulk `UPDATE`s for all
    non-draft rows; drafts never auto-activate.
  - `is_active_at()`, `visible_announcements_for(user, at=…,
    display_style=…, include_dismissed=…)` — ACTIVE + in-window +
    live recipient targeting; anonymous sees nothing.
- **Views**: list view and detail view call refresh on read so a
  scheduled announcement activates and an expired one disappears with no
  operator action and no browser timer. Create always forces DRAFT.
  Update re-derives status after date edits. Image endpoint now requires
  recipient membership (super admin may always preview).
- Tests: 17 new tests in `team_announcements/tests_phase6.py` — sticky
  drafts, scheduled/active/expired calculations, start/expiry boundaries,
  refresh persistence, bulk refresh skips drafts, auto-activate and
  auto-expire on read, visibility (draft/scheduled/expired hidden;
  targeting + anonymous + style filter), list-view stale-status refresh,
  invalid date range rejected.
- Verification: `team_announcements` **70/70 OK**, regression sample
  **79/79 OK**, `manage.py check` 0 issues, `makemigrations --check` clean.

### Feature Phase 7: Recipient dashboard popup, card, banner (async)

Status: **Complete**

- **Services** (`team_announcements/services.py`):
  - `DASHBOARD_FEED_LIMITS` — POPUP 1, CARD 6, BANNER 3 (predictable payload).
  - `dashboard_feed_payload(user, at=…, include_dismissed=…)` — groups
    live `visible_announcements_for` results by display style; anonymous
    users get empty lists for every style.
- **Endpoint** `GET /announcements/dashboard/`
  (`team_announcements:dashboard_feed`, `@require_GET`): JSON with
  server-rendered HTML fragments per style (`popups` / `cards` /
  `banners`). Lifecycle refresh + targeting run inside the payload path.
  Anonymous → empty arrays with HTTP 200 (no leak, no redirect loop).
- **Templates** `templates/team_announcements/feed_{popup,card,banner}.html`:
  Bootstrap modal popup (close only when `is_dismissible`), responsive
  card, 16:9 banner row; CTA links, occasion badge, `loading="lazy"`
  images via the protected image stream URL.
- **Dashboard injection** (`templates/accounts/dashboard.html`): three
  hidden slots (`#announcementBanners`, `#announcementCards`,
  `#announcementPopups`) + deferred `static/js/announcements.js`.
  Shell HTML never embeds announcement content (progressive load).
- **Client** `static/js/announcements.js`: fetch after DOM ready, inject
  fragments, show first popup on next animation frame (after shell paint),
  localStorage "seen" key so a dismissed popup is not re-shown every load,
  card/banner dismiss buttons hide for this session (server dismissal
  lands in Phase 8). Fetch failures stay silent — dashboard remains usable.
- **CSS** (`static/css/app.css`): occasion badge, card/banner/popup media
  with `object-fit: cover` + fixed aspect ratios (layout shift guard),
  mobile banner stacking under 768px.
- Tests: 15 new tests in `team_announcements/tests_phase7.py` — payload
  grouping/limits/targeting/student exclusion, endpoint fragments +
  anonymous empty + CTA/image URL, dashboard slots/script present, shell
  does not embed live announcement titles, slots start `hidden`.
- Verification: `team_announcements` **85/85 OK**, regression sample
  **79/79 OK**, `manage.py check` 0 issues, `makemigrations --check` clean.

### Feature Phase 8: Dismissal tracking and audit logging

Status: **Complete**

- `AnnouncementRecipient` tracks first-seen and individual dismissal state;
  dismissal is idempotent and does not change other recipients or delete the
  announcement.
- The dismissal service now rejects announcements that are draft, scheduled,
  or expired, even when called directly instead of through the dashboard.
  The protected image endpoint likewise permits recipients only during the
  active lifecycle window; Super Administrators retain preview access.
- Creation, updates, scheduling, publication, unpublishing, deletion, and
  recipient dismissal use the existing `audit.log_audit` infrastructure.
  Django Admin access to the feature is read-only and restricted to Super
  Administrators so writes remain on the audited management flow.
- Tests cover independent/idempotent dismissal, endpoint permissions, audit
  entries, inactive lifecycle rejection, and image access boundaries.

### Feature Phase 9: Responsive image optimization and progressive loading

Status: **Complete**

- Dashboard image URLs request an on-demand WebP rendition, resized within
  1280×720 and cached for one hour. Original uploaded images remain unchanged;
  management previews continue to use the original.
- Upload validation rejects images exceeding the 20-megapixel processing
  limit in addition to the 5 MB file-size limit. The dashboard rendition
  independently checks the limit before decoding.
- Optimized dashboard images remain recipient-authorized and use private,
  no-store response headers. Existing lazy loading, explicit image
  dimensions, responsive banner/card layout, and asynchronous feed loading
  are preserved.
- Tests verify rendition format/dimensions, original-image preservation,
  endpoint headers, and the dashboard's optimized image URL.

### Feature Phase 10: Comprehensive automated tests

Status: **Complete**

- Focused announcement suite covers models, upload validation, Super
  Administrator permissions and CRUD, live targeting, lifecycle, dashboard
  feed rendering, dismissal, audit logging, and optimized image delivery.
- Final result: **118/118 announcement tests passed**.

### Feature Phase 11: Existing functionality regression review

Status: **Complete**

- `accounts.tests.test_auth` and `core.tests` passed with the feature enabled.
- `manage.py check` reported no issues; `makemigrations --check --dry-run`
  reported no model/migration drift.
- Existing announcement migration `0001_initial` is applied. No schema change
  was needed for lifecycle access checks or image rendition delivery.

### Feature Phase 12: Final implementation report

Status: **Complete**

- The module is integrated through the Super Administrator portal and existing
  role dashboards. Existing authentication, role, audit, and dashboard
  infrastructure are reused; no existing data or migrations were reset.

### Publish action compatibility fix

- Lifecycle POST handling normalizes action labels and accepts publish/return
  action aliases. When the submit button value is omitted, Draft announcements
  default to Publish and Scheduled/Active announcements default to Return to
  draft, matching the available primary lifecycle action. Invalid or absent
  actions for other states now receive a clear message without changing data.
- Added regression coverage for saving an edited priority and then publishing
  with an omitted submit value, and for the legacy “Publish now” action label.

---

## Feature: Certification Payment Email & Admin Manual Notification System

Source of truth: `payment-notification.md`. Additive, backward-compatible
enhancement; no existing workflow was removed or reset.

### Feature Phase 1: Root cause investigation

Status: **Complete**

- Investigated why the certification payment request email was never sent.
  Root cause: the `CERTIFICATION_PAYMENT` workflow event did not exist -
  `examinations.services.submit_attempt` only emitted `EXAMINATION_RESULT`,
  `PAYMENT_INSTRUCTIONS` fired lazily in `get_or_create_payment()`, and
  `certificate_eligibility()` ran only at issuance time. No code path
  evaluated the "project approved AND exam passed AND payment still due"
  combination outside certificate issuance.

### Feature Phase 2: Eligibility, QR and send services

Status: **Complete**

- `certificates/services.py`: added `PAYMENT_DUE_STATUSES`,
  `certification_payment_eligibility()` (reuses `certificate_eligibility()`
  helpers - student active, enrollment ACTIVE/COMPLETED, approved project,
  passed exam, payment due, no live certificate) and
  `certification_payment_eligible_queryset()` for the admin list.
- `payments/services.py` (`payment-notification` block):
  `configured_payment_qr_url()` (env `PAYMENT_QR_IMAGE_URL` with inline `#`
  comments stripped), `resolve_payment_qr_image()` (static asset via the
  staticfiles finders, else http(s) download with a 10 s timeout) and
  `_qr_as_png()` (Pillow validates and normalises to real PNG bytes);
  `PaymentQRImageError(ValueError)` carries a user-facing reason.
  `_certification_payment_context()` supplies all dynamic values (student
  name/email, enrollment number, program/batch, project title, exam title
  and percentage, snapshot price + currency, payment page URL, configured
  instructions). `send_certification_payment_email()` re-checks eligibility
  server-side, attaches `codeaxis_payment_qr.png`, dedupes automatic sends
  on an existing SENT delivery row, raises `ValueError` for administrator
  sends (never a false success) and never raises for automatic sends.
  `maybe_send_certification_payment_email()` re-fetches committed state,
  fires only while `payment_status == PENDING`, and is idempotent.
- Email content includes the student's registered email in both the
  plain-text fallback (`_certification_payment_message`) and the managed
  template (Feature Phase 4 migration), per payment-notification.md.

### Feature Phase 3: Triggers, admin UI and models

Status: **Complete**

- `notifications`: `CERTIFICATION_PAYMENT` event choice;
  `EmailDeliveryLog.enrollment` FK (related_name `email_delivery_logs`),
  `sending_method` (AUTOMATIC/MANUAL), `initiated_by`, index on
  (event, enrollment).
- `notifications/services.py`: `WorkflowEvent.CERTIFICATION_PAYMENT`;
  `emit_workflow_event()` accepts `enrollment` / `sending_method` /
  `initiated_by` kwargs (recorded on the delivery log);
  `retry_email_delivery()` CERTIFICATION_PAYMENT branch re-runs the full
  email (QR re-attached, `allow_duplicate=True`) instead of a short
  re-send notice, and marks the original row FAILED on error.
- Automatic triggers via `transaction.on_commit()` in
  `examinations.services.submit_attempt` (only when the attempt passed)
  and `projects.services.approve_submission` - both wrapped so a
  notification problem can never break quiz grading or project approval.
- Administrator manual panel (SUPER_ADMINISTRATOR only, server-side):
  `/notifications/certification-payments/` list (eligibility from
  `certification_payment_eligibility`, search + eligibility/email-status/
  program filters) with POST-only send (`CertificationPaymentSendView`,
  success/error messages, `CERTIFICATION_PAYMENT_EMAIL` audit) and a
  per-enrollment delivery history page; sidebar entry + breadcrumb label.
- Templates `certification_payment_list.html` and
  `certification_payment_history.html`; `accounts.services` sidebar and
  `core.navigation` labels updated.

### Feature Phase 4: Migrations, tests and verification

Status: **Complete**

- Migrations: `notifications/0006_emaildeliverylog_enrollment_and_more`
  (schema), `notifications/0007_certification_payment_email_template`
  (active CERTIFICATION_PAYMENT EmailTemplate with QR/price/enrollment
  copy) and `notifications/0008_certification_payment_registered_email`
  (surgical insert of the registered-email line into the template text and
  HTML bodies; preserves administrator edits). All applied; no applied
  migration was edited or reset.
- Test suite `notifications/tests_certification_payment.py` - 29 tests:
  automatic send after quiz (log + notification + QR attachment),
  independence of the quiz result email, quiz email surviving a QR
  failure, no payment email without a project / with an unapproved
  project / after payment verification, project approval triggering the
  email when the exam already passed (ORM-fixture because the assignment
  service requires an approved project), approval alone not sending,
  duplicate suppression, QR resolver (static PNG bytes, real attachment
  with PNG magic bytes), missing/invalid QR reported without sending,
  dynamic content (price from the enrollment snapshot, registered email,
  payment page URL), manual send/resend with audit, manual eligibility
  re-check (DENIED audit + message), no payment record created by a send,
  failed-notification retry, delivery-panel retry re-sending the full
  email with the QR, permissions (403 for admin/student, login redirect
  for anonymous), list filters/search, history page, sidebar visibility.
- Verification: focused suite 29/29 OK; full suite **1047/1047 OK**;
  `makemigrations --check` clean; `migrate` applies 0008;
  `python manage.py check` 0 issues.

### Certificate PDF templates and dual-format downloads

Status: **Complete**

- `certificates.CertificateTemplate` now supports an optional validated,
  one-page PDF background, JSON-based dynamic field/image layout, and built-in
  PDF font family/style/size settings. Uploaded PDF names use random storage
  paths; layout values are bounded and validated before rendering.
- The Academic & Content Manager template form configures text positions,
  field font sizes/alignment, logo/signature/QR placement, font settings and
  colors. Protected sample PDF/JPG previews do not issue certificates.
- Issuance uses the existing eligibility, numbering, QR, notification, and
  audit workflow. It overlays dynamic values and images on the original PDF,
  stores the final PDF, then derives and stores a 300-DPI JPG from that PDF.
  Generation/storage failures do not leave a partially issued certificate.
- Student certificate pages show preview, number/date, verification access,
  and separate owner-checked PDF and JPG downloads. Existing administrator
  downloads and legacy image-based templates remain supported. Reissue creates
  a new artifact while retaining the historical certificate files unchanged.
- Added `certificates.0003` for PDF/layout/font fields and `certificates.0004`
  for randomized PDF upload paths; both are additive migrations. PyMuPDF is
  pinned in `requirements.txt`.
- Operations and manager/student steps are documented in
  `CERTIFICATE_TEMPLATES.md`; production must keep certificate media private
  and serve it through the protected views.
- Verification: certificate tests **58/58**, core tests **60/60**, notification
  tests **30/30**; Django system check clean; migration drift check clean.

### Analytics & Live Dashboard

Status: **Complete**

- New "Analytics & Live Dashboard" entry in the existing Reports & Audit
  Manager sidebar group (super administrator and Reporting & Audit Viewer
  only), served at `/reports/analytics/`; the analytics routes are registered
  in `reports/urls.py` before the `<str:key>/` report catch-all so no report
  key is shadowed.
- Dashboard shell (`templates/reports/analytics_dashboard.html`) renders 10
  KPI cards, 21 Chart.js charts in audit / authentication / report / business
  sections, server-validated filters (date range, action, role, result,
  category) with Clear filters, a manual Refresh button with last-updated
  timestamp, 30-second auto-refresh (AbortController, overlap guard, 20 s
  timeout, visibility/pagehide cleanup), loading skeletons, empty/error
  states, and a noscript notice.
- `reports/analytics.py` is a strictly read-only aggregation service: ORM
  counts/aggregations only, JSON-safe output, filter parsing with default
  30-day window, inverted-range `FilterError` (HTTP 400), and an honest
  "Data unavailable" state for report generation status (not tracked by the
  existing reporting model).
- `reports/analytics_csv.py` implements the session-isolated CSV Analytics
  Explorer: 5 MB / 5 000-row / 50-column caps, extension + MIME + UTF-8 +
  NUL + well-formedness validation, header fixing with warnings, dtype
  detection (text/number/date), capped preview, and count/sum/avg/min/max
  aggregation with filters, limits and date-aware ordering. Datasets live
  only in the requesting user's session and are never written to media,
  business tables, or other sessions.
- `reports/analytics_views.py` exposes six endpoints guarded by
  `role_required(SUPER_ADMINISTRATOR, REPORTING_AUDIT_VIEWER)` and
  GET/POST method restrictions; only the HTML page writes an audit row
  (`ANALYTICS_VIEWED`) — JSON/CSV endpoints never touch `AuditLog`.
- Created `reports/tests_analytics.py` (52 tests): access control and method
  restrictions, KPI/chart correctness on seeded and empty datasets, filter
  scoping (action/role/result/category/date), read-only assertions against
  all business tables, the full CSV rejection matrix, aggregation semantics,
  session isolation between two clients, and the frontend asset contract
  (CDN order, refresh markers, page-scoped CSS).
- Verification: analytics tests **52/52**, full suite **1110/1110**
  (pre-implementation baseline 1058), `makemigrations --check` clean,
  `manage.py check` 0 issues. No models, migrations, settings, or auth
  behavior were changed.

## Backup & Recovery Management System (`backup_mngment.md` Phases 0-10)

Status: **Complete**

- New Django app `backup_management` (registered in `INSTALLED_APPS`),
  mounted at `/system/backups/` after the core include so the legacy
  Phase-14 `GET /system/backups/status/` endpoint still resolves to
  `core` (additive-only integration).
- **Models (migration `backup_management/0001_initial`)**:
  `BackupRecord` (UUID PK, unique partial constraint
  `bm_unique_scheduled_period`), `BackupDestination`,
  `BackupDeviceCredential` (1:1, secrets excluded from admin),
  `BackupTransfer` (unique per backup+destination, single-use receipt
  nonce), `BackupRetentionPolicy` (singleton), `BackupAlert`,
  `BackupRestoreJob`, `BackupJobLock`.
- **Services** (thin views → services → models):
  `backup_service` (queue/run, `pg_dump --format=custom`, media tar.gz,
  detached spawn via `sys.executable`), `backup_scheduler`
  (timezone-aware daily/weekly/monthly periods, idempotent),
  `backup_encryption` (AES-256-GCM `CAXBG1` framing, 0600 key-file
  enforcement, fail-closed), `backup_compression`,
  `backup_verification` (SHA-256 + `pg_dump`/tar structure + recovery
  manifest + path-traversal guard), `transfer_service` (claim/receipt
  with checksum+size+nonce+freshness validation, exponential backoff),
  `destination_service` (token issued once, hashed at rest, Fernet
  HMAC secret, rotate/revoke/toggle with pending warnings, heartbeat
  health), `retention_service` (10-check deletion safety gate - never
  deletes the only usable recovery copy), `restoration_service`
  (manual-only restore, pre-restore backup, production typed
  confirmation), `alert_service` (dedup + 1h cooldown + Super Admin
  notification), `locking_service`.
- **Pluggable destinations**: `destinations/base.py` ABC +
  `sftp.py` (pull model) + `local.py` + factory; future S3/R2/MinIO
  backends need no engine changes (SFTP never mandatory).
- **Agent API** (`agent_views.py`, CSRF-exempt, Bearer-only):
  enroll / heartbeat / pending / claim / receipt / failure with
  strict JSON validation; destination identity always from credential.
- **Standalone agent** (`backup_management/agent/`): `agent.py` pull
  sync agent (resume `.part`, local SHA-256 verify, idempotent
  receipts), `config.example.yaml`, systemd service+timer
  (`OnUnitActiveSec=300s`, `Persistent=true`), `install.sh` /
  `uninstall.sh`, `README.md`.
- **Views/templates**: Super Admin dashboard (health, fleet, alerts,
  recent backups), history w/ search, details+transfers, protect/
  unprotect, destination CRUD/toggle/revoke/rotate, retention settings
  with confirm checkbox, protected list, Recovery Center (eligibility →
  request → password re-auth + typed backup-ID confirmation),
  alerts; 10 templates under `templates/backup_management/`.
- **Authorization**: `super_administrator_required` on every page;
  full 403/redirect matrix tested; agent API rejects session auth;
  restore confirmation limited to the initiating administrator.
- **Management commands**: `create_backup`, `process_pending_backups`,
  `apply_retention`, `verify_backups`, `check_backup_health`,
  `synchronize_destinations`.
- **Integration (additive only)**: sidebar group "System infrastructure"
  entry in `accounts/services.py`; `core/navigation.py`
  `SEGMENT_LABELS` entries; `CODEAXIS_BACKUP_*` settings block in
  `config/settings/base.py`; URL include in `config/urls.py`;
  `.env.example` placeholders; `cryptography==50.0.2` added to
  `requirements.txt` (AES-256-GCM; chosen over an external `age`
  binary).
- **Documentation**: `backup_management/{README,DEPLOYMENT,
  UBUNTU_AGENT_SETUP,RESTORATION,RETENTION_POLICY,SECURITY}.md` +
  `agent/README.md` (architecture, install, env, scheduling, SSH/SFTP,
  encryption/key preservation, retention gate, restoration runbook,
  rotation, troubleshooting - no real secrets).
- **Audit**: `BACKUP_*`, `RETENTION_*`, `RESTORE_*`,
  `BACKUP_DEVICE_*` actions via `audit.services.log_audit`.
- **Tests**: 161 new tests across
  `backup_management/tests/{test_models,test_permissions,
  test_backup_creation,test_backup_verification,test_transfer,
  test_retention,test_restoration,test_destinations,test_security,
  test_dashboard}.py` - engine paths mocked (no real `pg_dump`),
  permission matrix, only-usable-copy retention invariant, receipt
  replay/freshness, secret-leak response scans, restore re-auth flow.
- **Verification**: focused suite **161/161**, full regression
  **1271/1271** (baseline 1110 + 161), `manage.py check` 0 issues,
  `makemigrations --check` clean.
- **Not verified in real production**: actual `pg_dump`/`pg_restore`
  against a live production-sized database, real SFTP transfer with
  sshd chroot, encrypted key rotation overlap, and systemd/cron
  scheduling on a production host - all engine paths are unit-tested
  with mocks; runbook commands are provided for production validation.

## Google Drive Backup Destination (optional second destination)

Status: **Complete** (code; requires manual Google Cloud configuration
per `backup_management/GOOGLE_DRIVE.md`)

- **Additive only**: the existing SFTP/agent/local destinations, their
  services, the agent API and the standalone agent are unchanged.
  Google Drive is a singleton `GOOGLE_DRIVE` `BackupDestination` reusing
  the existing `BackupTransfer` lifecycle (migration
  `backup_management/0002`: `BackupTransfer.transfer_metadata` JSON,
  new `GoogleDriveConnection` 1:1 model, `GOOGLE_DRIVE` destination
  type, `DESTINATION_AUTH_FAILED`/`DESTINATION_QUOTA` alert types).
- **Services**: `gdrive_crypto` (Fernet token encryption from
  `SECRET_KEY`), `gdrive_client` (stdlib `urllib` only - zero new
  dependencies: OAuth2 authorization-code + PKCE (S256), token
  exchange/refresh/revoke, Drive v3 metadata calls, resumable uploads
  with 308 offset handling, streaming download for `--deep-verify`),
  `gdrive_service` (enable/disable lifecycle, OAuth orchestration,
  folder management, connection tests, database-only dashboard stats,
  background upload pipeline with job lock, stale-session reclaim,
  idempotent duplicate prevention, size+MD5 verification, bounded
  Drive-scoped auto-retry, auth/quota/give-up alerts).
- **Backend**: `destinations/google_drive.py` registered in the
  destination factory; `fleet_health`/`stale_destinations` exclude the
  Drive row (no device heartbeat); destination form/toggle/update
  redirect Drive rows to the dedicated panel.
- **Workflow safeguards**: Scenario A-D rules enforced server-side -
  disabled by default; enable requires configured env + connected
  account (exact configuration prompt otherwise); `upload_after` gate
  (no historical back-fill, also enforced in `synchronize_destinations`);
  disable/disconnect never delete Drive files, never touch SFTP and
  keep saved credentials (disconnect additionally revokes tokens and
  pauses uploads); page loads make **zero** Google API calls (Test
  Connection/folder picker are explicit admin actions).
- **Worker**: `process_google_drive_uploads` (`--limit`,
  `--deep-verify`), scheduled via cron/systemd (documented);
  `check_backup_health` and the dashboard report Drive state from local
  metadata only.
- **Views/URLs/templates**: `gdrive_views.py` (toggle, connect,
  callback, disconnect, test, folder picker - all
  `super_administrator_required`, POST-only state changes), 7
  `gdrive/*` routes, `gdrive_panel.html` on the destinations page,
  compact dashboard monitor card, `gdrive_folder.html` picker.
- **Documentation**: `backup_management/GOOGLE_DRIVE.md` (Google Cloud
  setup, env vars, connection workflow, lifecycle, statuses, retries,
  folder changes, disconnection, troubleshooting, security, storage
  limits, restore prerequisites), `DEPLOYMENT.md` (env block + worker
  cron + troubleshooting row), `README.md` doc index,
  `.env.example`.
- **Tests**: **53 new tests** in
  `backup_management/tests/test_google_drive.py` covering all 23 spec
  scenarios (Scenarios A-D, OAuth success/state/failure/encryption/
  refresh, upload success, interrupted-resume, duplicate prevention,
  verification success/failure, deep verify, quota alerts, retry
  backoff/give-up, stale reclaim, auth failure, disconnection,
  SFTP<->Drive isolation, retention + protection safety, permission
  matrix, zero-network rendering) - all Google calls mocked, no real
  credentials, no network, no actual uploads/deletions.
- **Verification**: `manage.py check` 0 issues, `migrate` applied,
  focused suite **214/214** (161 baseline + 53 new),
  `makemigrations --check` clean.
- **Not verified in real production**: a live Google Cloud OAuth
  consent flow and a real Drive upload - all Google API paths are
  unit-tested with mocked responses; `GOOGLE_DRIVE.md` documents the
  manual production configuration and connection walkthrough.
