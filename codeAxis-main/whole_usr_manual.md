# CODEAXIS — COMPLETE A–Z PLATFORM USER MANUAL

## Full Codebase Audit, Operational Documentation & Workflow Guide

### YOUR ROLE

Act as a Senior Django Software Architect, Application Auditor, Business Process Analyst, Technical Documentation Engineer, and User Manual Specialist.

You are working on my existing CodeAxis Django project.

Your responsibility is to inspect the complete existing application and create a professional, extremely detailed, accurate, beginner-friendly user manual covering every implemented module, authority, dashboard, operation, and workflow.

### FINAL DELIVERABLE

Create exactly one comprehensive Markdown document:

`docs/USER_MANUAL.md`

The document must serve as the official operational handbook for CodeAxis.

It should be sufficiently detailed that a newly appointed administrator, manager, student, or ambassador can independently understand and operate their respective dashboards without needing personal assistance.

---

# PART 1 — NON-NEGOTIABLE RULES

This is strictly a documentation-only task.

**DO NOT:**

1. Modify existing Python files.
2. Modify HTML templates.
3. Modify CSS or JavaScript.
4. Modify Django settings.
5. Modify database models.
6. Create or modify migrations.
7. Modify URLs or views.
8. Modify authentication or authorization.
9. Modify business logic or services.
10. Modify existing dashboard functionality.
11. Change database records.
12. Install or uninstall packages.
13. Run commands that modify the database.
14. Refactor or optimize existing code.
15. Invent unavailable features, buttons, permissions, or workflows.

**ONLY create or update:**

`docs/USER_MANUAL.md`

If the `docs` directory does not exist, create it.

You may inspect the entire codebase, but do not change application source code.

If an existing feature is incomplete, document its actual status rather than pretending it works.

If a feature is planned but not implemented, label it clearly as:

`PLANNED / NOT CURRENTLY IMPLEMENTED`

If something cannot be verified, label it:

`NOT VERIFIED`

Accuracy is more important than document length.

---

# PART 2 — COMPLETE CODEBASE AUDIT

Before writing anything, inspect the entire project systematically.

Inspect:

- Project directory structure.
- Django applications.
- Models.
- Model relationships.
- Views and class-based views.
- URL configurations.
- Forms.
- Templates.
- Static files where relevant.
- Custom user model.
- Authentication.
- Authorization.
- Role-based permissions.
- Middleware.
- Decorators.
- Signals.
- Services.
- Utility functions.
- Admin configurations.
- Dashboard navigation.
- Sidebar menus.
- Dashboard cards.
- File uploads.
- PDF generation.
- Email and notification functionality.
- Payment management.
- Enrollment management.
- Program and campaign management.
- Examination management.
- Certificate management.
- Ambassador management.
- Referral and reward systems.
- Contact management.
- Reports and exports.

For every important feature, trace:

`User Action → URL → View → Authentication → Authorization → Form/Validation → Service → Model/Database → Response`

Do not rely on filenames or class names alone. Inspect the actual implementation.

Use the actual application as the source of truth.

---

# PART 3 — IDENTIFY ALL USER AUTHORITIES

Discover all actual roles from the codebase.

Potential authorities include:

1. Super Administrator.
2. Administrator.
3. Program Manager.
4. Internship Offer Manager.
5. Academic Content Manager.
6. Ambassador Manager.
7. Student Ambassador.
8. Other Ambassador categories.
9. Student / Registered User.
10. Public Visitor.

These are expected areas to investigate, not assumptions that every role exists.

For each verified authority, document:

- Purpose.
- Responsibilities.
- Account creation.
- Credential generation.
- Who grants access.
- Login procedure.
- Dashboard URL.
- Dashboard overview.
- Sidebar menus.
- Dashboard cards.
- Available buttons.
- Available operations.
- Permission restrictions.
- Step-by-step instructions.
- Expected outcomes.
- Error handling.
- Practical examples.
- Handover responsibilities.

Create an authority and permission matrix.

Example:

| Authority           | Dashboard  | Responsibilities | Restricted Operations |
| ------------------- | ---------- | ---------------- | --------------------- |
| Super Administrator | Actual URL | Verify from code | Verify from code      |
| Program Manager     | Actual URL | Verify from code | Verify from code      |
| Ambassador Manager  | Actual URL | Verify from code | Verify from code      |

Never assume that one authority can perform another authority's tasks.

---

# PART 4 — LOGIN AND ACCOUNT MANAGEMENT

Document:

- Public registration.
- Administrative account creation.
- Manager account creation.
- Ambassador account creation.
- Student account creation.
- Login.
- Logout.
- Email verification.
- OTP verification.
- Password reset.
- Forced password change.
- Account activation and deactivation.
- Role assignment.
- Account status.
- Role-based redirects.

For each process, provide numbered instructions and actual URLs.

Explain what happens when an unauthorized person tries to access another dashboard.

---

# PART 5 — COMPLETE STUDENT MANUAL

Explain the complete student experience.

Include:

1. Visiting the CodeAxis website.
2. Browsing programs.
3. Browsing campaigns.
4. Understanding program details.
5. Student registration.
6. Email verification.
7. Student login.
8. Student dashboard.
9. Profile management.
10. Program enrollment.
11. Referral code entry.
12. Payment selection.
13. Payment proof upload.
14. Payment status tracking.
15. Enrollment status.
16. Training participation.
17. Examinations.
18. Results.
19. Certificate eligibility.
20. Certificate download.
21. Certificate verification.

For every step include:

- Where to navigate.
- What to click.
- What information to enter.
- What validation occurs.
- What happens after submission.
- What the student sees next.

Provide a complete example using a fictional student.

---

# PART 6 — SUPER ADMINISTRATOR MANUAL

Create a separate detailed chapter.

Explain every verified administrative function.

Investigate:

- Administrative dashboard.
- User management.
- Role management.
- Account status management.
- Manager account creation.
- Program management.
- Campaign management.
- Internship offer management.
- Academic content management.
- Ambassador management.
- Student management.
- Payment verification.
- Enrollment management.
- Certificate administration.
- Contact messages.
- Reports.
- System monitoring.
- Administrative settings.

For every function explain the exact sequence of operations.

Also explain how the Super Administrator delegates responsibilities to other authorities.

Clearly identify which operations require Super Administrator privileges.

---

# PART 7 — PROGRAM MANAGER MANUAL

Document the complete Program Manager workflow.

Investigate actual implementation for:

- Dashboard overview.
- Creating a program.
- Editing program details.
- Program descriptions.
- Program categories.
- Pricing.
- Original price.
- Offer price.
- Discount percentage.
- Publication.
- Draft status.
- Upcoming status.
- Registration start and end dates.
- Campaign dates.
- Batch creation.
- Enrollment monitoring.
- Student management.
- Program progress.

Include a complete practical example.

Example:

Program: PHP Web Development Regular 2026

Original Price: ₹600

Offer Price: ₹499

Campaign Period: 20 October 2026 – 30 November 2026

Registration Period: 20 October 2026 – 15 November 2026

Batch: PHP-WEB-REG-2026-01

Explain how this example is created and managed only if these operations are implemented.

Explain the difference between saving a draft and publishing a campaign.

---

# PART 8 — INTERNSHIP OFFER MANAGER MANUAL

Document the actual Internship Offer Manager role.

Investigate:

- Dashboard access.
- Internship offer creation.
- Offer editing.
- Publication.
- Internship information.
- Eligibility.
- Student applications.
- Application status.
- Student selection.
- Offer management.
- Internship certificate coordination.

Explain exactly which actions are available and which belong to other authorities.

Do not invent recruitment functionality.

---

# PART 9 — ACADEMIC CONTENT MANAGER MANUAL

Give this module a dedicated chapter.

Document:

- Dashboard access.
- Question bank.
- Creating questions.
- Editing questions.
- Question types.
- Options.
- Correct answers.
- Marks.
- Difficulty levels.
- Categories.
- Review process.
- Approval process.
- Question activation.
- Exam templates.
- Exam configuration.
- Student qualification.
- Exam availability.
- Student examination.
- Results.
- Certificate eligibility.

Verify the actual question lifecycle:

`Draft → Under Review → Approved → Active`

Verify the actual exam template structure, including whether a 20-question template is implemented.

Include a complete practical example:

Question creation → Submission → Review → Approval → Exam configuration → Student examination → Result.

---

# PART 10 — AMBASSADOR PROGRAM: COMPLETE MANUAL

This is one of the most important sections.

Create separate chapters for:

A. Ambassador Program Overview.

B. Student Ambassador.

C. Other Ambassador categories.

D. Ambassador Manager.

E. Super Administrator responsibilities.

Investigate the actual implementation of:

- Ambassador registration.
- Ambassador approval.
- Account creation.
- Credentials.
- Ambassador login.
- Dashboard.
- Referral code.
- Referral link.
- Referral attribution.
- Student registration through referrals.
- Referral tracking.
- Successful referral conditions.
- Reward calculations.
- Reward transaction history.
- Milestone bonuses.
- Certificate eligibility.
- Withdrawal claims.
- Withdrawal approval.
- Withdrawal rejection.
- Withdrawal history.
- Ambassador certificates.

### Verify the intended reward policy

The intended Student Ambassador policy is:

| Successful Referrals | Reward                        |
| -------------------- | ----------------------------- |
| 1–5                  | ₹0 per referral               |
| Exactly 5            | One-time ₹500 milestone bonus |
| 6–20                 | ₹30 per referral              |
| 21 onward            | ₹50 per referral              |

Student Ambassador certificate eligibility: 6 successful referrals.

Other Ambassador policy:

| Successful Referrals | Reward           |
| -------------------- | ---------------- |
| 1–20                 | ₹50 per referral |
| 21 onward            | ₹80 per referral |

Additional intended rules:

- No duplicate milestone bonus.
- No retroactive repricing.
- Ineligible referrals are handled according to the implemented rules.
- Minimum withdrawal claim: ₹200.

IMPORTANT:

Verify all these rules directly in the actual reward services and policy implementation.

Do not assume the policy is implemented exactly as described.

### Required reward examples

Calculate and explain:

1. Student Ambassador with 5 successful referrals.
2. Student Ambassador with 6 successful referrals.
3. Student Ambassador with 20 successful referrals.
4. Student Ambassador with 21 successful referrals.
5. Other Ambassador with 20 successful referrals.
6. Other Ambassador with 21 successful referrals.

Clearly distinguish:

- Successful referral count.
- Reward transaction.
- Milestone bonus.
- Total earned.
- Available balance.
- Withdrawal claim.
- Approved withdrawal.
- Paid withdrawal.

Explain whether rewards are calculated automatically, manually, or through a particular event.

### Ambassador Manager Dashboard

Explain every actual operation:

- Viewing ambassador statistics.
- Finding ambassadors.
- Reviewing registrations.
- Managing ambassadors.
- Viewing referrals.
- Monitoring rewards.
- Reviewing withdrawal claims.
- Processing requests.
- Viewing transaction history.
- Monitoring certificate eligibility.

For every action include exact steps and authorization requirements.

### Student Ambassador Practical Example

Use a fictional ambassador:

Name: Rahul Sharma

Referral Code: CA-RAHUL-001

Explain:

1. How Rahul receives an account.
2. How he logs in.
3. Where he finds his referral code.
4. How he shares the referral link.
5. How a student registers.
6. How referral attribution occurs.
7. When the referral becomes successful.
8. How rewards are generated.
9. How the dashboard balance changes.
10. How certificate eligibility is determined.
11. How Rahul submits a withdrawal claim.
12. What the manager does next.

Use the actual implementation for every transition.

---

# PART 11 — PAYMENT AND ENROLLMENT MANAGEMENT

Inspect the complete payment implementation.

Document:

- Free enrollment.
- Paid enrollment.
- Payment configuration.
- Payment status.
- Payment proof upload.
- Allowed file extensions.
- Maximum file size.
- Administrative verification.
- Approval.
- Rejection.
- Enrollment status synchronization.
- Student-facing status.

Verify whether the system supports:

- NOT_REQUIRED.
- PENDING.
- SUBMITTED.
- VERIFIED.
- REJECTED.

Use only actual status values discovered in code.

IMPORTANT:

Payment proof upload must not be described as automatic payment verification unless the implementation genuinely does that.

Provide a practical example showing the complete journey from student payment submission to administrator verification.

---

# PART 12 — CERTIFICATE MANAGEMENT AND TEMPLATES

This section must be extremely detailed.

First investigate the complete certificate architecture.

Inspect:

- Certificate models.
- Certificate generation services.
- HTML templates.
- PDF generation.
- Certificate identifiers.
- Verification endpoints.
- QR code generation.
- Issuance permissions.
- Download functionality.
- Revocation functionality.
- Template configuration.

Document all actual certificate categories.

Potential categories include:

- Training Certificate.
- Internship Certificate.
- Student Ambassador Certificate.
- Any other implemented category.

### A. Certificate Template Structure

Explain the following design elements where supported:

- CodeAxis logo.
- Certificate title.
- Student name.
- Program name.
- Training duration.
- Start date.
- End date.
- Issue date.
- Certificate ID.
- Authorized signature.
- Authority designation.
- QR code.
- Verification URL.

### B. Template Creation

Explain:

1. Who can create a certificate template.
2. Where template creation happens.
3. Whether a dashboard interface exists.
4. Which fields are configurable.
5. How dynamic placeholders work.
6. How branding is applied.
7. How signatures are configured.
8. How preview works.
9. How templates are activated.

### C. Template Editing

Explain:

- Editing an existing template.
- Changing design elements.
- Updating logos.
- Changing signatures.
- Updating text.
- Template versioning, if implemented.
- Effect on already-issued certificates.
- Effect on future certificates.
- Template deactivation.

CRITICAL:

Do not claim that CodeAxis has a dashboard-based certificate-template editor unless you find it in the actual implementation.

If certificates use fixed HTML templates or backend-generated layouts, explain the actual workflow accurately.

Identify the exact responsible template or service files for developer-level editing, but do not modify them.

### D. Certificate Issuance

Document:

- Eligibility conditions.
- Responsible authority.
- Automatic/manual issuance.
- Data validation.
- Duplicate prevention.
- Certificate ID creation.
- PDF generation.
- Student access.
- Download.

### E. Certificate Verification

Document:

- Public verification page.
- Certificate ID lookup.
- QR code scanning.
- Verification URL.
- Valid certificate response.
- Invalid certificate response.
- Revoked certificate behavior, if implemented.

### F. Practical Example

Use fictional data:

Student: Rahul Sharma

Program: Python Development Internship

Duration: 45 Days

Start Date: 01 June 2026

End Date: 15 July 2026

Explain the full lifecycle from eligibility to certificate issuance and public verification.

### G. Illustrative Certificate Templates

Include at least three Markdown-based illustrative certificate layouts:

1. Training Certificate.
2. Internship Certificate.
3. Student Ambassador Certificate.

Use placeholders such as:

`{{ student_name }}`

`{{ program_name }}`

`{{ start_date }}`

`{{ end_date }}`

`{{ certificate_id }}`

Clearly state that these are illustrative documentation examples, not necessarily the actual production templates.

Never imply these placeholders are supported by the production system unless verified.

---

# PART 13 — COMPLETE END-TO-END WORKFLOWS

Create Mermaid flowcharts for all verified major workflows.

Required workflows:

1. Public Visitor → Registration → Student Dashboard.
2. Student → Program → Enrollment → Payment → Verification.
3. Enrollment → Training → Examination → Certificate.
4. Super Administrator → Manager Creation → Manager Operations.
5. Student Ambassador → Referral → Successful Referral → Reward.
6. Ambassador → Certificate Eligibility → Certificate Issuance.
7. Ambassador → Withdrawal Claim → Manager Review → Final Status.
8. Academic Content Manager → Question → Review → Approval → Exam.
9. Program Manager → Campaign Creation → Publication → Enrollment.
10. Certificate → PDF → Download → Public Verification.

For each diagram explain:

- Starting point.
- Responsible authority.
- Each transition.
- Expected result.
- Failure conditions.

Diagrams must reflect actual code behavior.

---

# PART 14 — DASHBOARD-BY-DASHBOARD OPERATING GUIDE

For every authority, inspect the actual dashboard and list every available sidebar item.

For each menu item explain:

- Purpose.
- What information it displays.
- Available actions.
- Required permissions.
- How to use it.
- Expected result.

Use this format:

### Example: Managing a Program

**Objective:** Create a new program.

**Prerequisites:** The user must have the appropriate authority.

**Steps:**

1. Log in.
2. Open the appropriate dashboard.
3. Navigate to the actual program-management menu.
4. Select the actual create action.
5. Enter the required fields.
6. Validate the information.
7. Save the program.
8. Verify the resulting status.

**Expected Result:** Explain the actual system response.

**Common Problems:** Explain verified validation and permission errors.

**Practical Example:** Show fictional program information.

Apply this structure to every significant dashboard operation.

---

# PART 15 — REPORTS AND MONITORING

Document all implemented reports and monitoring capabilities.

Investigate:

- Student statistics.
- Program statistics.
- Campaign statistics.
- Enrollment statistics.
- Payment statistics.
- Ambassador statistics.
- Referral statistics.
- Reward statistics.
- Withdrawal statistics.
- Certificate statistics.
- Examination statistics.

Explain filtering, exports, and reporting only where implemented.

---

# PART 16 — TROUBLESHOOTING

Create a detailed troubleshooting chapter.

Cover:

- Login failure.
- Incorrect credentials.
- Email verification failure.
- OTP issues.
- Account inactive.
- Permission denied.
- Dashboard unavailable.
- Missing sidebar menu.
- Registration failure.
- Duplicate account.
- Invalid referral code.
- Referral not attributed.
- Referral not successful.
- Reward mismatch.
- Withdrawal below minimum.
- Withdrawal claim unavailable.
- Payment upload failure.
- Payment pending.
- Payment rejected.
- Enrollment unavailable.
- Exam unavailable.
- Certificate not generated.
- Certificate not downloadable.
- Certificate verification failure.

For each issue explain:

1. Possible reason.
2. What the user should check.
3. What the responsible manager should check.
4. When Super Administrator intervention is necessary.

Only provide solutions supported by actual implementation.

---

# PART 17 — SECURITY AND OPERATIONAL GUIDELINES

Document:

- Account security.
- Password protection.
- Role-based access.
- Restricted dashboard access.
- Student data privacy.
- Payment proof handling.
- Certificate authenticity.
- Ambassador reward integrity.
- Avoiding duplicate referrals.
- Safe file handling.
- Administrative responsibilities.

Never include real passwords, secrets, tokens, API keys, or private personal data.

---

# PART 18 — REQUIRED DOCUMENT STRUCTURE

Create a professional document with this approximate table of contents:

1. Document Information.
2. Introduction to CodeAxis.
3. Platform Overview.
4. System Architecture.
5. User Authorities and Permission Matrix.
6. Account Registration and Authentication.
7. Public Visitor Manual.
8. Student Manual.
9. Super Administrator Manual.
10. Administrator Manual.
11. Program Manager Manual.
12. Internship Offer Manager Manual.
13. Academic Content Manager Manual.
14. Ambassador Program Overview.
15. Student Ambassador Manual.
16. Other Ambassador Manual.
17. Ambassador Manager Manual.
18. Program Management.
19. Campaign Management.
20. Enrollment Management.
21. Payment Management.
22. Examination Management.
23. Certificate Management.
24. Certificate Templates and Editing.
25. Certificate Issuance and Verification.
26. End-to-End Workflows.
27. Reports and Monitoring.
28. Troubleshooting.
29. Frequently Asked Questions.
30. Security Guidelines.
31. Feature Availability and Limitations.
32. Glossary.
33. Final Operational Checklist.

Modify the chapter list to match actual implemented roles and modules.

---

# PART 19 — DOCUMENTATION QUALITY

The manual must be:

- Detailed.
- Professional.
- Beginner-friendly.
- Easy to navigate.
- Written in clear English.
- Suitable for official CodeAxis distribution.
- Consistent in terminology.
- Rich in examples.
- Accurate to the current application.

Use:

- Markdown headings.
- Tables.
- Numbered instructions.
- Checklists.
- Mermaid diagrams.
- Code snippets only when useful.
- Actual URLs.
- Practical examples.
- Clear warnings and notes.

Include a clickable table of contents.

For every important operation use:

**Objective**

**Required Authority**

**Prerequisites**

**Navigation**

**Step-by-Step Procedure**

**Expected Result**

**Common Errors**

**Practical Example**

---

# PART 20 — FINAL AUDIT AND VALIDATION

After creating the document, conduct a second independent verification pass.

Verify:

1. Every documented URL against Django URL configurations.
2. Every role against actual role definitions.
3. Every permission against authorization logic.
4. Every dashboard menu against actual templates.
5. Every button and action against actual views.
6. Every workflow against actual service logic.
7. Every reward calculation against actual policy.
8. Every payment status against actual model choices and transitions.
9. Every certificate operation against actual generation logic.
10. Every examination status against actual implementation.
11. Every file-upload restriction against actual validation.
12. Every example against actual application behavior.

Check all Mermaid diagrams and Markdown formatting.

Ensure no source files were changed.

If the project has existing uncommitted modifications, preserve them.

Do not run migrations, modify database records, or perform destructive Git operations.

---

# PART 21 — FINAL COMPLETION REPORT

Once finished, report:

1. Created document path.
2. Total chapters.
3. Authorities documented.
4. Modules documented.
5. End-to-end workflows included.
6. Certificate templates documented.
7. Features verified as implemented.
8. Features found incomplete or unavailable.
9. Discrepancies between intended and actual behavior.
10. Any areas that could not be verified.
11. Confirmation that existing source code was not modified.

### FINAL INSTRUCTION

Start by inspecting the entire CodeAxis project.

Do not immediately start writing generic documentation.

First understand the actual system, its authorities, permissions, dashboards, business logic, and workflows.

Then produce the complete `docs/USER_MANUAL.md`.

This manual must describe the CodeAxis application as it exists today, not how someone imagines it should work.

**Documentation only. Zero changes to existing application functionality. Accuracy is mandatory.**
