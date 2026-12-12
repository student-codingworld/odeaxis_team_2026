````markdown
#CoderZone Master Project Specification

##1. Project overview

Coderzone is an internship, project assessment, examination, payment and certification management platform.

CoderZone is an independent project-based learning and certification platform.

The platform must support:

-multiple technology programs
-summer internships
-winter internships
-regular internships
-pilot programs
-bootcamps
-special programs
-multiple batches
-custom prices
-early-bird offers
-promotional offers
-project assessment
-mcq examinations
-payment verification
-multiple certificate templates
-QR certificate verification
-revenue and operational reports
-team activity audit logs

internship campaigns, prices, dates, offers, projects, examinations, and certificates designs must be configurable through role-specific dashboards.

---

##2. Technology stack

### Backend

python
django
django orm
django authentication
django forms
postgresql

### Frontend

HTML5
Bootstrap 5
JavaScript
Django Template Language
Bootstrap icons or font awesome

### Document generation

reportlab for pdf genration
pillow for jpg cerificates
qr code library

### Email

django email backend
html email templates
email-delivery logging
developement console email backend
SMTP- ready production configuration

---

##3. Project structure

Create:

```text
 CoderZone/
  |
  |manage.py
  requirements.txt
  README.md
  .env.example
  mgitignore
  AGENTS.md
  CODEAXIS_MASTER_SPEC.md
  IMPLEMENTATION_STATUS.md
  PHASE_PROMPTS.md

  config/
   |settings/
       base.py
       development.py
       production.py
   urls.py
   asgi.py
   wsgi.py

   core/
   accounts/
   students/
   programs/
   campaigns/
   enrollments/
   pricing/
   projects/
   examinations/
   payments/
   certificates/
   notifications/
   reports/
   audit/
   marketing/

   templates/
   static/
   media/


use services.py,permissions.py,validators.py,selectors.py and tests/ where appropriate.


4. User Roles
Implement:
SUPER_ADMINSTRATOR

full system ownership.
can:
 create all team accounts
 assign roles and permissions
 activate or suspend accounts
 reset passwords
 revoke sessions
 manage global settings
 access every operational portal
 access reports and audit logs
 performm emergency authorized overrides

 ADMINSTRATOR
 manages student operations.
 Can:
  review and activate students
  reject or suspend students
  allocate approved projects
  set individual projects deadlines
  review submissions
  request revision
  approve or reject submissions
  assign examinations
  monitor attempts and results
  send payment instructions
  verify pqyments instructions
  issue certificates
  revoke or reissue certificates
  retry failed workflow emails

  INTERNSHIP_OFFER MANAGER
  manages commercial and campaign configurations
  can:
   create summer internship campaings
   create winter internship campaings
   create regular programs
   create pilot programs
   create bootcamps
   create batches
   configure capacity
   configure dates
   configure regular prices
   configure special prices
   create early bird offers
   activate,pause or close offers
   publish or unpublish campaigns
   pause registrations
   extend registration deadlines
   manage homepage banners
   preview public campaigns
 Cannot:
  activate students
  allocate projects to students
  review submissions
  verfiy payments
  issue certificates
  manage system security

ACADEMIC_CONTENT MANAGER
 manages academic content.
 Can:
  creaye project template
  create projects tasks
  assign program, branch and difficulty
  upload project resources
  create mcq questions
  create options and correct answers
  create examination templates
  configure passing percentage
  configure randomization
  activate approved content
  archive outdated content
  view content-coverage reports

 Cannot:
  activate students
  allocate projects directly to students
  approve students submissions
  verify payments
  manage prices
  issue certificates

REPORTING_AUDIT_VIEWER

read only reporting portal
Can:
  view student registration reports
  view program and campaogn reports
  view enrollment reports
  view project reports
  view examination reports
  view verified revenue reports
  view payment-status repots
  view certificate reports
  view authorized audit logs
  apply report filters
  save personal filters
  generate csv exports
  produce print friendly reports

Cannot:
 modify operational records
 activate students
 allocate projects
 assign examinations
 verify payments
 issue certificates
 change roles
 delete audit logs
 access raw payment proofs by default

STUDENT

Can:
 register
 log in
 manage permitted profile informations
 view interships
 apply or enroll
 view assigned project
 upload submissions
 view revision feedback
 take assigned examination
 view payment instructions
 upload payment proof
 view payment status
 download issued certificate
 access certificate verification

 Students can access only their own data


5. Authetication and team access
 use a custom user model from the beginning
  suggeted fiels
   username
   email
   first_name
   last_name
   role
   must_change_password
   account_status
   is_active
   is_staff
   is_superuser
   last_login
   date_joined

 Account statuses:
  ACTIVE
  INACTIVE
  SUSPENDED
  LOCKED

create team-account management for the super adminsitrator and authorized adminstrator

Support:
  temporary password
  email OTP verification for newly created team accounts
  forced first_login password change
  password reset
  account activation
  account suspension
  account locking
  session revocation
  login audit trail

never hard-code permanent credentials

Provdie a management command or documented createsuperuser process for the first super administrator.


6. Student Prfile
Create StudentProfile

Fields:
  user
  full_name
  phone_number
  enrollment_number
  current_course_or_qualification
  other_course_name (required when current_course_or_qualification is OTHER)
  colege_name
  college_address
  academic_year
  sememster
  branch
  profile_photo (optional)
  status
  activated_by
  activated_at
  created_at
  updated_at

Statuses:
 PENDING
 ACTIVE
 REJECT
 SUSPENDED
 INACTIVE

 new student registrations must initially be PENDING

At registration, require the student's current academic course/qualification. Provide
choices for DIPLOMA, BCA, BTECH, and OTHER; require a course name when OTHER is chosen.
This academic qualification is distinct from a CoderZone Program or Branch and must be
available to authorized administrators and content managers when assigning or preparing
learning content.

 7. Programs and Branches
 Create Branch:
  code
  name
  description
  is_active

 Create Program
  name
  slug
  program_code
  short_description
  full_description
  duration_text
  durations_weeks
  thumbnail
  banner
  eligibilty
  prerequisites
  learning_outcomes
  branch
  difficulty
  is_featured
  is_active
  created_at
  updated_at

prgrams are rusable
do not create separate python program for summer and winter
seasonal differences belong to Campaign and Batch

8. Campaign and Batches
Create InternshipCampaing
Fiels:
  name
  slug
  campaign_code
  campaign_type
  short_descriptions
  full_descriptions
  baner_image
  mobile_banner_image
  display_start
  display_end
  registration_start
  registration_end
  is_featured
  is_published
  registration_paused
  is_cancelled
  cancellation_reason
  created_by
  created_at
  updated_at

Types:
  SUMMER
  WINTER
  REGULAR
  PILOT
  BOOTCAMP
  SPECIAL

Lifecycle:
 DRAFT
 SCHEDULED
 REGISTRATION_OPEN
 REGISTRATION_CLOSED
 IN_PROGRESS
 COMPLETED
 CANCELLED
 ARCHIVED

Create InternshipBatch

 Fields:
  campaign
  program
  batch_code
  name
  description
  start_date
  end_date
  registration_start
  registration_end
  maximum_students
  allow_waitlist
  certificate_template
  project_template
  examination_template
  status
  is_active

Automatically prevent enrollment when:
 Registration has not openend
 Registration has closed
 Batch is full
 Batch is cancelled
 program is inactive


9. Pricing and Offers
Create BatchPrice

Fields:
 batch
 currency
 original_price
 base_price
 is_free
 effective_until
 is_active

Use DecimalField

Create InternshipOffer

Fileds:
  name
  offer_code
  campaign
  batch
  offer_type
  discount_type
  discount_value
  minimum_amount
  maximum_discount
  start_datetime
  end_datetime
  total_usage_limit
  per_student_limit
  usage_count
  auto_apply
  priority
  is_active
  created_by
  created_at
  updated_at

Offer Types:
  EARY_BIRD
  PROMOTIONAL
  FESTIVAL
  SPECIAL
  COUPON

Discount type:
  FLAT
  PERCENTAGE
  FIXED_PRICE

Rules:
 no active offfer means original pricing
 future offer do not apply
 expired offer do not apply
 paused offer do not apply
 final price cannot be negative
 percentage discount cannot exceed 100%
 usage limit must be enforced
 save price and discount snapshots

10. Applications and Enrollments
Create InternshipApplication.

Fields:
 studnet
 batch
 application_number
 application_date
 statement
 supporting_document
 status
 reviewed_by
 reviewd_at
 review_notes

Statuses:
 SUBMITTED
 UNDER_REVIEW
 APPROVED
 REJECTED
 WAITLISTED
 WITHDRAWN

Create Enrollment

Fields:
  student
  batch
  enrollment_number
  enrollment)date
  original_price_snapshot
  offer_name_snapshot
  discount_snapshot
  final_price_snapshot
  currency_snapshpt
  payment_status
  project_status
  examination_status
  certificate_status
  status
  created_at
  updated_at

prevent duplicate active enrollment for the same student and batch

11. Project Management
Create ProjectTemplate
Fields:
  title
  project_code
  program
  branch
  applicable_qualifications (one or more of DIPLOMA, BCA, BTECH, OTHER; allow all)
  category
  difficulty
  description
  objectives
  requirements
  expected_output
  submission_instructions
  suggested_duration_days
  allowed_file_types
  maximum_file_size
  maximum_marks
  passing_marks
  supporting_file
  content_status
  created_by
  approved_by
  created_at
  updated_at

Content statuses:
  DRAFT
  UNDER_REVIEW
  APPROVED
  ACTIVE
  INACTIVE
  ARCHIVED

Project content managers must select one or more applicable academic qualifications and
a difficulty when creating or editing a project. Use the recommended default difficulty
mapping DIPLOMA -> EASY, BCA -> MEDIUM, BTECH -> HARD, and OTHER -> MEDIUM. The content
manager may deliberately change the suggested difficulty; do not infer eligibility
solely from difficulty or silently rewrite it. Keep qualification applicability and
difficulty as distinct fields. Content managers can filter and preview projects by
qualification and difficulty.

Create ProjectAllocation

 enrollement
 project_template
 selected_difficulty
 allocated_by
 allocation_date
 start_date
 due_date
 special_instructions
 status

When allocating a project, require the administrator to choose a difficulty
(EASY, MEDIUM, or HARD). Recommend the default based on the student's registered
qualification using the mapping above, while allowing the authorized administrator to
choose another difficulty. Select one project at random from eligible approved, active
templates matching the student's CoderZone Program, Branch, academic qualification,
and selected difficulty. If no eligible project exists, show an actionable error and do
not create an allocation. Record the selected difficulty and chosen template on the
allocation so it is auditable and stable.

Create ProjectSubmissions:
  allocation
  submission_file
  source_code_link
  live_project_link
  student)notes
  version-number
  submitted_at
  status
  makred_awarded
  reviewer_feedback
  reviewed_by
  reviewed_at
  revision_deadline

Submission statuses:
  DRAFT
  SUBMITTED
  UNDER_REVIEW
  REVISION_REQUESTED
  RESUBMITTED
  APPROVED
  REJECTED

preserve every submission version.

12. Examination system
Create:
 QuestionCategory
 QuestionBank
 QuestionOption
 ExaminationTemplate
 ExaminationAssignment
 ExamAttempt
 AttemptQuestion
 StudentAnswer

QuestionBank Fileds:
 program
 branch
 applicable_qualifications (one or more of DIPLOMA, BCA, BTECH, OTHER; allow all)
 category
 question_text
 explanantion
 difficulty
 marks
 negative_marks
 content_status
 created_by

 QuestionOption:
  question
  option_text
  is_correct

 ExaminationTemplate:
  program
  branch
   question_category
   title
   instructions
   total_questions (fixed at 20)
  time_limit_minutes
  passing_percentage
  maximum_attempts
  randomize_questions
  randomize_options
  is_active

ExaminationAssignment must store its selected difficulty and the fixed question snapshot.

  Random selection unit:
   use active approved questions
   match program
   match branch
   match the student's registered academic qualification
   match the examination template's configured question category
   match the administrator-selected difficulty
   select and persist exactly 20 questions when the administrator creates the
   examination assignment; attempts use this saved assignment question set

Content managers must select academic qualification applicability and difficulty for
each MCQ question, independently from its question category. Recommend the same initial
difficulty mapping as projects (DIPLOMA -> EASY, BCA -> MEDIUM, BTECH -> HARD,
OTHER -> MEDIUM), but permit content managers to change the suggested value. Content
managers must be able to filter and preview questions by qualification and difficulty.

When an administrator creates an examination assignment, require a difficulty selection
(EASY, MEDIUM, or HARD), recommending the value derived from the student's registered
qualification while allowing an authorized administrator to choose another value.
Randomly select exactly 20 active, approved questions matching the student's Program,
Branch, academic qualification, configured question category, and selected difficulty.
Select and persist the question set and assignment difficulty when the administrator
creates the assignment, so it cannot change on refresh or retry. If fewer than 20
eligible questions exist, show an actionable error and do not create an incomplete
assignment. Examination templates must use the configured question category and enforce
exactly 20 questions. The selection and grading must remain server-side; never expose
correct answers to students.

All scoring must occur on the server
students must not recieve correct answer before submission.

13.Payments

Create payment
Fields:
  enrollment
  transaction_id
  original_amount
  discount_amount
  final_amoount
  amount_paid
  currency
  payment_method
  payment_reference
  payment_proof
  status
  rejection_reason
  submitted_at
  verified_by
  verified_at
  created_at
  updated_at

Statuses
  NOT_REQUIED
  PENDING
  SUBMIITED
  UNDER_REVIEW
  VERIFIED
  REJECTED
  REFUNDED
  FAILED

Rules;
 free program use NOT_REQUIRED
 uploading proof never auto-verifies payment
 Administrator verification is manual
 Duplicate transaction references must be detected
 certificate eligibilty requires VERIFIED or NOT_REQUIRED.

support a configured payment QR image and payment instruction.


14. Certificates
Create CertificateTemplate
Fileds:
  name
  template_code
  certificate_type
  title
  subtitle
  body_text
  footer_text
  backgroud_image
  logo
  primary_color
  secondary_color
  text_color
  signatory_name
  signatory_designation
  signature_image
  organization_name
  show_progam
  show_campaign
  show_batch
  show_duration
  show_score
  sho_issue_date
  show_certificate_id
  shpw_qr
  page_orientation
  is_active

Types:
  INTERNSHIP
  COURSE_COMPLETION
  PROJECT_COMPLETION
  BOOTCAMP
  PARTICIPATION
  CUSTOM

Provide controlled placeholders:
 {{student_name}}
 {{program_name}}
 {{campaign_name}}
 {{batch_name}}
 {{project_name}}
 {{start_date}}
 {{end_date}}
 {{duration}}
 {{score}}
 {{issue_date}}
 {{certficate_number}}
 {{verification_url}}

Create certificate:
 enrollment
 template
 certificate_number
 verification_code
 student_name_snapshot
 program_name_snapshot
 campaign_name_snapshot
 batch_name_snapshot
 issue_date
 pdf-file
 jpg_file
 qr_code
 status
 issued_by
 revoked_at
 revoked_by
 revocation_reason

Statuses:
  VALID
  REVOKED
  EXPIRED
  REISSUED

 Number formate
 CZ-(YEAR)-{PROGRAM-CODE}-{SEQUENCE}
 issued certificate must remain historically unchanged after template modifications

15. Certificate Eligibilty
Create one reusable eligilbilty service

Eligilbity requires:
  student active
  enrollment confirmed or completd
  project approved
  examination passed
  payment verfied or not required
  certificate not already issued

Return:
eligible
missing requiredments
blocking resons
existing certificates



16. Public verification
Create
/verify-certificate/
Verify using
 certificate number
 qr verification url

show
 status
 student name
 program
 campaign
 project if enabled
 issue date
 certificate number
 issuer

possible results

 VALID
 REVOKED
 EXPIRED
 NOT FOUND
do not show private student information


17.  email notificatiobs
Create
 EmailTemplate
 Notification
 EmailDeliveryLog

Send emails for:
  Registration recieved
  Student activated
  Registration rejected
  Enrollment confirmed
  Project allocated
  Project deadline changed
  Project submission recieved
  Revision requested
  Resubmisubmission received
  Project approved
  Project rejected
  Examination assigned
  Examination result
  Payment instructions with QR
  Paymnet proof recieved
  Payment verified
  Paymnet rejected
  Certificate issued
  Certificate revoked
  Certificate reissued
  Team account created
  Password reset

   Statuses:
    PENDING
    SENT
    FAILED
    RETRYING
email failure must not corrupt workflow state
Administrator can retry failed email delivery

18. Reporting
Create read-only reporting portal
/reports-dashboard
Reports:
Students:
  Registrations
  Pending registrations
  Active students
  Suspended students
  Registrations by branch
  Registration by date

Program adn Campaigns
 active programs
 campaign enrollment
 batch enrollment
 occupied seats
 available seats
 offer usage

Projects:
  Templates by program
  allocations
  pending submissions
  revision requests
  approvals
  rejections
  late submissions

Examinations:
  Assignments
  Attempts
  Pass count
  Fail count
  Pass percentage
  avergae score
  Qustion coverage

Finance
  Verified revenue
  revenue by program
  revenue b campaign
  revenue by batch
  discounts
  pending payments
  rejected payments
  payment menthods

only verified payments count as realized revenue

Certificates
  issues
  valid
  revoked
  reissued
  eligible but not issued

Audit
  USer
  Role
  Action
  Entity
  Timestamp
  Result

Support:
 date filters
 program filters
 campaign filters
 batch filters
 status filters
 CSV export
 print layout
 export audit history

protect exports against spreadsheet formula injection.


19. Audit logging
 Create AuditLog
 Field:
   user
   user_role
   action
   entity_type
   entity_id
   description
   old_value
   new-values
   IP_address
   user_agent
   timestamp
   result_status

  Log:
    Authentication
    Account managemnt
    student activation
    campaign publication
    price changes
    offer changes
    project creation
    question creation
    project allocation
    submission review
    Examination assignment
    Payment verification
    certificate issuance
    certificate revocation
    report generation
    report export

  never log secrets or passwords

20. Dashboard:
Create:
  /admin-dashboard/
  /internship_manager/
  /content-manager/
  /reports-dasbhoard/
  /student-dashboard/

each dashboard must have:
 responsive sidebar
 dashboard cards
 search
 filters
 pagination
 status badges
 breadcrumbs
 confirmation dialogs
 empty states
 accessible forms
 role name in header
 account menu
 change password page
 logout


21. Security
implement:
  custom user model
  django password hashing
  django permissions and groups
  server side authorization
  object ownership checks
  CSFR protection
  secure sessions
  login-attempt protection
  forced password change
  file-extension validation
  MIME validation
  file-size validation
  random stored filenames
  protected pricate media
  environment vairalbles
  secure production settings
  audit logging
  sensitive-field masking

22. Database operations and backups

Use PostgreSQL as the configured database for development, testing, and production.
Load the database name, host, port, username, password, and other connection settings
from environment variables. Never commit credentials. Use Django migrations and keep
the application compatible with standard PostgreSQL operations.

Implement unattended PostgreSQL database backups using `pg_dump`:

- Run a full backup automatically every day at exactly 02:00 `Asia/Kolkata`, regardless
  of the production server's timezone. Use an explicitly timezone-aware scheduler or
  schedule at 20:30 UTC (which is 02:00 the following day in India Standard Time,
  UTC+05:30, which does not observe daylight saving time). Document and verify the
  chosen scheduler's effective local execution time.
- Make backup destination/storage provider, credentials, retention period, and related
  settings configurable through environment variables. Keep secrets out of logs,
  command output, health responses, and audit records.
- Store backups remotely where configured. If a temporary local artifact is required
  for upload, delete it automatically only after successful upload; retain it and report
  failure if upload does not succeed.
- Apply configurable retention to database backup artifacts.
- Provide a manual backup operation and a verification operation for backup files.
  Verification must at minimum check that the artifact is readable and structurally
  valid (for example, inspect a custom-format dump with `pg_restore --list`); document
  a restore-to-isolated-database test for validating recoverability.
- Expose a protected health/status command or endpoint reporting the last successful
  backup, last failed backup, filename, timestamp, and size. Do not expose storage
  credentials or other secrets. Record enough durable status outside the database
  being backed up, or use an external monitoring destination, so database failure does
  not erase all backup status evidence.
- Document setup, restore, retention, scheduling, required environment variables, and
  operational failure recovery.

Back up Django media files separately from PostgreSQL database backups; a database
backup alone does not protect uploaded files. Use a configurable media backup storage
strategy, separate credentials/configuration and retention as appropriate, and ensure
private student submissions, payment proofs, and other protected files remain private
in backup storage. Document and verify media restore behavior.

Backups must execute automatically without manual intervention. Test scheduling,
artifact integrity, upload failure handling, retention, status reporting, manual
creation, database restore, and media restore.

23. Testing
  test:
    authentication
    role redirects
    role permissions
    student registration
    student activation
    campaign lifecycle
    offers
    oroginalprice fallback
    enrollment
    project allocation
    submission versions
    project review
    question security
    random selection
    server grading
    payment QR
    manual verification
    certificate eligibilty
    unique certificate numbers
    QR verification
    Reporting aggregation
    CSV safety
    Email logging
    Audit logging

    ----
















```
````
