Project
CodeAxis internship and Certification Portal

CodeAxis is a new Django project being created from scratch.

The platform will manage:

Student registration and activation
Internship campaigns
programs and batches
pricing and offers
project templates ad allocations
project submissions and reviews
mcq examination
payments
certificate generation
qr based certificate verification
email notification
reports
audit logs

Required specifications
Before implementing any feature, read:
CODEAXIS_MASTER_SPEC.md
IMPLEMENTATION_STATUS.md
PHASE_PROMPTS.md

Treat CODEAXIS_MASTER_SPEC.md as the functional source of truth.

Treat the exisitng source code as the implementation source of truth after files have been created.

Developemnt Method

Work one phase at a time.

For every phase :
Read the applicable specifications.
Inspect all exisiting code before modifying it.
List files that will be created or modified.
Implement complete working functionality.
Create migrations where required.
Run migration
Run Django system system checks.
Run applicable tests.
Verify previously completed phases still work.
Update IMPLEMNTATION_STATUS.md
Stop after completing the requested phase.

Do not automatically continue to the next phase.

Important Rules

Do not generate the whole platform in one step.
Do not create duplicate models or services.
Do not remove previously working features.
Do not reset or delete migrations after they have been applied.
Do not delete or reset the PostgreSQL database or its data.
Do not use fake producion data.
Do not hard-code passwords.
Do not hard code prices.
Do not hard code internship dates.
Do not had code campaign names.
Do not hard code offers.
Do not expose correct MCQ answers to students.
Do not expose private student files publicly.
Do not rely only on hidden navigation for authorization.
Enforce permission on the server.

Technology

Use:
Python
Django
Django ORM
PostgreSQL database
Bootstrap 5
HTML5
CSS
Javascript
Django Template Manager
ReportLab for PDF certificates
Pillow for JPG certificates
QR code library for verification QR codes

Configure PostgreSQL from environment variables from the start as the only database.

Roles

Implement:
SUPER_ADMINISTRATOR
ADMINISTRATOR
INTERNSHIP_OFFER_MANAGER
ACADEMIC_CONTENT_MANAGER
REPORTING_AUDIT_VIEWER
STUDENT

All roles require:
Separate credentials
Role-specified dashboard
Role specified naviagation
Server-side authorization
Audit logging

Exisitng credentials

This is a new project
Do not create permanent hard coded credenetials

During inital setup, provide a secure management command or decoumented interactive process for creating the first Super administrator.

Never commit a real password.

Database:

Use PostgreSQL for development, testing, and production. Configure connection details
through environment variables; never hard-code credentials or commit secrets.

Requirements:
use django migrations
use proper foreign keys and constraints
use decimalfield for monetary values
use timezone-aware date and time fields
do not directly edit the database outside Django migrations and supported database tools.
Preserver historical prices and certificates details as snapshots.

Database and media backups:

- Implement unattended PostgreSQL database backups using `pg_dump`, scheduled every
  day at exactly 02:00 in `Asia/Kolkata`, including when the production host uses UTC.
  Use an explicit timezone-aware scheduler or the equivalent fixed 20:30 UTC schedule,
  and verify the schedule's local-time behavior.
- Configure backup storage destination, credentials, retention, and any encryption
  settings through environment variables. Never expose credentials in logs or status.
- Support local staging only when needed for remote upload, and remove a staged file
  automatically only after upload succeeds. Preserve it and report failure otherwise.
- Make retention configurable and apply it to database backups.
- Back up Django media files separately from the database, with its own storage and
  retention configuration. Protect private media backups and verify upload completion.
- Provide a health/status command or protected endpoint that reports the last successful
  backup, last failed backup, backup filename, timestamp, and size without exposing
  secrets.
- Support manually creating a backup and verifying an existing backup file. Verification
  must check artifact integrity and document how to perform a restore test.
- Document backup setup, restore procedures, environment variables, scheduling, and
  failure recovery. Backups must run without manual intervention.

Application Architecture

Use reusable django apps:
core
accounts
students
programs
campaigns
enrollments
projects
examinations
pricing
examinations
pricing
payments
certificates
notifications
reports
audit
marketing

Keep views thin.

Put reusable business rules in services

Recommended flow:
URL -> View -> Form validation -> service -> Model -> Template or redirect

Essential services

Create reusbale service for:
Campaign lifecycle calculation.
price and offer calculations
enrollment eligilbility
project allocation
examination question selection
examination grading
payment eligiblity
certificate eligibility
certficate number generation
certificate rendering
email delivery
audit logging
report loaggregation

Student Workflow

Student registration -> Administrator activation -> enrollment -> project allocation -> project submission -> administrator review -> examination assignment -> random mcq assessment -> payment -> administrator payment verification -> certificate eligibility -> certificate generation -> email delivery -> public qr verification.

verification commands
python manage.py makemigrations --check
python manage.py miggrate
python manage.py check
python manage.py test

Also run focused tests for the modified app.

Security
Never expose
password
secret keys
otp values
session tokens
payment secrets
correct mcq answer before submission
private project submission
payment proofs
internal administrator notes

Use:
CSRF protection
Django password hashing
server-side permssions
object ownership checks
secure sessions
upload validation
private media delivery
environment variables
audit logging

UI
Brand
CodeAxis
TagLine
*Learn *Build \*Grow

USE:
dark navy
royal blue
light blue
white
gold or orange accent

The interface must be:
Professional
Responsive
Accessible
Consistent
Mobile-friendly

Completion Standard
A phase is not complete unit:
code works
migration succeed
django checks pass
tests pass
previous features still work
documentation is updated
