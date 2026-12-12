# CodeAxis Ambassador Program — Complete Implementation Prompt

## 1. Project Context

You are working on an existing, functional CodeAxis web application built with Django and PostgreSQL.

The existing application already includes authentication, role-based dashboards, student registration and activation, programs, branches, internship campaigns, enrollment, project allocation and submission, examinations and quizzes, payment submission and manual payment verification, certificates, notifications, email delivery, audit logs and reporting.

Your task is to add a complete Ambassador Program to this existing application without breaking existing functionality.

### Mandatory instructions

1. Read `AGENTS.md`, `CODEAXIS_MASTER_SPEC.md`, `IMPLEMENTATION_STATUS.md` and all relevant app-level instructions before changing code.
2. Inspect the existing source code, models, migrations, authentication, role permissions, URLs, views, forms, services, templates, payment workflow, project workflow, examination workflow, certificate workflow and tests.
3. Reuse existing models and services wherever appropriate. Do not create duplicate student, enrollment, payment, examination, certificate or user systems.
4. Use the existing `myenv` virtual environment.
5. PostgreSQL must remain the database.
6. Do not reset the database, delete existing records, rewrite existing migrations, remove existing features or rebuild the project from scratch.
7. Do not change existing payment verification, student approval, project evaluation, examination grading or certificate issuance rules except for safe integration points required by this feature.
8. Never hard-code passwords, secret keys or SMTP credentials.
9. Make incremental, reversible changes and use database migrations for new schema changes.
10. Keep the existing public website, student registration, team login, dashboards and other authority workflows functional.
11. Do not trust client-submitted ambassador categories, reward amounts, balances, referral owners or payment status.
12. Run tests and checks, fix failures caused by the implementation and report actual results.
13. If an existing business rule conflicts with this specification, document the conflict before making a change. Do not silently invent a replacement.
14. Do not claim that anything is complete or tested unless it has actually been verified.

## 2. Ambassador Categories and Exact Reward Rules

Implement two separate categories.

### A. Student Ambassador

The Student Ambassador category is for applicants who do not possess a qualifying existing CodeAxis certificate.

| Successful referral count | Reward                                                             |
| ------------------------- | ------------------------------------------------------------------ |
| 1–5                       | ₹500 one-time milestone bonus upon reaching 5 successful referrals |
| 6–20                      | ₹30 per successful referral                                        |
| 21 onward                 | ₹50 per successful referral                                        |

Rules:

- Credit ₹500 exactly once when the ambassador reaches 5 successful referrals.
- The ₹500 bonus is additional to the referral rewards.
- Do not pay ₹30 for the first five referrals; those referrals trigger the milestone bonus instead.
- Credit ₹30 for each subsequent qualifying referral from number 6 through number 20.
- Credit ₹50 for each subsequent qualifying referral from number 21 onward.
- Reaching 20 successful referrals does not retroactively change rewards already credited.
- The Student Ambassador becomes eligible for an Ambassador Certificate after reaching 6 successful referrals.
- The certificate must not be issued twice for the same milestone.

### B. Other Ambassador

The Other Ambassador category is for applicants who already possess a qualifying CodeAxis certificate that has been verified using existing CodeAxis certificate records.

| Successful referral count | Reward                      |
| ------------------------- | --------------------------- |
| 1–20                      | ₹50 per successful referral |
| 21 onward                 | ₹80 per successful referral |

Rules:

- Credit ₹50 for each successful referral from number 1 through number 20.
- Credit ₹80 for each subsequent successful referral from number 21 onward.
- Do not award the Student Ambassador's ₹500 milestone bonus to Other Ambassadors.
- Do not retroactively reprice previously credited rewards.
- The category must be assigned through trusted server-side verification, not merely through the applicant's Yes/No selection.

### Reward interpretation

A successful referral is a referred student who satisfies the required existing CodeAxis project and examination/quiz milestones and has a valid applicable enrollment and manually verified payment.

Reward processing must occur at the existing authorized payment-verification event, provided all required milestones have been completed. If payment is verified before the required milestones are complete, record the verified payment but defer the reward until the outstanding requirements are satisfied.

Do not award rewards merely for student registration, enrollment, payment-proof upload, project submission, examination participation or certificate download.

Track certificate issuance separately and preserve any existing CodeAxis rule that makes certificate issuance a prerequisite. Do not weaken an existing eligibility rule.

Unless an existing approved business specification explicitly requires a different rule, award one referral reward per referred student for their first qualifying enrollment. Repeated payment verification, certificate reissue or download must never duplicate the reward.

## 3. Public Homepage and Program Details

Add a professional, responsive Ambassador Program banner below the existing homepage content.

Include:

- "Become a CodeAxis Ambassador" heading.
- Short program introduction.
- Referral rewards and achievement benefits.
- Unique referral code and personal dashboard benefits.
- "Explore Ambassador Program" and "Register as Ambassador" actions.

Create a dedicated public information page explaining:

- Both ambassador categories and their eligibility.
- The exact reward tables specified above.
- The one-time ₹500 Student Ambassador milestone bonus.
- The six-referral Student Ambassador Certificate milestone.
- The ₹200 minimum withdrawal claim.
- Referral tracking and reward-credit timing.
- Manual payout procedures.
- Account activation, suspension and deactivation rules.
- Program start/stop conditions.
- Privacy, terms, disputes and reward corrections.

Use the existing CodeAxis design system and make all pages responsive and accessible. Do not replace the existing homepage or remove existing sections.

When the program is paused, the information page remains accessible, but new ambassador registration and referral attribution must be blocked.

## 4. Ambassador Registration

Create a dedicated public registration form separate from student registration.

Required fields:

- Full name.
- Mobile number.
- Email address.
- Password.
- Confirm password.
- Payment method: UPI ID or Bank Account.
- Do you already have a qualifying CodeAxis certificate? Yes/No.

### Conditional payment fields

If UPI is selected, collect only the UPI ID.

If Bank Account is selected, collect:

- Bank name.
- Account holder name.
- Account number.
- IFSC code.

Validate inputs on the server. Do not collect UPI PINs, banking passwords or unnecessary information.

### Category assignment

- No: assign the Student Ambassador category.
- Yes: verify the qualifying certificate against existing CodeAxis certificate records, including ownership and validity/revocation status where supported.
- If verification fails or is inconclusive, require manual review or reject the application.
- Do not allow the applicant to change categories through form manipulation.

Use the existing custom user model and authentication architecture. Do not create a competing authentication system.

Use an appropriate application lifecycle: Pending, Active, Suspended, Deactivated and Rejected, consistent with existing project conventions.

Generate the referral code only when the ambassador is eligible to participate. Prevent duplicate emails, insecure activation and unauthorized access.

## 5. Referral Codes and Student Registration

Generate one permanent, unique referral code per eligible ambassador.

Requirements:

- Enforce uniqueness at the database level.
- Handle collisions safely.
- Link each code to its ambassador and category.
- Display the code in the ambassador dashboard with a copy button.
- Let authorized Ambassador Managers view individual referral codes.
- Prevent self-referrals.
- Prevent ambassadors from editing their own referral owner, category or reward rate.
- Preserve historical referral attribution if a code or account status changes.

Add an optional Referral Code field to the existing student registration page.

If blank, student registration must behave exactly as it does today.

If populated:

1. Validate the code on the server.
2. Check the program and ambassador's eligibility.
3. Record the student-to-ambassador attribution and timestamp.
4. Preserve the ambassador category at the time of attribution.
5. Continue through the existing student registration, pending approval, activation, enrollment, project, examination, payment and certificate workflows.

If the program is stopped or the ambassador is not eligible for new referrals, reject the code clearly without breaking normal student registration.

Prevent duplicate attribution and prevent an existing student's referral owner from being silently changed by later submissions.

## 6. Referral Tracking and Successful Referral Status

Create an accurate referral lifecycle based on existing CodeAxis records.

Possible statuses include:

- Registered.
- Account approval pending.
- Student activated.
- Application or enrollment pending.
- Enrolled.
- Payment pending verification.
- Payment verified.
- Project pending or completed.
- Examination pending or completed.
- Certificate issued.
- Reward pending.
- Reward credited.
- Ineligible or cancelled, where appropriate.

Use actual existing model relationships and state transitions. Do not invent workflow events.

A referred student must appear in the ambassador dashboard immediately after attribution, even when no reward has been earned.

Track successful referrals separately from registered referrals.

Use a single authoritative service to calculate the qualifying referral count and reward tier. Prevent duplicate counting when the same event is processed more than once.

## 7. Reward Calculation and Ledger

Implement the exact reward rules in Section 2 as a centralized, server-side reward service.

Do not duplicate reward amounts in multiple views or templates. Store the rules in a single authoritative configuration or policy service and display the same values on the public page and dashboards.

Use a durable financial ledger rather than a freely editable balance field.

Support transaction types such as:

- Referral reward credit.
- Student Ambassador ₹500 milestone bonus.
- Authorized manual credit adjustment.
- Authorized manual debit adjustment.
- Confirmed withdrawal debit.
- Reversal or correction.

Each transaction must record the ambassador, amount, transaction type, timestamp, reason, applicable reward tier and relevant referral, enrollment or payment reference.

For referral rewards, record the ambassador category and applicable rate at the time of credit.

Requirements:

- Use decimal monetary fields or integer paise consistently; never use floating-point money calculations.
- Use database transactions and appropriate locking or unique constraints.
- Prevent duplicate referral credits and duplicate milestone bonuses.
- Preserve historical transactions.
- Do not automatically recalculate old credits when a higher tier is reached.
- Do not allow unauthorized users to modify the ledger or balance.
- Do not permit ordinary adjustments or withdrawals to create a negative available balance.
- Provide safe retry handling if reward processing fails.

The displayed available balance must be derived from or reliably reconciled against ledger transactions.

## 8. Automatic Reward Trigger

Integrate reward processing with the existing manual payment verification service.

When an authorized administrator verifies a referred student's payment:

1. Confirm the existing payment is valid and verified.
2. Find the student's permanent referral attribution.
3. Confirm the applicable enrollment and required project/examination milestones.
4. Determine the trusted ambassador category.
5. Calculate the applicable referral reward using the successful-referral count before processing the new referral.
6. Apply the correct Student Ambassador or Other Ambassador rules.
7. Create a unique reward transaction.
8. Evaluate the Student Ambassador's one-time ₹500 bonus milestone, if applicable.
9. Evaluate Ambassador Certificate eligibility separately.
10. Update the dashboard and notify the ambassador.

If required milestones are not complete at payment verification, retain the verified payment and process the reward when the last required milestone is completed.

Make reward issuance idempotent. A repeated event must not create another credit or milestone bonus.

Do not mark payment verified merely because a reward was credited. Payment verification must remain under the existing authorized payment workflow.

If reward processing fails, log the failure and permit safe retry without duplicating payment verification, enrollment or rewards.

## 9. Ambassador Dashboard

Create a separate responsive dashboard for active ambassadors.

Display:

- Ambassador name and category.
- Account status.
- Referral code and copy action.
- Total referred students.
- Total successful referrals.
- Enrollment and payment statuses.
- Project and examination progress.
- Certificate issuance status for referred students.
- Total referral rewards credited.
- Total milestone bonuses.
- Total manual adjustments.
- Total completed withdrawals.
- Available balance.
- Current reward tier and next milestone.
- Student Ambassador Certificate eligibility and issuance status.
- Recent ledger transactions.

For Student Ambassadors, show progress towards 5 successful referrals, the ₹500 milestone, 6 successful referrals for certificate eligibility, and the 21st successful referral for the higher rate.

For Other Ambassadors, show progress towards the 21st successful referral for the higher rate.

Display a prominent withdrawal notice:

"Minimum withdrawal claim: ₹200. To claim your available reward credits, email coderzone7565@gmail.com with your requested amount. Payouts are processed manually by the CodeAxis team. Sending an email does not guarantee approval or payment."

Show the current eligible available balance. Do not offer direct automated withdrawals in this initial implementation.

### Referral list

Display each attributed student with appropriate information, such as:

- Name or appropriately masked identity.
- Referral date.
- Internship/enrollment.
- Enrollment status.
- Payment verification status.
- Project status.
- Examination status.
- Certificate status.
- Reward eligibility and reward-credit status.

Only show the ambassador's own referrals. Do not expose passwords, payment proofs, banking information or unrelated private student documents.

Use search, filtering, pagination and appropriate empty states.

## 10. Ambassador Certificate

Student Ambassadors become eligible for an Ambassador Certificate after reaching at least 6 successful referrals.

Requirements:

- Use the existing CodeAxis certificate-generation and verification infrastructure wherever practical.
- Prevent duplicate issuance for the same milestone.
- Track eligibility and issuance status.
- Record the milestone, issuance date and relevant audit information.
- Notify the ambassador when issued.
- Provide secure download and verification if supported by the existing certificate system.

Do not confuse an Ambassador Certificate with an internship/training certificate or an existing qualifying certificate used to enter the Other Ambassador category.

Do not award the certificate merely for registering.

## 11. Ambassador Manager Role

Add the `ambassador_manager` role using the existing role and permission architecture.

Only the Super Administrator may create the team account and assign this role, using the existing secure team-account management process.

Requirements:

- No public self-registration as Ambassador Manager.
- No hard-coded credentials.
- Reuse existing login, logout, password reset, forced password change and session security.
- Provide a dedicated manager dashboard and role-specific redirect.
- Enforce server-side authorization on every view, action, API and download.
- Do not grant access to unrelated administrative functions.
- Do not rely on hiding dashboard links as a security measure.

## 12. Ambassador Manager Dashboard

Provide an overview of:

- Total Student Ambassadors.
- Total Other Ambassadors.
- Pending applications.
- Active, suspended and deactivated ambassadors.
- Total attributed referrals.
- Total successful referrals.
- Total referral credits.
- Total milestone bonuses.
- Total outstanding reward balance.
- Withdrawal claim records, if claim tracking is implemented.
- Ambassador Certificates issued.

Use actual database data, not fabricated statistics.

### Section A: Student Ambassadors

Provide the following functionality:

- Search and filter ambassadors.
- View profiles and referral codes.
- View attributed students and their progress.
- View internship/enrollment details and relevant pricing.
- View verified payment status.
- View project and examination progress.
- View certificates issued to referred students.
- View reward ledger and balance.
- Activate, deactivate, suspend and restore accounts where permitted.
- Record status-change reasons.
- Make audited manual reward credit/debit adjustments.

Apply only Student Ambassador reward rules.

### Section B: Other Ambassadors

Provide the same management features for Other Ambassadors.

Additionally, display the qualifying CodeAxis certificate verification status and relevant certificate reference.

Apply only Other Ambassador reward rules. Never grant the Student Ambassador ₹500 bonus to this category.

### Referral details

The manager must be able to inspect which students used an individual ambassador's referral code.

Show relevant student registration, internship, enrollment, price, discount, final payable amount, payment verification, project, examination, certificate and reward status information.

Reuse existing records rather than creating duplicates.

Respect existing privacy and access controls. Do not expose payment proofs or private files unnecessarily.

## 13. Program Start/Stop Control

Add a persistent program status control to the Ambassador Manager dashboard.

The manager can start or pause the program, record the actor and timestamp, and optionally record a reason.

When paused:

- Block new ambassador applications.
- Prevent new ambassador activations that would enable participation.
- Reject new referral attribution.
- Disable new ambassador registration actions.
- Show a clear public notice.
- Preserve existing referrals, rewards, balances and certificates.
- Keep existing dashboards available in a safe read-only mode where appropriate.
- Do not disable ordinary student registration or unrelated CodeAxis features.
- Do not confiscate earned credits.

Enforce the program status on the server and persist it in PostgreSQL.

If a valid referral was recorded before the program was paused, preserve the attribution and evaluate the reward under the documented eligibility rules. Do not silently invalidate a previously recorded referral.

## 14. Manual Reward Adjustments

The Ambassador Manager may increase or decrease an individual ambassador's available credits.

Require:

- Ambassador selection.
- Adjustment type.
- Positive amount.
- Mandatory reason.
- Confirmation before submission.
- Acting manager and timestamp.
- Unique transaction reference.
- Updated balance calculated from the ledger.

Enforce server-side validation and database consistency.

Reject unauthorized changes, zero/negative adjustment amounts and adjustments that would create a negative balance under the ordinary adjustment policy.

Do not edit or delete the original referral reward transaction. Record a separate adjustment or compensating transaction.

## 15. Withdrawal Claim Tracking

The initial withdrawal method is manual email to `coderzone7565@gmail.com`.

If claim tracking can be implemented safely within the existing architecture, support statuses such as:

- Requested.
- Under review.
- Approved for manual payment.
- Paid.
- Rejected.
- Cancelled.

Rules:

1. Minimum claim: ₹200.
2. Requested amount must not exceed eligible available credits.
3. A claim cannot be approved or paid twice.
4. Reserve funds safely if the design supports reservations.
5. On confirmed manual transfer, post exactly one withdrawal debit.
6. Rejected or cancelled claims must release any reserved amount safely.
7. Prevent concurrent claims from spending the same balance.
8. Record reviewer, reason, timestamps and payment reference.
9. Do not mark an email request as a payout.
10. Never store UPI PINs, bank passwords or unnecessary sensitive payment information.

If safe claim tracking requires changes that conflict with existing payment systems, implement the email instructions first and document the limitation. Do not create a fake automated payment system.

## 16. Notifications and Email

Reuse the existing central notification and email services.

Support events including:

- Ambassador application received.
- Application activated or rejected.
- Referral code assigned.
- New referral recorded.
- Reward credited.
- Student Ambassador ₹500 milestone bonus credited.
- Student Ambassador certificate eligibility reached.
- Ambassador Certificate issued.
- Higher reward tier reached.
- Manual reward adjustment recorded.
- Withdrawal claim status changed, if implemented.
- Ambassador suspended, deactivated or restored.
- Program paused or restarted.

Use existing environment-based SMTP configuration.

Email failure must not roll back or duplicate a valid enrollment, verified payment or reward transaction. Record delivery failures and provide safe retries.

## 17. Data Model and Integrity

Inspect the existing schema before adding models.

Create only the minimum new models or equivalent records needed for:

- Ambassador profile and category.
- Program status/configuration.
- Unique referral codes.
- Referral attribution.
- Reward ledger.
- Milestone tracking where not already supported.
- Withdrawal claims if implemented.

Reuse existing user, student, enrollment, payment, project, examination, certificate, notification and audit models.

Add appropriate foreign keys, deletion behavior, indexes, uniqueness constraints and timezone-aware timestamps.

Preserve financial and historical records. Do not cascade-delete earned rewards or referral history when an account is deactivated.

Ensure the database prevents duplicate attribution, duplicate reward transactions and duplicate milestone bonuses.

## 18. Security and Privacy

Review and test:

- Role-based and object-level permissions.
- CSRF protection.
- Server-side validation.
- Authentication and login abuse protection.
- Referral-code abuse and self-referral prevention.
- IDOR and cross-ambassador data access.
- Sensitive bank and UPI data exposure.
- Private certificate and payment-file access.
- Reward ledger manipulation.
- Concurrent payment/reward processing.
- Concurrent withdrawal claims.
- Audit logging.
- Safe output escaping and error handling.
- Privilege escalation through direct URLs or crafted requests.

Do not expose sensitive details in URLs, logs, public pages or unrelated dashboard views.

## 19. Mandatory Automated Tests

Use the existing test framework. Preserve all existing tests.

### Registration and role tests

- Both ambassador categories.
- Conditional UPI/bank fields.
- Password confirmation.
- Duplicate email.
- Qualifying certificate verification and rejection.
- Pending, active, suspended, deactivated and rejected accounts.
- Super Administrator-only assignment of the manager role.
- Existing student registration with and without referral codes.

### Referral tests

- Valid and invalid codes.
- Program stopped.
- Inactive ambassador.
- Self-referral.
- Duplicate attribution.
- Preserved category and owner.
- Referral ownership permissions.
- Referral visibility and progress status.

### Exact Student Ambassador reward tests

Test successful referral counts of 0, 1, 4, 5, 6, 19, 20, 21 and 22.

Verify:

- Referrals 1–5: no per-referral credits; one ₹500 bonus upon reaching 5 successful referrals.
- The ₹500 bonus is credited exactly once.
- Referrals 6–20: ₹30 per successful referral.
- Referral 21 onward: ₹50 per successful referral.
- Certificate eligibility at 6 successful referrals.
- No retroactive repricing.
- Correct behavior for ineligible referrals.

### Exact Other Ambassador reward tests

Test successful referral counts of 0, 1, 19, 20, 21 and 22.

Verify:

- Referrals 1–20: ₹50 per successful referral.
- Referral 21 onward: ₹80 per successful referral.
- No ₹500 milestone bonus.
- No retroactive repricing.
- Correct category verification and ineligible-referral handling.

### Workflow and ledger tests

- Registration does not create a reward.
- Payment proof upload does not create a reward.
- Unverified payment does not create a reward.
- Incomplete project/examination requirements defer rewards.
- Authorized payment verification triggers eligible reward processing.
- Completing the final required milestone after payment verification triggers the reward safely.
- Repeated events do not duplicate rewards.
- Milestone bonuses are issued exactly once.
- Reward-processing failure can be retried.
- Correct ledger balances and manual adjustments.
- Insufficient-balance rejection.
- Minimum withdrawal of ₹200.
- Withdrawal exceeding available balance.
- Concurrent reward and withdrawal processing.
- Exactly one debit per confirmed payout.
- Historical records remain preserved.

### Manager and regression tests

- Manager dashboard authorization.
- Separate category sections.
- Referral-code visibility.
- Relevant student enrollment and price details.
- Account activation, deactivation, suspension and restoration.
- Program start/stop.
- Manual reward adjustments.
- Audit events.
- Cross-ambassador data access denied.
- Responsive UI and forms.
- Email failures and retry.
- Existing login, registration, enrollment, projects, examinations, payments, certificates, reports and team management remain functional.

Do not delete or weaken tests to make the suite pass.

## 20. Implementation Stages

### Stage 1: Discovery

Inspect instructions, current models, services, permissions, templates, migrations and tests. Document the exact integration points and conflicts. Do not modify code until the impact analysis is complete.

### Stage 2: Data and services

Implement the minimum models, program configuration, referral attribution, category verification, reward service, ledger and database constraints. Add focused tests.

### Stage 3: Public pages and registration

Add the homepage banner, information page, ambassador registration and optional student referral field. Verify existing registration behavior.

### Stage 4: Dashboards and management

Implement the Ambassador Dashboard, Ambassador Manager role and dashboard, separate category sections, program start/stop, account controls, referral history and audited adjustments.

### Stage 5: Workflow integration

Connect reward processing to payment verification and project/examination milestone completion. Implement certificate eligibility, notifications and safe retry behavior.

### Stage 6: Verification

Run new tests and the full existing test suite. Run Django checks, review migrations and permissions, inspect security-sensitive paths, and test a clean setup against a separate empty test PostgreSQL database.

Never reset or modify the existing database to perform the clean-install test.

Update `IMPLEMENTATION_STATUS.md` and documentation with actual results.

## 21. Final Acceptance Criteria

The implementation is complete only when:

1. The public program banner and information page work.
2. Both categories register and are verified correctly.
3. Eligible ambassadors receive unique referral codes.
4. Existing student registration remains functional.
5. Referral attribution and statuses are visible to authorized users.
6. Student Ambassador rewards exactly follow the ₹500/₹30/₹50 rules.
7. Other Ambassador rewards exactly follow the ₹50/₹80 rules.
8. Rewards are credited only after the defined eligibility requirements are satisfied.
9. The Ambassador Manager can view both categories and permitted referral details.
10. The manager can start/stop the program and manage ambassador statuses.
11. Manual adjustments are auditable.
12. Withdrawal claims enforce the ₹200 minimum and confirmed payouts debit the ledger exactly once.
13. Student Ambassador certificate eligibility works at 6 successful referrals.
14. Existing CodeAxis features remain functional.
15. Relevant automated tests pass.
16. No known unresolved critical or high-severity security issue introduced by this feature remains.
17. Documentation and implementation status accurately reflect verified functionality.

## 22. Final Report

Provide:

- Files created and modified.
- Models and migrations added.
- Existing services reused.
- URLs, views, templates and permissions added.
- Exact reward rules and trigger points implemented.
- Security protections and audit events.
- Tests executed and actual results.
- Django system-check results.
- Regression-test results.
- Remaining issues and limitations.
- Exact commands for running migrations and tests.
- Definition-of-done result.

Do not claim success for any unverified feature.

**Stop after implementing and verifying the Ambassador Program. Do not begin unrelated features or refactor unrelated CodeAxis modules.**
