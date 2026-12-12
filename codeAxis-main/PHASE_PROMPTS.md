Environment note (applies to all phases):
The Python virtual environment `myenv` has already been created and activated.
Use this environment for Python and Django commands; do not create or activate
another virtual environment.

Phase 0 Prompt

Read AGENTS,md, CODEAXIS_MASTER_SPEC.md and IMPLEMENTATION_STATUS.md.
This is a completely new CodeAxis project. No Django source code or database exists.
Complete Phase 0 only.

Tasks:
inspect the current directory
confirm the available Python version
Propose the final Django app structure
Use the existing `myenv` virtual environment.
Create requirements.txt
Create requirements.txt
Create .gitignore
Create .env example
Create README.md with setup instructions.
Document the development commands
Document the planned model relationships
Configure PostgreSQL as the only database and document environment-based connection
settings.
Do not create the full application yet
Do not create business models yet.
update IMPLEMENTATION_STATUS.md.

Provide:
Files created
Dependency choices
Commands to run
Architecture summary
Risks or assumptions
Phase verification result

Stop after Phase 0.

---

Phase 1 Prompt

Read all projects instruction and specification files.
Complete Phase 1 only.
Create the Django foundation:
Create django project
create split settings:
base.py
development.py
production.py
Configure PostgreSQL using environment variables
Configure templates
Configure static files
Configure media files
Create the required Django apps
Create commong base templates.
Add bootstrap 5.
Add a base public layout.
Add custom 403,404 and 500 templates
Add environment-varialbe configuraton
Run initial migration
Run django checks
Add foundation tests.
Update IMPLEMENTATION_STATUS.md

Do not implement role or business models yet

Provide complete working code and exact commands

Stop after Phase 1

---

Phase 2 Prompt
Complete Phase 2 only.
Implement accounts and role management.
Requirements:
Custom user model
Role choices
Account status
Forced password change
Login
Logout
Change password
Password reset foundation
Role-based redirects
Django groups and permissions
Perission mixins or decorators
Access-denied page
Team account management
Super administrator creation process
Login and logout audit records
Role-based dashboard placeholders

Do not hard-code passwords

Add automates tests for :
Login
Logout
Role redirects
Unauthorized access
Deactivated accounts
Forced password change
Team account creation permissions

Run migrations, checks and tests

Update IMPLEMENTATIO_STATUS.md

## Stop after Phase 2.

Phase 3 prompt

Complete Phase 3 only.
implement:
Branch model
StudentProfile
Student registration, including a required current academic
course/qualification selection (Diploma, BCA, BTech, or Other; require the course name
for Other). Keep this separate from the CodeAxis Program/Branch.
PENDING initial status
Administrator activation
Registration rejection
Student suspension
Program model
Program management
Student dashboard foundation
Activation email event foundation
Audit records.

Implement secure profile ownership.

Add test for:
Registration
Required course/qualification selection and Other course-name validation
Duplicate email
Pending access
Activation
Rejection
Suspension
Student ownership
Program management permissions

Run migrations, checks and tests.

Update IMPLEMENTATION_STATUS.md
Stop after Phase 3.

---

Phase 4 Prompt

Completphase 4 only

Implement:
InternshipCampaign
InternshipBatch
BatchPrice
InternshipOffer
Campaign statuses
Dat-based lifecycle service
Price-calculation service
Offer eligibility
Original-price fallback
Capacity checks
Internship manager dashboard
campaign creation
batch creation
pricing forms
offer forms
publish and unpublish
pause and resume registration
duplicate campaign
Public campaign preview

Add tests for:
Draft visibility
Registration opening
Registration closing
Capacity
Valid offers
Future offers
Expired offers
no-offer fallback
price snapshots
Internship manager permissions

Run migrations, checks and tests.
Update IMPLEMENTATIONS_STATUS.md
Stop after Phase 4.

---

phase 5 Prompt
Complete phase 5 only
implement:
InternshipApplication
Enrollment
Application status lifecycle
Enrollment number generation
Duplicate enrollment prevention
Waitinglist support
Price snapshots
Student applications pages
Administrator review
Enrollment confirmation
Student enrolment dashboard
Audit logging

Add tests for
Application submission
Duplicate application
Approval
Rejection
Waitlist
Capacity
Price snapshot
Student ownership

Run migrations, checks and tests.
Update IMPLEMENTATIONS_STATUS.md
Stop after phase 5

---

Phase 6 prompt
Complete phase 6 only
implementation:
ProjectTemplate
Project caregories
Project qualification applicability (Diploma, BCA, BTech, Other; support selecting
multiple qualifications or all) and explicit Easy/Medium/Hard difficulty
Suggest the mapped difficulty for a single selected qualification; require an explicit
difficulty choice for multiple qualifications or all.
Project content lifecycle
Question Category
QuestionBank
QuestionOption
Question qualification applicability and explicit Easy/Medium/Hard difficulty
Suggest the mapped difficulty for a single selected qualification; require an explicit
difficulty choice for multiple qualifications or all.
ExaminationTemplate
Associate an examination template with its question category and enforce exactly 20
questions.
Content Manager dashboard
Project forms
Question forms
Examination-template forms
CSV question import
Content preview
Approval and activation
Content coverage report

Protect correct answers

Add tests for:
Content manager access
Project creation
Project qualification applicability and difficulty validation/default suggestions
Question creation
Question qualification applicability and difficulty validation/default suggestions
Options
Corrct-answer protection
Content lifecycle
Program and branch filtering
Archieve behavior
CSV validation

Run migrations, checks and tests.
Update IMPLEMENTATIONS_STATUS.md
Stop after phase 6.

---

Phase 7 Prompt
Complete phase 7 only
Implement:
ProjectAllocation
Administrator project selection
Require an administrator-selected Easy/Medium/Hard difficulty when allocating a
project; suggest Easy for Diploma, Medium for BCA/Other, and Hard for BTech based on
the student's registered qualification, but allow an authorized administrator to
choose another difficulty. Randomly choose one eligible approved, active project
matching the student's Program, Branch, qualification, and selected difficulty.
Record the selected difficulty and project. If there is no match, fail clearly and do
not create an allocation.
Student-specific deadline
Allocation instructions
Student project page
ProjectSubmission
Versioned submissions
Secure upload validation
Submission review
Approval
Revision request
Revision deadline
Rejection
Project
Project workflow emails
audit logging

only approved active templates may be allocated.

Add tests for:
allocation permissions
Qualification/difficulty-based random project selection, suggested difficulty,
administrator override, no-match handling, and persisted allocation
Deadline storage
file validation
ownership
submission versions
Revision
Approval
Rejection
late submission detection

Run migrations, checks and tests
Update IMPLEMENTATIONS_STATUS.md
Sto after phase 7.

---

Phase 8 Prompt
Complete phase 8 only
Implement:
ExaminationAssignment
ExamAttempt
AttemptQuestions
StudnetAnswer
Administrator-selected Easy/Medium/Hard examination difficulty, with a suggestion
based on the student's registered qualification (Diploma=Easy, BCA/Other=Medium,
BTech=Hard) and authorized override
Random question-selection service selecting and persisting exactly 20 eligible
questions at administrator assignment creation
Program and branch filtering
Student qualification and configured question-category filtering
Permanent question snapshot on the examination assignment; attempts use this saved set
optional randomized options
Timer
Server-side grading
passing calculation
attempt limits
Examination emails
Result emails
Administrator monitoring

Do not expose correct answers before submission.

Add tests for:
Assignment eligibilty
Project approval requirement
Exactly 20 random questions selected at assignment creation, matching Program, Branch,
student qualification, configured question category, and administrator-selected
difficulty; persist the question set and difficulty
Difficulty suggestion and administrator override
Fewer-than-20 eligible questions must fail clearly without creating an incomplete
assignment
Program marching
Question persistence
Timer expiry
attempt limit
Server grading
Correct-answer protection

Run migrations,checks and tests.
Update IMPLEMENTATIONS_STATUS.md
Stop after Phase 8.

---

Phase 9 Prompt
Complete Phase 9 only.
implement:
payment model
payment eligibilty
original amount snapshot
Discount snapshot
Final payable amount
Free-program support
Configured payment QR
Payment instructions
Payment email
Proof upload
Transaction reference
manual Administrator verification
Rejection with reason
Corrected-proof resubmission
Payment history
Audit logging

proof upload must never auto-verify payment.
Add tests for:
original amount
offer amount
free program
proof upload
duplicate reference
manual verification
rejection
unauthorized verification
certificate eligibility update

Run migrations, checks and tests.
Update IMPLEMENTATIONS_STATUS.md
Stop after Phase 9.

---

Phase 10 Prompt
Complete phase 10 only.
Implement:
Certificate template
Controlled placeholderss
template validation
template preview
certificate eligibility service
Certificate number service
Certificate model
PDF generation
JPG generation
QR generation
public verification
Certificate download
Revocatiob
Reissue
Historical snapshots
Certificate email evnet
Audit logging

Prevent duplicate certificate issuance
Add tests fo:
eligibilty
missing requirements
unique number
placeholder validation
pdf generation
jpg generation
qr verification
duplicate prevention
revoation
reissue
historical snapshot preservation

Run migration,checks and tests.
Update IMPLEMENTATIONS_STATUS.md
Stop after phase 10.

---

Phase 11 prompt
complete phase 11 only
implement o finalize:
emailTemplate
notification
EmailDeliveryLog
Central email service
HTML email layouts
Email attachments
QR embedding
Certificate attachment
Delivery status
Failure logging
Retry action
Administrator delivery panel
student notifications
role notifications

Verify all workflow email events in the specification.

Add test for:
Event creation
Email rendering
Email logging
Failure handling
Retry
QR atachment
Certificate attachment
No workflow corruption after email failure

Run migrations,checks and tests.

Update IMPLEMENTATIONS_STATUS.md
Stop after Phase 11.

---

Phase 12 Prompt
Complete phase 12 only.
Implement:
Reporting Dashboard
Registration reports
Program reports
Enrollment reports
Project reports
Examination reports
Revenue reports
payment reports
Discount reports
Certificate reports
Email reports
Audit-log viewer
Data filters
Campaign filters
Batch filters
Status Filters
CSV export
Print-friendy report
Export hisotry
Saved personal filters

Revenue must count onbly VERIFIED payments.

Reporting role must remain read-only
Protect CSV reports against formula inection
Add tests for:
Aggregation
Empty datasets
Revenue rules
Filters
Exports
Sensitive-field exclusion
Read-only restrictions
Audit visibilty
Export audit records

Run migrations,checks and tests.
Update IMPLEMENTATIONS_STATUS.md
Stop after Pahse 12.

---

Phase 13 prompt
Complete phase 13 only
Build the professional CodeAxis public website.
Home
Programs
Internships
Campaign details
how it works
About
Contact
Certificate verification
Login
Registration
Privacy policy
Terms and conditions
Certificate policy
Refund policy placeholder

upgrade all dashboards with :
responsive sidebar
mobilenavigation
dashboard cards
status badges
search
filters
pagination
Breadcrumbs
confirmation dialogs
Loading indicators
empty states
accessible forms
consistent colors and typography

do not use fake production statistics

run accessibilty-oriented and reponsive UI checks where practical
run tests and django checks.
Update IMPLEMENTATIONS_STATUS.md
stop after phase 13.

---

Phase 14 prompt
complete phase 14 only
perform final hardening:
review every role permission
review object ownership
review private file handling
review correct-answer protection
review payment-proof access
review certificate issuing permissions
review reporting restritions
review audit-log safety
add login-attempt protection
add secure production settings
add environmet validation
add deployment checklist
improve README
implement unattended PostgreSQL backups using `pg_dump`, scheduled every day at exactly
02:00 `Asia/Kolkata` even when the production server uses UTC (an explicit
timezone-aware scheduler or a 20:30 UTC schedule is acceptable; verify it)
configure backup storage destinations, credentials, retention, and related settings
through environment variables
remove any temporary local backup file only after successful remote upload; preserve
the file and report failure if upload fails
implement a separate configurable backup strategy and retention for Django MEDIA files
provide a protected health/status command or endpoint showing the last successful
backup, last failed backup, filename, timestamp, and size, without revealing secrets
provide manual backup creation and backup-file integrity verification
document database and media restore procedures, automated scheduling, configuration,
retention, and failure recovery
run full test suite
run django checks
review migrations
verify clean setup from a emtpy database
verify PostgreSQL and media backup workflows, including schedule timezone, upload
failure behavior, retention, integrity checks, and restore procedures

provide:
seccurity findingd
bugs fixed
test results
remaining limitations
deployment checklist
definition-of-done result

Update IMPLEMENTATIONS_STATUS.md
stop after phase 14
