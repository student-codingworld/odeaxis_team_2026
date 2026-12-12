# CODEAXIS – AUTOMATED CERTIFICATION PAYMENT EMAIL & ADMINISTRATOR MANUAL NOTIFICATION SYSTEM

## 1. PROJECT CONTEXT

I am developing CodeAxis, an existing Django-based web software platform for student training, enrollment, project management, examinations, payments, and certification.

I want to implement a complete Certification Payment Email Notification System.

Currently, the existing quiz result email is triggering and working correctly after students complete their quizzes.

However, another email notification that should automatically be sent after a student becomes eligible for certification is not triggering.

The required functionality is:

1. Continue sending the existing quiz result email exactly as it works currently.
2. After quiz qualification and successful project completion, automatically send a separate certification payment email.
3. Attach the actual CodeAxis payment QR image to this email.
4. Allow the Super Administrator to manually send or resend this payment email to individual eligible students whenever required.

IMPORTANT: This is an enhancement to an existing application, NOT a new project or redesign.

---

# 2. CRITICAL EXISTING PROJECT PROTECTION RULES

Before writing or modifying any code, inspect the existing project architecture.

STRICTLY DO NOT:

- Redesign or replace the existing dashboard UI.
- Modify existing sidebar, navbar, navigation, dashboard layouts or styling unnecessarily.
- Break existing student registration, authentication, login or role-based redirects.
- Modify existing quiz questions, examination templates, quiz evaluation or result calculations.
- Remove or replace the existing quiz result email.
- Modify existing project allocation, submission, review or approval workflows.
- Change existing enrollment and payment relationships.
- Break existing payment proof submission or administrator payment verification.
- Modify existing certificate generation or certificate download functionality.
- Delete existing database records.
- Rename existing models, fields, URLs or templates unnecessarily.
- Introduce duplicate eligibility, payment or notification workflows.
- Weaken existing security permissions or validation.
- Remove existing tests to make new tests pass.

IMPLEMENTATION MUST BE:

- Additive.
- Modular.
- Backward-compatible.
- Consistent with existing Django architecture.
- Isolated from unrelated features.
- Fully tested.

Reuse existing services, models, email utilities, templates and notification infrastructure wherever possible.

Do not assume model names or field names. Discover the actual implementation first.

---

# 3. STAGE ONE – ROOT CAUSE INVESTIGATION

Before implementation, investigate why the certification payment email is not triggering.

Inspect:

1. Quiz submission and evaluation views.
2. Quiz result processing services.
3. Existing quiz result email implementation.
4. Certification eligibility calculation.
5. Project completion and approval logic.
6. Student enrollment relationships.
7. Existing payment models and payment status.
8. Existing notification models and services.
9. Email configuration and sending utilities.
10. QR image storage and file configuration.
11. Transaction handling and asynchronous task execution.
12. Administrator dashboard and permission structure.

Trace the complete execution flow:

Student submits quiz
→ Quiz is evaluated
→ Quiz result is saved
→ Existing quiz result email is triggered
→ Certification eligibility is checked
→ Certification payment email should be triggered.

Identify the exact point where the payment notification workflow is failing.

Check for:

- Missing function or service invocation.
- Incorrect eligibility conditions.
- Incorrect student/enrollment relationship.
- Incorrect project status comparison.
- Missing transaction commit handling.
- Incorrect notification status checks.
- Email backend configuration errors.
- Missing QR attachment.
- Exceptions being silently swallowed.
- Incorrect Celery/task execution, if applicable.

Provide the root cause in the implementation summary.

Do not modify unrelated functionality while investigating.

---

# 4. AUTOMATED CERTIFICATION ELIGIBILITY CHECK

After quiz evaluation is completed, verify whether the student is eligible for certification.

Use the existing eligibility logic wherever available.

Verify:

1. Student has a valid enrollment.
2. Required project has been completed.
3. Project has received the required approval.
4. Student has qualified/passed the quiz.
5. Any other existing certification eligibility requirements are satisfied.

Only when all required conditions are satisfied should the certification payment email workflow start.

IMPORTANT:

- Do not send the payment email to students who failed the quiz.
- Do not send it to students with incomplete projects.
- Do not send it to students whose projects have not received the required approval.
- Do not send it to students who are otherwise ineligible.
- Do not calculate eligibility using browser-submitted information.
- Always verify eligibility on the server.

Do not create a new conflicting eligibility calculation if an existing service already handles it.

---

# 5. AUTOMATIC CERTIFICATION PAYMENT EMAIL

Create a separate professional email for certification payment notifications.

The existing quiz result email must remain completely independent.

### Suggested email subject

Your CodeAxis Certification Eligibility Is Confirmed – Complete Your Payment

### Email content

The email should include:

- Student's full name.
- Student's registered email.
- Enrollment ID.
- Program/training name.
- Project completion confirmation.
- Quiz qualification confirmation.
- Certification eligibility confirmation.
- Certification payment amount.
- Payment instructions.
- Payment QR code image.
- Payment proof submission instructions.
- Student dashboard/payment page link.
- CodeAxis support information.

Retrieve student information, program information, payment amount and dashboard URLs dynamically from the existing application.

Do not hardcode student details, payment amounts or URLs.

### Professional HTML email

Create a clean and professional responsive email design consistent with CodeAxis branding.

Suggested structure:

1. CodeAxis logo/header.
2. Greeting with student's name.
3. Certification eligibility confirmation.
4. Project and quiz qualification summary.
5. Payment amount displayed prominently.
6. QR code attachment or inline QR image.
7. Payment instructions.
8. Payment proof submission instructions.
9. Student dashboard link.
10. CodeAxis footer and support information.

Provide a plain-text alternative for email clients that do not support HTML.

---

# 6. PAYMENT QR IMAGE ATTACHMENT

This is a critical requirement.

The certification payment email must contain the actual configured CodeAxis payment QR image.

First inspect the existing project to locate the payment QR image or existing payment configuration.

Requirements:

- Reuse the existing authentic QR image.
- Do not generate a fake QR code.
- Do not create an unrelated QR code.
- Do not hardcode an unverified filesystem path.
- Use the existing Django storage configuration where appropriate.
- Attach the image as a real email attachment.
- Use a descriptive filename such as codeaxis_payment_qr.png.
- Ensure that the attachment opens correctly.
- Ensure the QR code remains readable after attachment.

If supported by the existing email infrastructure, also embed the QR image inline using MIME Content-ID so it can be displayed directly inside the HTML email.

The email should still contain the actual attachment.

If the QR image is missing or inaccessible:

- Log the error.
- Do not silently send an email with a broken image.
- Report the failure clearly.
- Allow an administrator to resolve the issue and retry.

---

# 7. AUTOMATIC EMAIL TRIGGER INTEGRATION

Integrate the new payment email into the correct existing quiz evaluation workflow.

Expected workflow:

Student submits quiz
→ Quiz evaluation completes
→ Quiz result is saved
→ Existing quiz result email is sent
→ Eligibility is verified
→ Certification payment notification is initiated.

Requirements:

- Do not modify the existing quiz result email implementation unnecessarily.
- Keep both emails independent.
- A failure in the payment email must not roll back a successfully saved quiz result.
- Trigger notifications only after the eligibility check succeeds.
- Use transaction.on_commit() where appropriate.
- Use the existing asynchronous task system if configured.
- Handle email sending exceptions properly.
- Log errors with useful context.
- Avoid sending duplicate automatic emails.

### Duplicate prevention

Implement idempotent notification handling.

For example:

If a student submits the same completed quiz again, refreshes the result page, or an eligibility check runs multiple times, the student must not receive duplicate automatic payment emails.

Use the existing notification tracking infrastructure or introduce the minimum required database changes.

Do not mark an email as successfully sent before the email backend confirms successful sending.

Keep notification state separate from quiz result notification state.

---

# 8. SUPER ADMINISTRATOR – MANUAL PAYMENT EMAIL FACILITY

Add a new section to the existing Super Administrator dashboard.

Section name:

Certification Payment Notifications

This must be an additional feature, not a dashboard redesign.

### Administrator capabilities

The Super Administrator should be able to:

1. View all students who have qualified for certification.
2. Search students by:
   - Student name.
   - Registered email.
   - Enrollment ID.
3. Filter students by program.
4. Filter by eligibility status.
5. Filter by payment notification status.
6. See whether the payment email has been sent.
7. See the last email sending date and time.
8. Send a payment email to an individual student.
9. Resend a payment email when required.
10. View previous notification attempts.
11. View failed email attempts.
12. Retry failed notifications.

### Suggested dashboard table

| Student   | Enrollment ID  | Program         | Eligibility | Email Status | Last Sent | Action |
| --------- | -------------- | --------------- | ----------- | ------------ | --------- | ------ |
| Student A | ENR-2026-00001 | Python          | Eligible    | Sent         | Date/time | Resend |
| Student B | ENR-2026-00002 | Django          | Eligible    | Not Sent     | —         | Send   |
| Student C | ENR-2026-00003 | Web Development | Eligible    | Failed       | Date/time | Retry  |

Use actual student records rather than dummy data.

### Send email button

Add an action:

Send Certification Payment Email

When the administrator clicks it:

1. Open a confirmation dialog.
2. Display the student's name.
3. Display the enrollment ID.
4. Display the registered email address.
5. Display the configured payment amount.
6. Confirm that the student currently satisfies certification eligibility.
7. Ask for explicit confirmation.
8. Send the email using the same email service and template used by automatic notifications.
9. Display a success or failure message.

### Manual resend functionality

Allow authorized administrators to resend the email even if an earlier notification was successfully sent.

However:

- Require explicit confirmation.
- Record each resend attempt.
- Do not change the student's quiz result.
- Do not change project completion status.
- Do not create a duplicate payment.
- Do not automatically mark payment as completed.
- Do not bypass certification eligibility.

Manual resend is a notification operation only.

---

# 9. EMAIL NOTIFICATION STATUS AND AUDIT TRACKING

Inspect the existing notification infrastructure before introducing new database models.

Reuse existing notification models if possible.

If additional tracking is necessary, implement a dedicated notification type:

CERTIFICATION_PAYMENT

Track the following information:

- Student reference.
- Enrollment reference.
- Notification type.
- Recipient email.
- Sending method:
  AUTOMATIC or MANUAL.
- Sending status:
  PENDING, SENT or FAILED.
- Attempt timestamp.
- Successful sending timestamp.
- Initiating administrator for manual sending.
- Error details.
- Retry history.

Keep the quiz result email status separate.

An existing successful quiz notification must never be interpreted as a successfully sent certification payment notification.

Maintain an appropriate audit trail for administrator actions.

---

# 10. SECURITY AND PERMISSIONS

Apply the existing CodeAxis role-based access control system.

Requirements:

- Only authorized Super Administrators can manually send or resend certification payment emails.
- Students cannot access administrator email-sending endpoints.
- Other authority roles must not automatically receive this permission.
- Validate eligibility on the server side.
- Protect endpoints against CSRF.
- Validate recipient information.
- Prevent unauthorized access to notification records.
- Avoid exposing private payment configuration.
- Log administrator actions.

Do not weaken or replace the existing authentication and permission architecture.

---

# 11. USER INTERFACE REQUIREMENTS

The new administrator feature must visually match the existing CodeAxis design system.

Do not redesign existing pages.

Add only the required navigation item, page, table, filters, actions and confirmation dialogs.

Use existing:

- Colors.
- Typography.
- Buttons.
- Cards.
- Tables.
- Alerts.
- Modal components.
- Responsive layouts.

Ensure the feature works on desktop and mobile.

Show clear feedback:

- Payment email sent successfully.
- Email sending failed.
- Student is no longer eligible.
- QR image unavailable.
- Email already sent.
- Resend completed successfully.

Do not display false success messages when the email backend reports failure.

---

# 12. EXISTING PAYMENT AND CERTIFICATE WORKFLOW MUST REMAIN UNCHANGED

The expected workflow after implementing this feature:

1. Student qualifies for certification.
2. Payment email is received.
3. Student sees the payment instructions and QR image.
4. Student completes payment.
5. Student submits payment proof through the existing CodeAxis workflow.
6. Administrator verifies the payment.
7. Existing certificate generation process continues.

IMPORTANT:

The new payment email must not:

- Automatically verify payments.
- Automatically approve payment proof.
- Generate certificates before payment verification.
- Change enrollment payment status.
- Bypass the existing payment verification process.
- Change existing certificate eligibility or generation rules.

Only the existing payment and certificate workflows should control these operations.

---

# 13. AUTOMATED TESTING

Write tests using the existing Django testing architecture.

Test all the following scenarios.

### Automatic notification

1. Eligible student receives a certification payment email.
2. Existing quiz result email continues working.
3. Both emails are sent independently.
4. Ineligible student does not receive a payment email.
5. Student with incomplete project does not receive payment email.
6. Student who failed the quiz does not receive payment email.
7. Student with an unapproved project does not receive payment email.
8. Repeated eligibility checks do not generate duplicate automatic emails.

### QR image

9. Correct QR image is attached.
10. Attachment has the expected filename.
11. Attachment content is valid.
12. Missing QR image produces a properly logged failure.

### Payment details

13. Correct payment amount is retrieved dynamically.
14. Correct enrollment and student information appear in the email.
15. Correct dashboard/payment URL is used.

### Administrator functionality

16. Authorized Super Administrator can send manually.
17. Unauthorized user cannot send manually.
18. Administrator can resend an earlier successful notification.
19. Manual notification is recorded in audit history.
20. Failed notification can be retried.
21. Manual sending rechecks eligibility.
22. Manual sending does not create or verify a payment.

### Regression testing

23. Student login works.
24. Administrator login works.
25. Quiz submission works.
26. Quiz evaluation works.
27. Existing quiz result email works.
28. Project allocation works.
29. Project submission and approval work.
30. Payment proof submission works.
31. Administrator payment verification works.
32. Certificate generation works.
33. Existing dashboard navigation works.

Do not remove existing tests or modify their expected behavior just to accommodate the new feature.

---

# 14. DATABASE AND MIGRATION SAFETY

Before modifying database models:

- Inspect existing database relationships.
- Check whether notification tracking already exists.
- Avoid creating unnecessary duplicate tables.
- Use additive migrations only when necessary.
- Preserve existing records.
- Do not reset the database.
- Do not delete existing migrations.
- Ensure backward compatibility.

Run migration checks before and after implementation.

---

# 15. IMPLEMENTATION WORKFLOW

Follow this exact implementation sequence.

### Phase 1 – Investigation

- Inspect existing application architecture.
- Trace quiz evaluation.
- Trace email notification execution.
- Trace certification eligibility.
- Identify why payment email is not triggering.
- Report the root cause.

Do not modify code before understanding the existing workflow.

### Phase 2 – Automated payment email

- Implement the separate payment email service.
- Create/reuse the HTML and plain-text templates.
- Attach the actual payment QR image.
- Integrate the notification into the correct eligibility event.
- Implement duplicate prevention.
- Add error handling and logging.

### Phase 3 – Administrator manual functionality

- Add the Certification Payment Notifications section.
- Add student search and filters.
- Add individual Send and Resend actions.
- Add confirmation dialogs.
- Add notification history and status.
- Apply administrator permissions.

### Phase 4 – Testing

- Run targeted tests.
- Run the complete existing test suite.
- Check database migrations.
- Check existing functionality.
- Fix all regressions.

### Phase 5 – Final report

Provide a clear implementation report.

Include:

1. Root cause of the original payment email failure.
2. Files created.
3. Files modified.
4. Existing services and models reused.
5. New models or migrations, if any.
6. Explanation of the automatic trigger.
7. Explanation of manual administrator sending.
8. QR attachment implementation details.
9. Test results.
10. Any required deployment configuration.
11. Step-by-step instructions to test the complete workflow.

---

# 16. FINAL ACCEPTANCE CRITERIA

The implementation will be considered complete only when all these conditions are satisfied:

- Existing quiz result email works exactly as before.
- Eligible students automatically receive a separate certification payment email.
- Ineligible students do not receive the payment email.
- The actual CodeAxis payment QR image is attached.
- Payment amount is dynamically retrieved.
- Super Administrator can manually send the email to an individual eligible student.
- Super Administrator can resend the email.
- All sending attempts are properly tracked.
- Duplicate automatic emails are prevented.
- Existing payment proof and verification workflow remains unchanged.
- Existing certificate generation workflow remains unchanged.
- Existing UI and navigation remain intact.
- Existing tests continue passing.
- New tests pass.

**FINAL INSTRUCTION:**

Implement this as a safe, isolated, backward-compatible enhancement to the existing CodeAxis application.

Do not take shortcuts by implementing only the email template or administrator UI.

The complete end-to-end functionality must work, from quiz completion and eligibility verification to automatic payment email delivery, manual administrator sending and subsequent payment submission.

Preserve all existing CodeAxis functionality.
