# CodeAxis End-to-End Testing Checklist

Use this checklist to test CodeAxis from a clean local setup through release
verification. Run checks against a development or dedicated test environment,
never against production data. Use synthetic accounts, records, uploads, and
payment references; do not use real student data or real payment credentials.

For each item, mark **Pass**, **Fail**, or **N/A**, and record the date, tester,
environment, and evidence for failures. Do not record passwords, OTPs, tokens,
or other secrets in the evidence.

## 0. Test Run Record

- [ ] Date and time:
- [ ] Tester:
- [ ] Git branch / commit:
- [ ] Environment: local / staging / other
- [ ] Django settings module:
- [ ] Database name (never include credentials):
- [ ] Email backend: console / SMTP
- [ ] Browser and version:
- [ ] Test evidence location (must not contain secrets):
- [ ] Known blockers or N/A items:

## 1. Clean Environment and Configuration

- [ ] Confirm the repository is on the intended branch and the working tree is
      understood before testing.
- [ ] Confirm the supported Python version and PostgreSQL service are available.
- [ ] Activate the existing environment:

  ```bash
  source myenv/bin/activate
  ```

- [ ] Install only the dependencies declared by the project:

  ```bash
  pip install -r requirements.txt
  ```

- [ ] Confirm `.env` exists locally and is ignored by Git. Never copy its
      contents into test evidence or commit it.
- [ ] Confirm the configured database is PostgreSQL and points to a dedicated
      development database. Do not drop, reset, or reuse a production database.
- [ ] Confirm required Django and PostgreSQL settings are supplied through
      environment variables.
- [ ] For real inbox tests, configure the SMTP backend, provider host/port,
      TLS, authenticated sender, and sender address through `.env` or the
      deployment secret store. For Gmail, use a Google App Password, not the
      account password.
- [ ] Confirm the default sender is permitted by the configured provider.
- [ ] Confirm `DEBUG`, allowed hosts, HTTPS, and secret configuration are
      appropriate for the selected environment.
- [ ] Confirm the test database user has permission to create the separate
      Django test database.

## 2. Django Setup and Automated Test Gates

- [ ] Check for model changes that do not have migrations:

  ```bash
  python manage.py makemigrations --check
  ```

- [ ] Review migration status before applying migrations:

  ```bash
  python manage.py showmigrations
  ```

- [ ] Apply pending migrations to the intended development database:

  ```bash
  python manage.py migrate
  ```

- [ ] Run Django system checks:

  ```bash
  python manage.py check
  ```

- [ ] Run the complete automated test suite:

  ```bash
  python manage.py test
  ```

- [ ] Run focused tests for any app or workflow changed in this test run:

  ```bash
  python manage.py test <app_name>
  ```

- [ ] Confirm test output reports no failures or errors. Treat skips and
      expected logged failure paths as requiring review, not as automatic
      success.
- [ ] Confirm automated tests use Django's isolated test database and do not
      alter real development or production data.

## 3. First Run and Public Website

- [ ] Start the local application:

  ```bash
  python manage.py runserver
  ```

- [ ] Open the home page and confirm it loads without server errors.
- [ ] Confirm public program/campaign pages render and empty states are clear
      when there is no published content.
- [ ] Confirm navigation, footer, branding, and static CSS/JavaScript load.
- [ ] Confirm pages work at mobile and desktop widths.
- [ ] Confirm keyboard focus, labels, form errors, and accessible navigation
      are usable.
- [ ] Confirm unknown URLs render the expected not-found page.
- [ ] Confirm public pages do not expose private records, internal notes, or
      administrative links to anonymous visitors.

## 4. Accounts, Authentication, and Role Access

### Initial Super Administrator

- [ ] Create the first Super Administrator only through the documented
      interactive management command:

  ```bash
  python manage.py create_superadministrator
  ```

- [ ] Confirm the password is entered interactively, is not echoed or
      hard-coded, and is stored using Django password hashing.
- [ ] Confirm duplicate or invalid account details are rejected clearly.

### Login and session behavior

- [ ] Sign in with valid credentials for each available test role.
- [ ] Confirm each role lands on the correct dashboard.
- [ ] Sign out and confirm protected pages require authentication again.
- [ ] Confirm invalid credentials show a generic error without exposing
      whether a username or email exists.
- [ ] Confirm inactive, suspended, locked, and unverified team accounts
      cannot authenticate.
- [ ] Confirm a user with a temporary password is forced to change it before
      accessing the rest of the application.
- [ ] Change the temporary password; confirm the new password works and the
      old one no longer works.
- [ ] Confirm password reset does not disclose whether an unrelated address
      has an account.
- [ ] Confirm login and logout outcomes are audited without recording a
      password, OTP, or session token.

### Role and ownership permissions

- [ ] For each role, verify its dashboard and permitted navigation.
- [ ] Attempt direct URL access to a page outside the role's permissions.
      Confirm the server rejects access even if the link is typed manually.
- [ ] Confirm a student cannot view or change another student's profile,
      application, submission, examination, payment, notification, or
      certificate.
- [ ] Confirm reporting users can view authorized reports but cannot modify
      operational records.
- [ ] Confirm content managers cannot activate students, verify payments, or
      issue certificates.
- [ ] Confirm campaign managers cannot perform student operations, reviews,
      payment verification, or certificate issuance.

## 5. Team Account Creation and Email Delivery

- [ ] As Super Administrator, create a test administrator account using an
      inbox that can be accessed by the tester.
- [ ] Confirm the account uses the entered email address and intended role.
- [ ] Confirm a temporary password is generated and the new user must change
      it at first login.
- [ ] Confirm the account-created email reaches the newly created user's
      inbox, not only the Super Administrator's inbox or the server console.
- [ ] Confirm the account email contains the username, role, temporary
      password, first-login instructions, and login-panel link.
- [ ] Confirm a separate email carries the OTP to the same new user's inbox.
- [ ] Confirm the email templates and email log do not put credentials into
      an in-app notification or persist the temporary password/OTP.
- [ ] Confirm OTP verification succeeds once, expires, enforces attempt
      limits, and cannot be reused.
- [ ] Confirm resend cooldown and resend behavior.
- [ ] Confirm the team user cannot sign in before email verification and can
      sign in after verification.
- [ ] Confirm the forced password-change flow completes after sign-in.
- [ ] Confirm account-created and OTP email delivery outcomes are visible to
      authorized administrators.
- [ ] If SMTP delivery fails, confirm the delivery is marked failed and an
      actionable, non-secret error is visible to an authorized administrator.
- [ ] Confirm retrying a failed delivery does not expose the temporary
      password or OTP. If credentials are needed again, use the password-reset
      workflow.
- [ ] Confirm SMTP logs and application logs do not contain credentials or
      provider secrets.

## 6. Student Registration and Administrator Review

- [ ] Register a student with valid details and confirm the initial status is
      pending.
- [ ] Confirm required course/qualification selection is enforced.
- [ ] Confirm selecting “Other” requires a course name.
- [ ] Confirm duplicate email addresses are rejected safely.
- [ ] Confirm a pending student cannot access active-student workflows.
- [ ] As an authorized administrator, activate a student and confirm the
      status and audit history update.
- [ ] Test rejection and suspension; confirm affected student access is
      denied.
- [ ] Confirm activation/rejection notifications go to the correct recipient
      and delivery is logged.
- [ ] Confirm administrators and unrelated students cannot edit another
      student's profile.

## 7. Programs, Campaigns, Batches, Pricing, and Offers

- [ ] Create and edit branches and programs as an authorized role.
- [ ] Confirm unauthorized roles cannot create or edit catalogue records.
- [ ] Create a campaign and batch with test dates and capacity.
- [ ] Confirm draft/unpublished campaigns are not visible to public users.
- [ ] Publish a campaign and confirm public visibility.
- [ ] Confirm registration opening, closing, pause/resume, and capacity rules
      at dates appropriate to the test environment.
- [ ] Configure a base price and confirm the displayed price uses the
      configured value, not a hard-coded default.
- [ ] Configure a valid offer and confirm the calculated price.
- [ ] Test future, expired, inactive, and otherwise ineligible offers.
- [ ] Confirm the original/base-price fallback works when no offer applies.
- [ ] Confirm enrollment keeps the original price/offer snapshot after
      commercial settings are edited.

## 8. Applications, Enrollments, and Projects

- [ ] Submit a student application for an open campaign and confirm the
      correct student and batch are associated.
- [ ] Attempt a duplicate application and confirm it is prevented.
- [ ] Review, approve, reject, and waitlist applications as appropriate.
- [ ] Confirm capacity rules apply during approval.
- [ ] Confirm enrollment number generation and price snapshots are stable.
- [ ] Allocate an eligible project and verify the correct program, branch,
      qualification, difficulty, and due date.
- [ ] Confirm only authorized reviewers can allocate projects or change
      deadlines.
- [ ] Submit a valid project file as the owning student.
- [ ] Confirm file type, MIME type, size limits, and generated storage name
      are enforced.
- [ ] Submit a second version and confirm version history is preserved.
- [ ] Review, request revision, approve, and reject submissions as allowed.
- [ ] Confirm feedback and internal administrator notes are visible only to
      authorized users.
- [ ] Confirm another student cannot retrieve a submission by changing a URL
      or object identifier.

## 9. Examinations

- [ ] Create and activate approved question content and an examination
      template as an academic content manager.
- [ ] Assign an examination to an eligible enrollment as an authorized
      administrator.
- [ ] Confirm the intended number of questions is selected and the assignment
      snapshot is preserved.
- [ ] Start and complete an examination as the assigned student.
- [ ] Confirm questions/options may be randomized according to configuration.
- [ ] Inspect page source, API responses, and templates before submission:
      no correct answer indicator or key is exposed.
- [ ] Confirm grading occurs server-side only after submission.
- [ ] Confirm scores, pass/fail outcome, and result notification are correct.
- [ ] Confirm another student cannot start or view the assigned examination.

## 10. Payments

- [ ] Confirm payment instructions and the configured payment QR are shown
      only where intended.
- [ ] Confirm payable amount matches the enrollment price snapshot.
- [ ] Upload a synthetic payment proof using an allowed file type and size.
- [ ] Confirm invalid file extensions, MIME types, and oversized files are
      rejected.
- [ ] Confirm a student cannot view another student's payment proof.
- [ ] Verify and reject payments as an authorized administrator.
- [ ] Confirm state changes and audit records are correct.
- [ ] Confirm payment status/verification notifications are logged and sent
      to the correct recipient.
- [ ] Confirm payment secrets and proof files are not exposed in public URLs,
      reports, logs, or unauthorized downloads.

## 11. Certificates and Public Verification

- [ ] Configure an approved certificate template.
- [ ] Confirm a student becomes eligible only when all required workflow
      conditions are satisfied.
- [ ] Issue a certificate as an authorized administrator.
- [ ] Confirm the certificate number is unique and its historical details
      (student/program/campaign/batch) are snapshots.
- [ ] Open generated PDF and JPG files; confirm they render correctly.
- [ ] Scan the QR code and confirm it opens the public verification page.
- [ ] Confirm a valid certificate verifies and exposes only intended public
      information.
- [ ] Revoke and reissue a test certificate; confirm previous/current
      statuses and audit history are correct.
- [ ] Confirm private certificate files cannot be downloaded by unrelated
      users.
- [ ] Confirm certificate emails and attachments match the issued record.

## 12. Notifications, Email Logs, Audit, and Reports

- [ ] Confirm a workflow email log is created with correct recipient, event,
      status, attempt count, and timestamp.
- [ ] Confirm successful, failed, and retried email outcomes are represented
      accurately.
- [ ] Confirm retry is available only to authorized users and only for
      eligible email events.
- [ ] Confirm in-app notifications appear only for their recipient or
      authorized role.
- [ ] Mark one notification and all notifications as read; confirm ownership
      is enforced.
- [ ] Confirm audit entries are created for security-sensitive and
      administrative actions.
- [ ] Confirm audit values mask passwords, OTPs, secrets, tokens, and other
      sensitive fields.
- [ ] Verify report filters, date boundaries, counts, and aggregates against
      the synthetic records created above.
- [ ] Export a CSV and confirm it opens correctly and spreadsheet formula
      inputs are safely handled.
- [ ] Confirm the reporting/audit viewer cannot mutate records or access
      restricted payment proofs by default.

## 13. Private Files and Security

- [ ] Attempt anonymous access to a private submission, application document,
      or payment proof; confirm access is denied.
- [ ] Attempt access as a different student; confirm access is denied.
- [ ] Confirm authorized owner/reviewer access works.
- [ ] Confirm private download responses do not cache sensitive files and
      include safe content headers.
- [ ] Confirm CSRF protection rejects unsafe requests without a valid token.
- [ ] Confirm logout is POST-only and invalidates the session.
- [ ] Confirm login lockout applies per username and per IP after configured
      failed attempts.
- [ ] Confirm already-blocked requests do not extend the lockout window.
- [ ] Confirm expired failures no longer block a correct login.
- [ ] Confirm cookies and HTTPS behavior match environment settings.
- [ ] Confirm production configuration fails safely when required secrets,
      hosts, database, SMTP, or security configuration is missing.
- [ ] Confirm no secrets are committed:

  ```bash
  git status --short
  git check-ignore .env
  ```

## 14. Database and Media Backups

- [ ] Confirm database and media backup configuration is set through
      environment variables and credentials are not printed.
- [ ] Confirm the scheduler reports the next run as 02:00 Asia/Kolkata
      (20:30 UTC).
- [ ] Run the scheduler dry-run:

  ```bash
  python manage.py run_backup_scheduler --dry-run
  ```

- [ ] Create a manual database backup:

  ```bash
  python manage.py backup_database
  ```

- [ ] Create a separate media backup:

  ```bash
  python manage.py backup_media
  ```

- [ ] Verify each generated artifact using `backup_status` and
      `verify_backup`.
- [ ] Confirm protected student and payment files are included only in the
      configured protected backup destination.
- [ ] In a controlled test, confirm failed remote upload preserves its staged
      artifact and reports failure; successful upload follows configured
      cleanup behavior.
- [ ] Confirm database and media retention independently follow their
      configured settings.
- [ ] Restore the database backup into an isolated scratch database, never
      over the active development/production database.
- [ ] Restore the media backup into an isolated directory and compare expected
      files/integrity.
- [ ] Confirm backup status output and protected health endpoint reveal no
      credentials or tokens.
- [ ] Record the restore-test result and safely remove only the isolated
      scratch test artifacts after verification.

## 15. Final Release Gate

- [ ] Review all failed and N/A checklist entries; each has an explanation
      and an owner.
- [ ] Run the final automated gates from the repository root:

  ```bash
  python manage.py makemigrations --check
  python manage.py check
  python manage.py test
  ```

- [ ] If applicable, run production deployment checks with production
      environment configuration:

  ```bash
  python manage.py check --deploy
  ```

- [ ] Confirm migrations are applied and no unexpected migration is pending.
- [ ] Confirm no test data or secrets were added to source control.
- [ ] Confirm existing previously completed workflows still pass.
- [ ] Confirm documentation/status is updated for code changes in the release.
- [ ] Final result: **Pass / Fail / Blocked**
- [ ] Release decision and approver:

