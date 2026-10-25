# CodeAxis Entity-Relationship and Data Flow Diagrams

This document describes the **implemented** CodeAxis data model and the main
application data flows. The ER diagram covers all 41 application-owned Django
models registered in the project when this document was prepared. Entity names
are readable aliases for the Django models. A complete alias-to-model map is
included below the ER diagram.

The diagram is based on the model definitions in the repository, not on the
older conceptual relationship sketch in the README. When implementation
changes, update this document from the model definitions and migrations.

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    USER {
        int id PK
        string username UK
        string email UK
        string role
        string account_status
    }
    TEAM_EMAIL_OTP {
        int id PK
        int user_id FK
        string code_hash
        datetime expires_at
        datetime used_at
    }
    LOGIN_ATTEMPT {
        int id PK
        string username
        string ip_address
        boolean successful
        datetime created_at
    }
    STUDENT_PROFILE {
        int id PK
        int user_id FK
        int branch_id FK
        int activated_by_id FK
        string enrollment_number UK
        string status
    }
    BRANCH {
        int id PK
        string code UK
        string name UK
        boolean is_active
    }
    PROGRAM {
        int id PK
        int branch_id FK
        string name UK
        string slug UK
        string program_code UK
        boolean is_active
    }
    INTERNSHIP_CAMPAIGN {
        int id PK
        int created_by_id FK
        string slug UK
        string campaign_code UK
        string status
    }
    INTERNSHIP_BATCH {
        int id PK
        int campaign_id FK
        int program_id FK
        string batch_code
        string status
    }
    INTERNSHIP_APPLICATION {
        int id PK
        int student_id FK
        int batch_id FK
        int reviewed_by_id FK
        string application_number UK
        string status
    }
    ENROLLMENT {
        int id PK
        int student_id FK
        int batch_id FK
        int application_id FK
        int offer_id FK
        string enrollment_number UK
        decimal original_price_snapshot
        decimal discount_snapshot
        decimal final_price_snapshot
        string payment_status
        string project_status
        string examination_status
        string certificate_status
    }
    BATCH_PRICE {
        int id PK
        int batch_id FK
        string currency
        decimal original_price
        decimal base_price
        boolean is_active
    }
    INTERNSHIP_OFFER {
        int id PK
        int campaign_id FK
        int batch_id FK
        int created_by_id FK
        string offer_code UK
        decimal discount_value
        datetime start_datetime
        datetime end_datetime
        boolean is_active
    }
    PROJECT_CATEGORY {
        int id PK
        string slug UK
        string name UK
        boolean is_active
    }
    PROJECT_TEMPLATE {
        int id PK
        int program_id FK
        int branch_id FK
        int category_id FK
        int created_by_id FK
        int approved_by_id FK
        string project_code UK
        string content_status
    }
    PROJECT_ALLOCATION {
        int id PK
        int enrollment_id FK
        int project_template_id FK
        int allocated_by_id FK
        date due_date
        string status
    }
    PROJECT_SUBMISSION {
        int id PK
        int allocation_id FK
        int reviewed_by_id FK
        int version_number
        string status
        decimal marks_awarded
    }
    QUESTION_CATEGORY {
        int id PK
        string slug UK
        string name UK
        boolean is_active
    }
    QUESTION_BANK {
        int id PK
        int program_id FK
        int branch_id FK
        int category_id FK
        int created_by_id FK
        int approved_by_id FK
        string difficulty
        string content_status
    }
    QUESTION_OPTION {
        int id PK
        int question_id FK
        string option_text
        boolean is_correct
    }
    EXAMINATION_TEMPLATE {
        int id PK
        int program_id FK
        int branch_id FK
        int question_category_id FK
        string title
        int total_questions
        decimal passing_percentage
    }
    EXAMINATION_ASSIGNMENT {
        int id PK
        int enrollment_id FK
        int template_id FK
        int assigned_by_id FK
        string status
    }
    EXAM_ATTEMPT {
        int id PK
        int assignment_id FK
        int attempt_number
        string status
        decimal score
    }
    ATTEMPT_QUESTION {
        int id PK
        int attempt_id FK
        int question_id FK
        int question_order
    }
    STUDENT_ANSWER {
        int id PK
        int attempt_id FK
        int question_id FK
        int selected_option_id FK
    }
    PAYMENT {
        int id PK
        int enrollment_id FK
        int verified_by_id FK
        string transaction_id UK
        decimal original_amount
        decimal discount_amount
        decimal final_amount
        decimal amount_paid
        string payment_method
        string status
        string payment_proof
    }
    CERTIFICATE_TEMPLATE {
        int id PK
        int created_by_id FK
        int approved_by_id FK
        string template_code UK
        string content_status
    }
    CERTIFICATE {
        int id PK
        int enrollment_id FK
        int template_id FK
        int issued_by_id FK
        int revoked_by_id FK
        int reissued_by_certificate_id FK
        string certificate_number UK
        string verification_code UK
        string status
    }
    EMAIL_TEMPLATE {
        int id PK
        int created_by_id FK
        string event
        string name
        boolean is_active
    }
    NOTIFICATION {
        int id PK
        int recipient_id FK
        string recipient_role
        string event
        boolean is_read
    }
    EMAIL_DELIVERY_LOG {
        int id PK
        int email_template_id FK
        int notification_id FK
        string event
        string recipient
        string status
        int attempts
    }
    SAVED_FILTER {
        int id PK
        int user_id FK
        string report_key
        string name
    }
    EXPORT_HISTORY {
        int id PK
        int user_id FK
        string report_key
        string status
        datetime created_at
    }
    AUDIT_LOG {
        int id PK
        int user_id FK
        string user_role
        string action
        string entity_type
        string entity_id
        string result_status
    }
    CONTACT_MESSAGE {
        int id PK
        string name
        string email
        string subject
        boolean handled
    }
    BACKUP_RECORD {
        int id PK
        string kind
        string status
        string filename
        int size_bytes
        datetime started_at
        datetime finished_at
    }
    AMBASSADOR_PROFILE {
        int id PK
        int user_id FK
        int verified_certificate_id FK
        int activated_by_id FK
        string category
        string status
        string referral_code UK
    }
    AMBASSADOR_PROGRAM_CONFIG {
        int id PK
        int changed_by_id FK
        boolean is_active
        datetime changed_at
    }
    AMBASSADOR_REFERRAL {
        int id PK
        int ambassador_id FK
        int student_id FK
        string ambassador_category
        string status
        datetime referred_at
    }
    REWARD_TRANSACTION {
        int id PK
        int ambassador_id FK
        int referral_id FK
        int enrollment_id FK
        int payment_id FK
        int created_by_id FK
        decimal amount
        string transaction_type
        string reference UK
    }
    WITHDRAWAL_CLAIM {
        int id PK
        int ambassador_id FK
        int reviewer_id FK
        int ledger_transaction_id FK
        decimal amount
        string status
        decimal reserved_amount
    }
    AMBASSADOR_CERTIFICATE {
        int id PK
        int ambassador_id FK
        int issued_by_id FK
        int revoked_by_id FK
        string certificate_number UK
        string verification_code UK
        string status
    }

    USER ||--o{ TEAM_EMAIL_OTP : user
    USER ||--o| STUDENT_PROFILE : owns
    USER o|--o{ STUDENT_PROFILE : activates
    BRANCH o|--o{ STUDENT_PROFILE : branch
    BRANCH ||--o{ PROGRAM : groups
    USER o|--o{ INTERNSHIP_CAMPAIGN : creates
    INTERNSHIP_CAMPAIGN ||--o{ INTERNSHIP_BATCH : contains
    PROGRAM ||--o{ INTERNSHIP_BATCH : offered_as
    STUDENT_PROFILE ||--o{ INTERNSHIP_APPLICATION : applies
    INTERNSHIP_BATCH ||--o{ INTERNSHIP_APPLICATION : receives
    USER o|--o{ INTERNSHIP_APPLICATION : reviews
    STUDENT_PROFILE ||--o{ ENROLLMENT : enrolls
    INTERNSHIP_BATCH ||--o{ ENROLLMENT : has
    INTERNSHIP_APPLICATION o|--o{ ENROLLMENT : may_convert_to
    INTERNSHIP_OFFER o|--o{ ENROLLMENT : applied_offer
    INTERNSHIP_BATCH ||--o{ BATCH_PRICE : priced_by
    INTERNSHIP_CAMPAIGN o|--o{ INTERNSHIP_OFFER : campaign_scope
    INTERNSHIP_BATCH o|--o{ INTERNSHIP_OFFER : batch_scope
    USER o|--o{ INTERNSHIP_OFFER : creates
    PROGRAM ||--o{ PROJECT_TEMPLATE : defines
    BRANCH ||--o{ PROJECT_TEMPLATE : targets
    PROJECT_CATEGORY ||--o{ PROJECT_TEMPLATE : classifies
    USER o|--o{ PROJECT_TEMPLATE : authors
    USER o|--o{ PROJECT_TEMPLATE : approves
    ENROLLMENT ||--o| PROJECT_ALLOCATION : receives
    PROJECT_TEMPLATE ||--o{ PROJECT_ALLOCATION : allocated_template
    USER o|--o{ PROJECT_ALLOCATION : allocates
    PROJECT_ALLOCATION ||--o{ PROJECT_SUBMISSION : receives
    USER o|--o{ PROJECT_SUBMISSION : reviews
    PROGRAM ||--o{ QUESTION_BANK : scopes
    BRANCH ||--o{ QUESTION_BANK : targets
    QUESTION_CATEGORY ||--o{ QUESTION_BANK : categorizes
    USER o|--o{ QUESTION_BANK : authors
    USER o|--o{ QUESTION_BANK : approves
    QUESTION_BANK ||--o{ QUESTION_OPTION : offers
    PROGRAM ||--o{ EXAMINATION_TEMPLATE : scopes
    BRANCH ||--o{ EXAMINATION_TEMPLATE : targets
    QUESTION_CATEGORY ||--o{ EXAMINATION_TEMPLATE : draws_from
    ENROLLMENT ||--o| EXAMINATION_ASSIGNMENT : receives
    EXAMINATION_TEMPLATE ||--o{ EXAMINATION_ASSIGNMENT : assigned_template
    USER o|--o{ EXAMINATION_ASSIGNMENT : assigns
    EXAMINATION_ASSIGNMENT ||--o{ EXAM_ATTEMPT : permits
    EXAM_ATTEMPT ||--o{ ATTEMPT_QUESTION : snapshots
    QUESTION_BANK ||--o{ ATTEMPT_QUESTION : selected_question
    EXAM_ATTEMPT ||--o{ STUDENT_ANSWER : contains
    QUESTION_BANK ||--o{ STUDENT_ANSWER : answered_question
    QUESTION_OPTION ||--o{ STUDENT_ANSWER : selected_option
    ENROLLMENT ||--o| PAYMENT : payment_record
    USER o|--o{ PAYMENT : verifies
    ENROLLMENT ||--o| CERTIFICATE : issued_for
    CERTIFICATE_TEMPLATE ||--o{ CERTIFICATE : renders
    USER o|--o{ CERTIFICATE_TEMPLATE : authors
    USER o|--o{ CERTIFICATE_TEMPLATE : approves
    USER o|--o{ CERTIFICATE : issues
    USER o|--o{ CERTIFICATE : revokes
    CERTIFICATE o|--o{ CERTIFICATE : reissues_from
    USER o|--o{ EMAIL_TEMPLATE : authors
    USER o|--o{ NOTIFICATION : receives
    EMAIL_TEMPLATE o|--o{ EMAIL_DELIVERY_LOG : used_by
    NOTIFICATION o|--o{ EMAIL_DELIVERY_LOG : linked_to
    USER ||--o{ SAVED_FILTER : saves
    USER o|--o{ EXPORT_HISTORY : exports
    USER o|--o{ AUDIT_LOG : performs
    USER ||--o| AMBASSADOR_PROFILE : owns
    CERTIFICATE o|--o{ AMBASSADOR_PROFILE : claimed_and_verified
    USER o|--o{ AMBASSADOR_PROFILE : activates
    USER o|--o{ AMBASSADOR_PROGRAM_CONFIG : changes
    AMBASSADOR_PROFILE ||--o{ AMBASSADOR_REFERRAL : owns
    STUDENT_PROFILE ||--o| AMBASSADOR_REFERRAL : attributed_student
    AMBASSADOR_PROFILE ||--o{ REWARD_TRANSACTION : ledger
    AMBASSADOR_REFERRAL o|--o{ REWARD_TRANSACTION : reward_for
    ENROLLMENT o|--o{ REWARD_TRANSACTION : qualifying_enrollment
    PAYMENT o|--o{ REWARD_TRANSACTION : verified_payment
    USER o|--o{ REWARD_TRANSACTION : records
    AMBASSADOR_PROFILE ||--o{ WITHDRAWAL_CLAIM : requests
    USER o|--o{ WITHDRAWAL_CLAIM : reviews
    REWARD_TRANSACTION o|--o{ WITHDRAWAL_CLAIM : settles
    AMBASSADOR_PROFILE ||--o{ AMBASSADOR_CERTIFICATE : earns
    USER o|--o{ AMBASSADOR_CERTIFICATE : issues
    USER o|--o{ AMBASSADOR_CERTIFICATE : revokes
```

### Entity alias map

| Diagram entity | Django model |
|---|---|
| `USER` | `accounts.User` |
| `TEAM_EMAIL_OTP` | `accounts.TeamEmailOTP` |
| `LOGIN_ATTEMPT` | `accounts.LoginAttempt` |
| `STUDENT_PROFILE` | `students.StudentProfile` |
| `BRANCH` | `programs.Branch` |
| `PROGRAM` | `programs.Program` |
| `INTERNSHIP_CAMPAIGN` | `campaigns.InternshipCampaign` |
| `INTERNSHIP_BATCH` | `campaigns.InternshipBatch` |
| `INTERNSHIP_APPLICATION` | `enrollments.InternshipApplication` |
| `ENROLLMENT` | `enrollments.Enrollment` |
| `BATCH_PRICE` | `pricing.BatchPrice` |
| `INTERNSHIP_OFFER` | `pricing.InternshipOffer` |
| `PROJECT_CATEGORY` | `projects.ProjectCategory` |
| `PROJECT_TEMPLATE` | `projects.ProjectTemplate` |
| `PROJECT_ALLOCATION` | `projects.ProjectAllocation` |
| `PROJECT_SUBMISSION` | `projects.ProjectSubmission` |
| `QUESTION_CATEGORY` | `examinations.QuestionCategory` |
| `QUESTION_BANK` | `examinations.QuestionBank` |
| `QUESTION_OPTION` | `examinations.QuestionOption` |
| `EXAMINATION_TEMPLATE` | `examinations.ExaminationTemplate` |
| `EXAMINATION_ASSIGNMENT` | `examinations.ExaminationAssignment` |
| `EXAM_ATTEMPT` | `examinations.ExamAttempt` |
| `ATTEMPT_QUESTION` | `examinations.AttemptQuestion` |
| `STUDENT_ANSWER` | `examinations.StudentAnswer` |
| `PAYMENT` | `payments.Payment` |
| `CERTIFICATE_TEMPLATE` | `certificates.CertificateTemplate` |
| `CERTIFICATE` | `certificates.Certificate` |
| `EMAIL_TEMPLATE` | `notifications.EmailTemplate` |
| `NOTIFICATION` | `notifications.Notification` |
| `EMAIL_DELIVERY_LOG` | `notifications.EmailDeliveryLog` |
| `SAVED_FILTER` | `reports.SavedFilter` |
| `EXPORT_HISTORY` | `reports.ExportHistory` |
| `AUDIT_LOG` | `audit.AuditLog` |
| `CONTACT_MESSAGE` | `core.ContactMessage` |
| `BACKUP_RECORD` | `core.BackupRecord` |
| `AMBASSADOR_PROFILE` | `ambassadors.AmbassadorProfile` |
| `AMBASSADOR_PROGRAM_CONFIG` | `ambassadors.AmbassadorProgramConfig` |
| `AMBASSADOR_REFERRAL` | `ambassadors.Referral` |
| `REWARD_TRANSACTION` | `ambassadors.RewardTransaction` |
| `WITHDRAWAL_CLAIM` | `ambassadors.WithdrawalClaim` |
| `AMBASSADOR_CERTIFICATE` | `ambassadors.AmbassadorCertificate` |

### ERD interpretation and constraints

- `PK` is a primary key; `FK` is a foreign key; `UK` is unique. Nullability
  and one-to-one cardinality are represented by the relationship endpoints;
  foreign keys are not marked as required in the entity attributes.
- For each Mermaid relationship, the marker nearest an entity describes the
  count of that entity per related row. `o|` means zero or one, `||` exactly
  one, and `o{` zero or many.
- A student may apply at most once to a given batch; an enrollment is unique
  for a student and batch. An application link on an enrollment is optional.
- An enrollment can have at most one project allocation, examination
  assignment, payment and certificate. Project submissions are versioned per
  allocation.
- Additional composite uniqueness rules are enforced for exam-attempt numbers,
  the question order and question set within an attempt, one answer per
  question per attempt, and saved-filter names per user/report. Only one
  active email template may exist per event.
- Each student profile can have at most one ambassador referral. Referral
  rewards are protected by a conditional uniqueness constraint per referral
  and transaction type (for referral rewards and milestone bonuses). Only one
  valid ambassador certificate may exist per ambassador.
- `USER.role` and workflow status fields are Django choice fields, not separate
  role/status tables. Django's inherited user/group/permission and session
  tables are framework infrastructure and are not expanded in this
  application-model ERD. The project has no marketing-owned model tables at
  this time.
- Monetary values use decimal fields. Enrollment prices and ambassador
  referral categories are preserved as snapshots to retain historical context.
- `QUESTION_OPTION.is_correct` is shown because it is a stored schema field;
  it must remain server-side and must not be included in student-facing
  assessment data before submission.
- File fields in the ERD store references, not the file contents. Project
  submissions, payment proofs and other private files are held in protected
  media storage.
- `CONTACT_MESSAGE`, `BACKUP_RECORD`, `LOGIN_ATTEMPT` and notification/report
  models are included even though they are not part of the core enrollment
  chain.

## 2. Data Flow Diagrams

### Level 0 — System context

The system boundary is the CodeAxis Django application. Internal data stores
and subprocesses are intentionally hidden at this level.

```mermaid
flowchart LR
    VISITOR[/Public visitor/]
    STUDENT[/Student/]
    AMBASSADOR[/Ambassador/]
    OPS[/Authorized team roles/]
    MAIL[/Configured email provider/]
    BACKUP[/Configured backup destination/]
    APP([P0 CodeAxis Internship and Certification Portal])

    VISITOR -->|Browse public pages, contact, verify certificate| APP
    APP -->|Public pages, contact acknowledgement, verification result| VISITOR
    STUDENT -->|Registration, sign-in, applications, submissions, exam answers, payment proof| APP
    APP -->|Dashboard, workflow status, feedback, results, certificates| STUDENT
    AMBASSADOR -->|Application, sign-in, referral and payout requests| APP
    APP -->|Approval status, referral dashboard, reward and claim status| AMBASSADOR
    OPS -->|Role-authorized account, campaign, academic, finance and review actions| APP
    APP -->|Dashboards, records, reports and action outcomes| OPS
    APP -->|Transactional and workflow email messages| MAIL
    MAIL -->|Delivery result| APP
    APP -->|Configured database and media backup artifacts| BACKUP
    BACKUP -->|Upload result| APP
```

### Level 1 — Main application processes and stores

`D1` is the PostgreSQL application database. `D2` is protected media storage.
The configured backup destination is shown as an external entity. These are
logical data stores for the diagram; they do not imply separate PostgreSQL
databases or schemas.

```mermaid
flowchart LR
    VISITOR[/Public visitor/]
    STUDENT[/Student/]
    AMBASSADOR[/Ambassador/]
    ADMIN[/Administrator and Super Administrator/]
    OFFER[/Internship Offer Manager/]
    CONTENT[/Academic Content Manager/]
    REPORTER[/Reporting and Audit Viewer/]
    AMB_MANAGER[/Ambassador Manager/]
    MAIL[/Configured email provider/]
    BACKUP_DEST[/Configured backup destination/]

    P1([1.0 Identity, registration and access control])
    P2([2.0 Program, campaign, pricing, application and enrollment])
    P3([3.0 Project allocation, submissions and examinations])
    P4([4.0 Payment verification, certificates and public verification])
    P5([5.0 Ambassador referrals, rewards, claims and certificates])
    P6([6.0 Notifications and email delivery])
    P7([7.0 Reports and audit])
    P8([8.0 Public contact])
    P9([9.0 Scheduled/manual backup and status])

    D1[(D1 PostgreSQL application data)]
    D2[(D2 Protected media files)]

    STUDENT -->|Registration, credentials, profile changes| P1
    AMBASSADOR -->|Application, credentials| P1
    ADMIN -->|Team account and access administration| P1
    P1 -->|Account/profile result and authorized session| STUDENT
    P1 -->|Pending application/account result| AMBASSADOR
    P1 -->|Account-management result| ADMIN
    P1 <-->|Users, roles, profiles, OTP hashes, login attempts| D1

    VISITOR -->|Browse and campaign inquiries| P2
    STUDENT -->|Campaign selection and application/enrollment request| P2
    OFFER -->|Campaign, batch, price and offer configuration| P2
    ADMIN -->|Application review and student activation| P2
    P2 -->|Campaign details, application and enrollment status| STUDENT
    P2 -->|Operational workflow result| ADMIN
    P2 <-->|Branches, programs, campaigns, batches, prices, offers, applications and enrollments| D1

    STUDENT -->|Project files, source links, exam responses| P3
    ADMIN -->|Project allocation/review and examination assignment| P3
    CONTENT -->|Project and question content, examination templates| P3
    P3 -->|Assignments, feedback and examination results| STUDENT
    P3 -->|Workflow and review results| ADMIN
    P3 <-->|Project and examination records, milestone status| D1
    P3 <-->|Private project submissions and supporting files| D2

    STUDENT -->|Payment proof and certificate request/status query| P4
    ADMIN -->|Payment verification and certificate issuance/revocation| P4
    VISITOR -->|Certificate verification code or QR request| P4
    P4 -->|Payment status and issued certificate| STUDENT
    P4 -->|Verification status only| VISITOR
    P4 <-->|Payments, verification records, certificate records and templates| D1
    P4 <-->|Private payment proofs and generated certificate files| D2

    AMBASSADOR -->|Dashboard, payout claim and certificate status requests| P5
    AMB_MANAGER -->|Application activation, status and audited reward actions| P5
    P5 -->|Referral progress, ledger, claim and certificate status| AMBASSADOR
    P5 <-->|Ambassador profiles, referrals, reward ledger, claims and program config| D1
    P2 -->|Referred student and validated referral code| P5
    P3 -->|Project/exam completion milestone| P5
    P4 -->|Manually verified qualifying payment| P5
    P5 -->|Queued workflow notification| P6

    ADMIN -->|Operational report requests and filters| P7
    REPORTER -->|Read-only report and audit requests, export filters| P7
    P7 -->|Reports and export status| ADMIN
    P7 -->|Authorized reports and exports| REPORTER
    P7 <-->|Read-only operational data; saved filters, export history and audit events| D1

    VISITOR -->|Contact form submission| P8
    P8 -->|Acknowledgement| VISITOR
    P8 -->|Contact message data| D1

    P1 -->|Account/workflow events| P6
    P2 -->|Application/enrollment events| P6
    P3 -->|Project/examination events| P6
    P4 -->|Payment/certificate events| P6
    P6 -->|Rendered message and delivery attempt| MAIL
    MAIL -->|Sent/failed result| P6
    P6 <-->|Notification, template and delivery-log records| D1

    P9 -->|Read database and media for backup| D1
    P9 -->|Read media files for backup| D2
    P9 -->|Upload verified backup artifact| BACKUP_DEST
    BACKUP_DEST -->|Upload completion/failure| P9
    P9 -->|Backup run and status metadata| D1
    P9 -->|Health/status result| ADMIN
```

### DFD notes

- Each application request is authenticated and authorized server-side where
  required. The diagram groups role-specific permissions for readability; it
  does not imply that every role can access every process.
- The student/ambassador workflow is event-driven: the project/examination
  process records completion milestones, and payment verification supplies
  the verified-payment milestone. The ambassador service determines referral
  reward eligibility and writes ledger entries idempotently.
- Email delivery failures are recorded and retriable; they do not roll back
  the business workflow.
- Sensitive uploads are stored as private media, not made public by the
  diagrams. Student-facing exam flows never receive correct-answer data
  before submission. Public certificate verification returns verification
  status, not private student files or internal notes.
- Backup artifacts are separate from application records. Database/media
  backup configuration and credentials are supplied through environment
  settings; credential values are not represented as data flows.
- Mermaid flowcharts are used as the portable DFD notation in this Markdown
  file. The level 0 and level 1 diagrams use the same system boundary and
  functional scope.

## 3. Source references

- [Project master specification](../CODEAXIS_MASTER_SPEC.md)
- [Implementation status](../IMPLEMENTATION_STATUS.md)
- [Ambassador program specification](../ambassador_guide.md)
- [Django model definitions](../accounts/models.py), [student models](../students/models.py),
  [program models](../programs/models.py), [campaign models](../campaigns/models.py),
  [enrollment models](../enrollments/models.py), [pricing models](../pricing/models.py),
  [project models](../projects/models.py), [examination models](../examinations/models.py),
  [payment models](../payments/models.py), [certificate models](../certificates/models.py),
  [notification models](../notifications/models.py), [report models](../reports/models.py),
  [audit models](../audit/models.py), [ambassador models](../ambassadors/models.py),
  and [core models](../core/models.py).
