# Feature Request: Add Optional Google Drive Destination to Existing CodeAxis Backup & Recovery Manager

Act as a senior Django architect, backend engineer, security engineer, and frontend developer.

I have already implemented a Backup & Recovery Management System in my CodeAxis Django project. I now want to extend this existing feature by adding **Google Drive as an optional second backup destination**.

This is an additive enhancement only. I do not want a new backup system or a redesign of the existing one.

## 1. MOST IMPORTANT: STRICT NON-REGRESSION REQUIREMENTS

These requirements are mandatory.

- Do not break, replace, refactor, or redesign the existing Backup & Recovery implementation.
- Do not change existing backup creation logic unless a minimal, strictly necessary integration point is required.
- Do not change existing PostgreSQL backup generation, compression, encryption, checksum, scheduling, retention, SFTP transfer, external Ubuntu agent, verification, or restoration workflows.
- Do not change existing Super Administrator authentication, permissions, roles, or unrelated dashboards.
- Do not modify any unrelated application, feature, page, API, model, or workflow.
- Do not remove or rename existing database fields, models, URLs, settings, management commands, or background jobs.
- Do not introduce unnecessary dependencies.
- Do not introduce additional loading time, slow page rendering, or blocking operations.
- Do not perform Google Drive API requests during normal dashboard page loading.
- Do not make Google Drive connectivity a requirement for creating a normal backup.
- Existing functionality must continue working if Google Drive is disabled, disconnected, unavailable, or incorrectly configured.

**The existing backup system must remain fully functional even if the entire Google Drive integration is unavailable.**

## 2. FIRST: INSPECT THE EXISTING PROJECT

Before writing or modifying code, inspect the actual project.

Project location:

`~/Projects/certify`

Inspect:

1. Existing Backup & Recovery application structure.
2. Backup-related models and database relationships.
3. Existing destination/provider abstraction.
4. Existing SFTP destination implementation.
5. Existing backup creation and encryption services.
6. Existing checksum and verification implementation.
7. Existing backup transfer and status management.
8. Existing background job, scheduler, and retry mechanisms.
9. Existing Ubuntu external backup agent.
10. Existing retention and protected backup logic.
11. Existing audit logging and notification services.
12. Existing Super Administrator dashboard, templates, URLs, permissions, and frontend styling.
13. Existing environment configuration and secret-management practices.

Identify the safest extension points.

Prefer reusing existing models, destination interfaces, transfer services, background workers, and audit infrastructure.

Do not duplicate existing functionality.

Before implementation, briefly report the proposed integration approach and any compatibility concerns.

## 3. GOOGLE DRIVE FEATURE: SUPER ADMINISTRATOR ONLY

Add a new optional destination named:

**Google Drive Backup**

It must appear inside the existing Backup & Recovery Manager, not as a separate application or unrelated dashboard.

Only the existing authorized Super Administrator should be able to:

- Enable or disable Google Drive backup.
- Configure the Google Drive connection.
- Connect or disconnect a Google account.
- Select or configure the destination folder.
- Test the connection.
- View upload history and status.
- Retry failed uploads.
- Review Google Drive destination health.

Do not create a new user role or permission hierarchy.

All backend endpoints must enforce existing Super Administrator authorization. Hiding frontend controls is not sufficient security.

## 4. REQUIRED USER INTERFACE

Add a clean and professional section inside the existing Backup & Recovery Manager.

Suggested layout:

### Backup Destinations

Existing destination:

- Ubuntu / SFTP: Continue working exactly as before.

Additional destination:

- Google Drive Backup.
- Enable Google Drive backup checkbox.
- Connection status.
- Configuration status.
- Last successful upload.
- Last failed upload.
- Pending uploads.
- Destination folder information.
- Test Connection button.
- Configure Google Drive button.
- Disconnect Google Drive button.

### Expected checkbox workflow

**Scenario A: Google Drive disabled**

- The checkbox remains unchecked.
- Existing backup workflows continue unchanged.
- No Google Drive API requests or upload jobs are created.

**Scenario B: Administrator enables Google Drive without configuring it**

- Do not silently activate the destination.
- Display a clear message:

  "Google Drive is not configured. Please connect your Google account to enable cloud backups."

- Show the Configure Google Drive action.
- Preserve the existing backup system.

**Scenario C: Google Drive configured and enabled**

- Save the setting.
- Automatically schedule Google Drive uploads for eligible newly generated backups.
- Continue existing SFTP uploads independently.

**Scenario D: Administrator disables Google Drive**

- Stop scheduling new Google Drive transfers.
- Do not delete existing Google Drive files.
- Do not disconnect or destroy saved credentials automatically.
- Do not interrupt existing SFTP or backup workflows.
- Handle already-running uploads safely and document their final state.

## 5. GOOGLE DRIVE CONNECTION AND CONFIGURATION

Use the official Google Drive API and OAuth 2.0 authorization flow.

Do not ask administrators to manually paste access tokens.

The configuration should work as follows:

### Initial Google Cloud configuration

Provide documentation explaining that the developer or system administrator must:

1. Open Google Cloud Console.
2. Create or select a Google Cloud project.
3. Enable Google Drive API.
4. Configure the OAuth consent screen.
5. Create OAuth 2.0 credentials for a web application.
6. Configure the authorized redirect URI.
7. Add the required application credentials to the production environment.

Use environment variables or the project's existing secure configuration mechanism for:

- GOOGLE_DRIVE_CLIENT_ID
- GOOGLE_DRIVE_CLIENT_SECRET
- GOOGLE_DRIVE_REDIRECT_URI

Do not hardcode these credentials.

Do not expose the client secret or OAuth tokens in HTML, JavaScript, API responses, logs, or dashboard fields.

### Administrator connection workflow

1. Super Administrator opens Google Drive Backup settings.
2. Clicks Connect Google Drive.
3. CodeAxis redirects to Google's official authorization page.
4. Administrator selects the appropriate Google account.
5. Administrator grants the required permissions.
6. Google redirects to the configured CodeAxis callback.
7. CodeAxis validates the OAuth state and authorization response.
8. CodeAxis securely exchanges the authorization code.
9. CodeAxis securely stores the required credentials.
10. Display the connected account and connection status.

Use the least-privilege Google Drive scope that supports the implementation.

Prefer `drive.file` where compatible with the folder-selection and file-creation workflow.

Do not request broad Google Drive access without a documented technical reason.

Implement secure OAuth state validation, redirect validation, token refresh, expiry handling, and error handling.

Where supported by the selected OAuth flow, use PKCE.

### Folder configuration

Allow the administrator to:

- Select an appropriate Google Drive folder, or
- Create a dedicated CodeAxis backup folder.

Suggested folder:

`CodeAxis_Backups`

Store the selected folder ID securely in the application's configuration/database.

Do not expose sensitive credentials.

## 6. AUTOMATIC BACKUP UPLOAD WORKFLOW

Integrate Google Drive into the existing backup lifecycle.

Expected workflow:

1. Existing backup scheduler or Super Administrator creates a backup.
2. Existing PostgreSQL backup generation runs unchanged.
3. Existing compression, encryption, and checksum generation run unchanged.
4. Existing backup record is finalized.
5. Existing SFTP destination workflow runs unchanged.
6. If Google Drive is enabled and configured, enqueue a separate Google Drive upload task.
7. A background worker processes the upload.
8. Verify the uploaded file.
9. Update the Google Drive transfer status.
10. Write the relevant audit event.
11. Notify the Super Administrator if necessary.

### Critical performance requirement

Google Drive uploads MUST be asynchronous.

Never upload files directly inside:

- Django HTTP request handlers.
- Dashboard page rendering.
- Backup creation request handlers.
- Synchronous user-facing actions that would block until upload completion.

Use the project's existing background job infrastructure wherever possible.

If the project does not have an appropriate asynchronous mechanism, inspect its existing scheduler and management-command architecture and propose the smallest safe addition.

Do not introduce an unnecessary new task-processing system.

## 7. TRANSFER MANAGEMENT AND STATUS TRACKING

Reuse the existing backup and destination transfer architecture wherever possible.

Google Drive must have its own independent transfer state.

Suggested states, adapted to the existing status conventions:

- NOT_CONFIGURED
- PENDING
- UPLOADING
- UPLOADED
- VERIFIED
- FAILED
- RETRYING
- SKIPPED

Do not replace existing backup statuses with Google Drive-specific statuses.

A backup may have different destination outcomes.

Example:

| Backup      | Ubuntu/SFTP | Google Drive |
| ----------- | ----------- | ------------ |
| Backup #001 | Verified    | Verified     |
| Backup #002 | Verified    | Pending      |
| Backup #003 | Verified    | Failed       |

A Google Drive upload failure must not change a successful SFTP transfer into a failed transfer.

If a shared status is required for overall destination health, derive it without corrupting individual transfer records.

## 8. UPLOAD RELIABILITY AND INTEGRITY

Implement reliable uploads for large backup files.

Requirements:

- Use Google Drive resumable uploads where appropriate.
- Support interrupted upload recovery.
- Handle expired OAuth access tokens.
- Handle network interruptions.
- Handle API quota errors and rate limits.
- Implement bounded retry attempts with exponential backoff.
- Avoid creating duplicate files during retries.
- Make upload operations idempotent.
- Persist enough transfer metadata to safely resume or retry.
- Avoid loading entire backup files into application memory.
- Stream files from disk where supported.
- Never upload encryption keys alongside encrypted backup files.

### Integrity verification

Use the existing backup checksum implementation.

For binary backup files, Google Drive can expose metadata such as file size and `md5Checksum`.

Implement a documented verification procedure:

1. Compare uploaded file size with the source file size.
2. Compare Google's available MD5 checksum with the locally calculated MD5 when available.
3. Preserve the existing local SHA-256 checksum as the primary recorded backup integrity reference.
4. If a full SHA-256 verification of the remote copy is required, perform it through a controlled download-and-hash verification process, preferably outside the request cycle.
5. Mark the Google Drive transfer VERIFIED only when the configured verification requirements have succeeded.

Do not claim that comparing an MD5 checksum is equivalent to verifying the remote SHA-256 checksum.

A successful upload alone must not automatically be described as a fully verified backup.

## 9. BACKUP PROTECTION AND DELETION SAFETY

This section is extremely important.

Never weaken existing backup protection or retention rules.

- Never delete the server's only usable backup because Google Drive reports an upload success.
- Never delete an existing external backup before the required destination verification succeeds.
- Keep destination-specific verification states.
- A failed Google Drive upload must not trigger deletion of a usable local or SFTP backup.
- A disconnected Google account must not cause automatic backup deletion.
- A protected backup must remain protected according to existing rules.
- Apply retention to Google Drive only through an explicitly safe, destination-aware process.
- Do not automatically delete files from Google Drive without a verified retention decision and audit event.

Do not modify existing retention logic unless the integration requires a minimal, backward-compatible extension.

## 10. GOOGLE DRIVE DASHBOARD MONITORING

Add a compact monitoring section within the existing Backup & Recovery dashboard.

Display:

- Google Drive connection status.
- Backup destination enabled/disabled state.
- Connected Google account identifier where available.
- Configured folder name.
- Last successful upload.
- Last failed upload.
- Number of pending uploads.
- Number of verified uploads.
- Number of failed uploads.
- Recent upload history.
- Last connection test result.

Do not make dashboard rendering depend on a live Google API call.

Use locally stored connection and transfer metadata.

If fresh connection testing is needed, execute it only when the administrator explicitly clicks Test Connection.

Do not expose OAuth access tokens, refresh tokens, client secrets, or private credentials.

## 11. MANUAL RETRY AND CONNECTION MANAGEMENT

Provide Super Administrator actions:

- Test Google Drive connection.
- Retry failed upload.
- Retry pending upload where appropriate.
- Disconnect Google Drive.
- Reconnect Google Drive.
- Change destination folder.

All actions must use protected backend endpoints.

Disconnecting Google Drive must not delete backup files or interfere with existing SFTP functionality.

Changing the destination folder must not silently move or delete existing backups.

Provide confirmation for sensitive actions.

## 12. AUDIT LOGGING AND NOTIFICATIONS

Integrate with existing CodeAxis audit and notification systems.

Record:

- Google Drive enabled.
- Google Drive disabled.
- OAuth connection successful.
- OAuth connection failed.
- Google Drive disconnected.
- Destination folder changed.
- Upload started.
- Upload completed.
- Upload verified.
- Upload failed.
- Upload retry attempted.
- Retention deletion performed, if supported.

Never record:

- OAuth client secrets.
- Access tokens.
- Refresh tokens.
- Authorization codes.
- Sensitive request headers.

Send notifications for important events, particularly:

- Upload failure after configured retries.
- Google Drive authorization revoked or expired.
- Destination connection failure.
- Insufficient storage or quota errors.
- Repeated synchronization failures.

Prevent duplicate notifications for repeated failures.

## 13. DATABASE AND MIGRATION SAFETY

Inspect existing models first.

If additional fields or models are genuinely necessary:

- Add them in a backward-compatible manner.
- Preserve all existing backup records and transfer records.
- Do not remove existing columns.
- Do not rename existing fields.
- Do not introduce destructive migrations.
- Add appropriate indexes and constraints.
- Preserve existing relationships.
- Make migrations safe for existing installations.

Prefer extending existing destination and transfer models over creating duplicate models.

## 14. ENVIRONMENT CONFIGURATION AND SECURITY

Add only the environment variables actually required.

Document all required variables.

Security requirements:

- Encrypt OAuth refresh tokens at rest using an appropriate existing secure mechanism.
- Never store OAuth tokens in plaintext if secure encryption is available.
- Do not expose credentials to frontend code.
- Validate OAuth state and callback parameters.
- Validate administrator permissions on every sensitive operation.
- Use HTTPS in production.
- Handle token revocation securely.
- Do not log sensitive Google API responses.
- Use least-privilege API scopes.
- Never commit `.env`, OAuth credentials, or token files to Git.
- Keep encryption keys independent of the backup destination.

Do not weaken existing CodeAxis security settings.

## 15. PERFORMANCE AND RESOURCE REQUIREMENTS

Performance preservation is mandatory.

The integration must:

- Have no impact on existing backup generation when Google Drive is disabled.
- Never make normal dashboard loading depend on Google Drive.
- Never perform external API requests during ordinary page rendering.
- Never block Django requests while uploading files.
- Avoid unnecessary database queries.
- Use appropriate database indexes.
- Avoid duplicate scheduled jobs.
- Avoid uncontrolled concurrent uploads.
- Respect Google API quotas.
- Use bounded retries and backoff.
- Avoid loading large backup files into memory.
- Reuse existing scheduling and background execution infrastructure.
- Avoid unnecessary polling from the frontend.

Do not claim that performance is unchanged without testing it.

## 16. TESTING REQUIREMENTS

Add automated tests for the new integration.

At minimum, test:

1. Google Drive disabled: existing backup workflow remains unchanged.
2. Google Drive enabled but not configured: configuration prompt appears.
3. OAuth connection success.
4. Invalid OAuth state rejection.
5. OAuth connection failure.
6. Secure token storage.
7. Token refresh.
8. Successful upload.
9. Interrupted resumable upload.
10. Duplicate upload prevention.
11. Upload verification success.
12. Upload verification failure.
13. Google Drive quota errors.
14. Retry behavior.
15. Destination disconnection.
16. Google Drive upload failure does not affect SFTP.
17. SFTP failure does not corrupt Google Drive transfer records.
18. Backup retention safety.
19. Protected backup safety.
20. Super Administrator-only access.
21. Unauthorized user access rejection.
22. Dashboard works when Google Drive is unavailable.
23. Existing backup tests continue passing.

Use mocked Google API responses in automated tests. Do not use real Google credentials in the test suite.

Do not perform actual uploads or deletions during ordinary test runs.

## 17. DOCUMENTATION

Update or create documentation covering:

- Google Cloud project configuration.
- Google Drive API activation.
- OAuth configuration.
- Environment variables.
- Super Administrator connection workflow.
- Folder configuration.
- Enabling/disabling Google Drive backup.
- Automatic upload lifecycle.
- Transfer statuses.
- Retry workflow.
- Troubleshooting.
- Security precautions.
- Storage limitations.
- Disconnection and reconnection.
- Backup restoration prerequisites.

Include beginner-friendly Ubuntu instructions.

Clearly distinguish between features that are implemented and features that require manual production configuration.

## 18. IMPLEMENTATION APPROACH

Work in controlled phases.

**Phase 1 – Inspection**

Inspect the existing architecture, identify integration points, and report the implementation plan.

**Phase 2 – Backend integration**

Implement the Google Drive destination using existing abstractions and secure OAuth configuration.

**Phase 3 – Background uploads**

Implement independent asynchronous uploads, retries, resumable transfers, and verification.

**Phase 4 – Super Administrator interface**

Add the enable/disable checkbox, connection workflow, configuration, monitoring, and retry controls inside the existing Backup & Recovery Manager.

**Phase 5 – Audit and notifications**

Integrate existing infrastructure.

**Phase 6 – Testing**

Run the new tests and the relevant existing backup tests. Run the complete test suite if practical.

**Phase 7 – Documentation and final review**

Document configuration and operational procedures. Review the Git diff for unrelated modifications.

Do not rush all phases into one large uncontrolled change.

## 19. FINAL ACCEPTANCE CRITERIA

The implementation is accepted only if:

- Google Drive is an optional second destination.
- Only Super Administrators can configure and manage it.
- The administrator can enable or disable it through the existing dashboard.
- The administrator can connect a Google account through OAuth.
- The administrator can configure a dedicated Google Drive folder.
- Eligible backups upload asynchronously.
- Existing SFTP functionality works exactly as before.
- Google Drive failures do not break existing backups.
- Transfer statuses are maintained independently.
- Uploaded files undergo the configured verification process.
- Retries do not create duplicate files.
- Existing retention and protected backup safety remain intact.
- Dashboard loading does not depend on Google API availability.
- Existing features, permissions, URLs, and workflows remain intact.
- Existing backup tests pass.
- New automated tests pass.
- No secrets are exposed.

## 20. FINAL REPORT REQUIRED

After implementation, provide:

1. Summary of the changes.
2. Existing files inspected.
3. New files created.
4. Existing files modified.
5. Database migrations created, if any.
6. New environment variables.
7. Google Cloud setup instructions.
8. Super Administrator usage instructions.
9. Automated tests executed and their results.
10. Existing backup tests and their results.
11. Performance-related checks performed.
12. Any incomplete functionality or production configuration still required.
13. Confirmation that existing SFTP and backup workflows were preserved.
14. Confirmation that no unrelated functionality was changed.

**FINAL INSTRUCTION:**

This is an enhancement to an existing, working CodeAxis Backup & Recovery Management System.

Preserve the existing architecture and functionality. Reuse existing services and infrastructure. Make the smallest safe additive changes necessary.

Do not sacrifice reliability, security, performance, or backward compatibility to implement Google Drive integration.
