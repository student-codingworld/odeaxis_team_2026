# CODEAXIS — BACKUP & RECOVERY MANAGEMENT SYSTEM

## Complete Production-Grade Implementation Specification

**Project:** CodeAxis  
**Authority:** Super Administrator  
**Feature/Application:** Backup & Recovery Management  
**Django App Name:** `backup_management`  
**Implementation Type:** Additive Feature Only  
**Priority:** Critical Infrastructure / Disaster Recovery  
**Initial External Destination:** Registered Ubuntu/Linux Device  
**Future Destinations:** S3-Compatible Object Storage and Other Storage Providers

---

# 1. ROLE AND IMPLEMENTATION RESPONSIBILITY

Act as a Senior Django Architect, PostgreSQL Database Administrator, DevOps Engineer, Cybersecurity Engineer, and Senior Full-Stack Developer.

Your responsibility is to inspect the existing CodeAxis project and implement a complete, secure, production-grade Backup & Recovery Management System exclusively inside the existing Super Administrator Panel.

This is a real implementation task, NOT a planning exercise.

You must inspect the existing project, understand its architecture, implement the feature, create database migrations, integrate it with the existing system, implement the dashboard, write the external Ubuntu synchronization agent, and run the available tests.

Do not stop after creating models, templates, documentation, or a basic interface.

The complete feature must work end to end.

## MOST IMPORTANT: ABSOLUTE NON-REGRESSION REQUIREMENT

This requirement has the highest priority.

**DO NOT MODIFY, REPLACE, REMOVE, RENAME, REFACTOR, OR BREAK ANY EXISTING CODEAXIS FUNCTIONALITY.**

The implementation must be strictly additive.

Existing functionality must continue working exactly as it works before this feature.

In particular, do not disturb:

- Existing authentication and login workflows.
- Existing custom User model.
- Existing user roles and permissions.
- Existing Super Administrator authority.
- Student registration and student dashboards.
- Student profiles and enrollment workflows.
- Programs and campaign management.
- Pricing and payment management.
- Examination and assessment modules.
- Certificate generation, templates, verification and downloads.
- Ambassador management and referral workflows.
- AI Tools.
- Academic Content Manager.
- Reports & Audit Manager.
- Notifications.
- Existing file and media management.
- Existing Django admin customizations.
- Existing URLs, templates and navigation.
- Existing database records and migrations.
- Existing production configuration and environment variables.

Do not make unrelated improvements while implementing this feature.

Do not rename existing database tables, applications, models, fields, URL namespaces, settings or existing permissions.

Do not change existing business logic.

Do not introduce a new authority or role for backup management.

The existing Super Administrator must be the exclusive authority for this feature.

If an existing integration needs modification, make the smallest possible backward-compatible change and explain why it is necessary.

Before making any changes, inspect the project thoroughly and establish a baseline of its current functionality and tests.

---

# 2. FIRST STEP: INSPECT THE EXISTING PROJECT

Before writing code, inspect:

1. Django project structure.
2. Existing settings architecture.
3. Existing database configuration.
4. Existing custom User model.
5. Existing role and permission implementation.
6. Super Administrator dashboard and navigation.
7. Existing Reports & Audit Manager.
8. Existing audit models and audit services.
9. Existing notification infrastructure.
10. Existing background task or scheduling infrastructure.
11. Existing media and uploaded-file storage.
12. Existing deployment configuration.
13. Existing environment variable handling.
14. Existing test architecture.
15. Existing production database configuration.

The project currently uses a modular Django architecture with PostgreSQL.

Known project context:

- Project directory: `~/Projects/certify`
- Django project package: `config`
- Settings module: `config.settings.development`
- Settings structure includes `config/settings/base.py`
- Database: PostgreSQL
- Existing applications include core, accounts, students, programs, campaigns, enrollments, pricing, projects, examinations, payments, certificates, notifications, reports, audit, marketing, ambassadors and ai_tools.

These details are provided as context, not as permission to assume that the current filesystem is identical.

Always verify the actual current project.

### Baseline requirements

Before implementation:

- Check the current Git branch.
- Check Git status.
- Identify existing uncommitted changes.
- Never overwrite or discard existing uncommitted work.
- Inspect existing migration history.
- Run the existing test suite where practical.
- Record existing test results.
- Identify existing integration points.

Do not reset the Git repository, switch branches unexpectedly, delete files or execute destructive commands.

If the baseline tests already contain failures, document them separately. Do not attribute pre-existing failures to this feature.

---

# 3. APPLICATION ARCHITECTURE

Create a completely separate Django application:

`backup_management`

Keep all new feature-specific functionality inside this application wherever practical.

Suggested structure:

backup_management/
**init**.py
admin.py
apps.py
models.py
urls.py
views.py
forms.py
permissions.py
services/
**init**.py
backup_service.py
backup_scheduler.py
backup_compression.py
backup_encryption.py
backup_verification.py
transfer_service.py
retention_service.py
restoration_service.py
destination_service.py
alert_service.py
locking_service.py
destinations/
**init**.py
base.py
sftp.py
local.py
management/
**init**.py
commands/
**init**.py
create_backup.py
process_pending_backups.py
synchronize_destinations.py
apply_retention.py
verify_backups.py
check_backup_health.py
templates/
backup_management/
dashboard.html
backup_history.html
backup_details.html
destination_list.html
destination_form.html
retention_settings.html
protected_backups.html
recovery_center.html
restore_confirmation.html
alerts.html
static/
backup_management/
css/
js/
tests/
**init**.py
test_models.py
test_permissions.py
test_backup_creation.py
test_backup_verification.py
test_transfer.py
test_retention.py
test_restoration.py
test_destinations.py
test_security.py
test_dashboard.py

You may adjust this structure to match the existing project conventions.

Do not create unnecessary duplicate services or duplicate infrastructure.

Use existing reusable project services where appropriate.

Keep the application independently maintainable and modular.

---

# 4. AUTHORITY AND ACCESS CONTROL

This feature must be accessible exclusively to the existing Super Administrator.

Do not create:

- BACKUP_MANAGER
- BACKUP_OPERATOR
- DATABASE_ADMINISTRATOR
- Any new backup-specific authority or role.

Use the existing Super Administrator role and existing authentication infrastructure.

Requirements:

1. Every backup-management URL must enforce server-side authorization.
2. Hiding navigation links is not sufficient.
3. Direct URL access by unauthorized users must return the appropriate forbidden or authentication response.
4. POST, PUT, DELETE and other state-changing operations must enforce permissions.
5. Use existing CSRF protection.
6. Prevent privilege escalation.
7. Validate object ownership and permissions on every operation.
8. Do not trust frontend authorization checks.

Only the Super Administrator can:

- View backup health.
- Create manual backups.
- Configure backup scheduling.
- Register and manage destinations.
- View backup history.
- Protect and unprotect backups.
- Configure retention policies.
- View backup storage information.
- Initiate restoration.
- Permanently delete backups where permitted.
- Manage backup alerts.

The external Ubuntu device is NOT a CodeAxis administrative user.

It must have its own restricted machine identity and authentication mechanism.

---

# 5. BACKUP ENGINE

Implement a reliable PostgreSQL backup engine.

## 5.1 Automatic scheduled backups

The system must automatically create PostgreSQL backups.

Default schedule:

- Daily backup: Every day.
- Weekly backup: Once per week.
- Monthly backup: Once per month.

Use configurable schedules and time zones.

Default timezone should follow the existing project timezone configuration.

Default retention:

| Backup Type | Retention                  |
| ----------- | -------------------------- |
| Daily       | 7 days                     |
| Weekly      | 4 weeks                    |
| Monthly     | 3 months                   |
| Protected   | Never automatically delete |

Weekly and monthly backups must be independently retained recovery points.

Avoid keeping a backup as daily, weekly and monthly simultaneously unless the system deliberately uses one physical backup with multiple retention classifications.

Define and document the chosen classification strategy.

The system must prevent duplicate scheduled backups for the same schedule and period.

## 5.2 Manual backup

Provide a clearly visible:

**Backup Now**

button in the Super Administrator dashboard.

When clicked:

1. Validate Super Administrator permission.
2. Check database and storage availability.
3. Check available disk space.
4. Acquire a backup execution lock.
5. Create a uniquely identified backup job.
6. Generate the PostgreSQL backup.
7. Compress and encrypt it.
8. Calculate its checksum.
9. Save backup metadata.
10. Set the initial transfer state to Pending.
11. Make it available to eligible registered destinations.
12. Record the complete operation in the audit log.

Show the actual job status.

Do not execute long-running database backup processes directly inside an HTTP request.

Use a background management command, worker or existing task infrastructure.

## 5.3 PostgreSQL backup format

Use PostgreSQL's native backup utilities.

Prefer:

`pg_dump -Fc`

Use the PostgreSQL custom archive format.

Requirements:

- Detect the installed PostgreSQL client version.
- Validate compatibility with the production database.
- Use the correct database connection configuration.
- Never hardcode database credentials.
- Never expose passwords in command-line arguments.
- Use secure process environments or supported password-file mechanisms.
- Capture command output safely.
- Avoid exposing sensitive information in logs.
- Use subprocess execution safely without shell interpolation.
- Apply appropriate process timeouts.
- Handle process termination and failures.
- Validate the resulting archive.

Do not use a database copy operation that produces an inconsistent backup.

For large backups, ensure the process does not exhaust application memory.

## 5.4 Backup consistency

Create backups using PostgreSQL's supported consistent backup mechanisms.

Preserve database ownership and restoration requirements in the backup metadata or associated recovery manifest.

Document any extensions, roles, privileges or external database dependencies needed for a successful restoration.

A database archive must not be marked successful merely because the pg_dump process started.

---

# 6. COMPRESSION AND ENCRYPTION

Security is mandatory.

## 6.1 Compression

Use PostgreSQL custom-format compression or an appropriate additional compression layer when beneficial.

Avoid repeatedly compressing already compressed files without measurable benefit.

Record:

- Original backup size.
- Final encrypted backup size.
- Compression method.
- Compression ratio.
- Backup creation duration.

## 6.2 Encryption

Backups must be encrypted before external transfer.

Prefer a well-established encryption utility such as age.

Use modern, authenticated encryption.

Requirements:

- Encryption keys must be managed outside the dashboard.
- Do not hardcode keys in source code.
- Do not commit private keys or encryption secrets.
- Never store plaintext private keys in the database.
- Use restricted file permissions.
- Support key rotation.
- Preserve the ability to decrypt historical backups using the corresponding recovery key.
- Never delete or replace a required decryption key while backups still depend on it.

Document the recovery-key backup procedure.

The system must clearly distinguish:

- Encrypted backup file.
- Encryption key identifier.
- Checksum of the encrypted file.
- Checksum of the decrypted archive, where appropriate.

Never expose encryption secrets in application logs or API responses.

---

# 7. BACKUP STORAGE ON THE PRODUCTION SERVER

Temporarily store generated backup files in a dedicated production storage directory.

Example:

`/var/lib/codeaxis/backups/`

Do not place production backups inside publicly accessible Django media or static directories.

Requirements:

1. Directory must not be publicly accessible.
2. Directory permissions must be restricted.
3. Django application users must have only the permissions necessary.
4. Prevent directory traversal.
5. Prevent arbitrary file downloads.
6. Use generated internal filenames rather than user-provided paths.
7. Validate all filesystem paths.
8. Handle insufficient disk space.
9. Track storage usage.
10. Prevent simultaneous backup jobs from corrupting files.

Do not assume that a development directory is suitable for production storage.

Provide configurable paths through environment variables.

Example:

`CODEAXIS_BACKUP_STORAGE_PATH=/var/lib/codeaxis/backups`

Use safe defaults for development without weakening production security.

---

# 8. BACKUP DATABASE MODELS

Design normalized Django models with appropriate indexes, constraints and relationships.

You may create additional models if necessary.

At minimum, implement the following logical entities.

## 8.1 BackupRecord

Suggested fields:

- UUID primary key.
- Backup identifier.
- Backup type: DAILY / WEEKLY / MONTHLY / MANUAL.
- Database name or database identifier.
- Backup filename.
- Internal storage path.
- Original file size.
- Final encrypted file size.
- Compression method.
- Encryption method.
- Encryption key identifier.
- SHA-256 checksum.
- Archive checksum where applicable.
- Status.
- Creation timestamp.
- Completion timestamp.
- Expiry timestamp.
- Protected flag.
- Protection timestamp.
- Protection reason.
- Backup metadata.
- Created by.
- Failure reason.
- Last verification timestamp.

Possible backup lifecycle statuses:

- QUEUED
- RUNNING
- COMPLETED
- FAILED
- PENDING_TRANSFER
- TRANSFERRED
- VERIFIED
- PROTECTED
- EXPIRED

Choose a coherent state model.

IMPORTANT:

Do not combine independent concepts into one confusing status field.

For example:

- Backup generation status.
- Destination transfer status.
- Verification status.
- Protection status.

These may require separate fields or related models.

A backup can be successfully created while transfer is pending.

A backup can be transferred but not verified.

A backup can be verified and protected.

Model these states correctly.

## 8.2 BackupDestination

Suggested fields:

- UUID.
- Destination name.
- Destination type.
- Enabled/disabled status.
- Destination configuration.
- Credential reference.
- Registration timestamp.
- Last synchronization timestamp.
- Last successful transfer timestamp.
- Connection status.
- Last connection error.
- Device identity.
- Last heartbeat.
- Created by.
- Updated timestamp.

Never store raw SSH private keys or passwords in ordinary model fields.

Use secure credential references and an appropriate secret-management strategy.

## 8.3 BackupTransfer

Track each backup-to-destination transfer independently.

Suggested fields:

- Backup.
- Destination.
- Transfer status.
- Transfer start time.
- Transfer completion time.
- Verification time.
- Transfer attempts.
- Transferred bytes.
- Checksum verification result.
- Failure reason.
- Remote backup identifier.
- Agent receipt reference.

A backup may be transferred to multiple destinations.

Do not assume that one successful destination means every destination has synchronized.

## 8.4 BackupRetentionPolicy

Suggested fields:

- Daily retention duration.
- Weekly retention duration.
- Monthly retention duration.
- Protected backup policy.
- Enabled status.
- Last execution timestamp.
- Updated by.
- Updated timestamp.

## 8.5 BackupAlert

Track:

- Alert type.
- Severity.
- Message.
- Related backup.
- Related destination.
- Creation time.
- Resolved status.
- Resolution timestamp.

## 8.6 BackupRestoreJob

Track:

- Selected backup.
- Restore status.
- Initiated by.
- Confirmation timestamp.
- Start timestamp.
- Completion timestamp.
- Restore destination database.
- Result.
- Failure details.
- Pre-restore backup reference.
- Related audit event.

Never store database passwords in restore-job records.

## 8.7 BackupDeviceCredential

If required, use a separate secure credential reference model.

Never expose credential contents through Django admin, dashboard templates, serializers or ordinary model representations.

Use the existing project conventions without weakening secret handling.

---

# 9. EXTERNAL DEVICE REGISTRATION AND MANAGEMENT

Create a Destination Management section.

The Super Administrator must be able to:

1. Register a new backup destination.
2. Give it a recognizable name.
3. Select destination type.
4. Enable the destination.
5. Disable the destination.
6. Replace a destination.
7. Revoke its credentials.
8. View synchronization history.
9. View last heartbeat.
10. View last successful transfer.
11. View pending transfers.
12. View device connection health.

Initial supported destination:

**Ubuntu/Linux via restricted SSH/SFTP.**

Prepare the destination abstraction so future integrations can support:

- S3-compatible object storage.
- Additional Linux servers.
- Other secure storage providers.

## Important device lifecycle rules

Disabling a destination must not delete existing backup files or their history.

Replacing a destination must not automatically invalidate existing verified recovery copies.

Revoking a destination credential must immediately prevent new authenticated transfers.

A destination with pending backups must show a warning before being disabled.

Do not automatically delete the server's only usable copy because a device was disabled, replaced or disconnected.

---

# 10. EXTENSIBLE DESTINATION ARCHITECTURE

Implement a provider-independent destination interface.

Example conceptual interface:

`BackupDestinationBackend`

Required operations:

- connect()
- authenticate()
- upload()
- download()
- list_backups()
- check_exists()
- verify_checksum()
- delete_backup()
- disconnect()
- health_check()

Adapt these methods to the pull-based architecture where necessary.

Implement initially:

`SFTPDestinationBackend`

Keep the interface independent of SFTP-specific assumptions.

Future implementations may include:

`S3DestinationBackend`

Do not introduce an S3 dependency unless it is actually needed for the initial implementation.

Do not hardcode Linux paths, SFTP behavior or SSH assumptions into the core backup engine.

Backup creation, retention, encryption, verification and restoration must remain independent of the storage provider.

---

# 11. SECURE UBUNTU BACKUP SYNCHRONIZATION AGENT

This is one of the most important parts of the feature.

Create a separate, lightweight Python-based synchronization agent.

Suggested directory inside the project:

`backup_management/agent/`

Suggested files:

- agent.py
- config.example.yaml
- requirements.txt
- install.sh
- uninstall.sh
- codeaxis-backup-agent.service
- codeaxis-backup-agent.timer
- README.md

The actual agent deployment must be independent of the Django application runtime.

## 11.1 Agent registration

A new Ubuntu device must be registered through the Super Administrator dashboard.

Registration should generate or provision:

- Unique device identity.
- Restricted SSH/SFTP authentication credentials.
- Destination identifier.
- Authorized backup directory.
- Device configuration.
- Secure credential installation instructions.

Prefer public-key SSH authentication.

The private key must be generated and retained on the external device.

Never transmit the private key to the production server.

Never expose it in the dashboard.

Use a dedicated restricted SFTP account.

The SFTP account must:

- Access only the designated backup directory.
- Have no shell access.
- Have no unnecessary sudo permissions.
- Be unable to access application source code.
- Be unable to access database files.
- Be unable to modify or delete existing server backups.
- Have the minimum permissions needed for read-only backup downloads.

The device must initiate outbound connections to the production server.

Do not require the production server to connect to the external device.

## 11.2 Automatic synchronization

When the registered Ubuntu device is online, it must periodically check for pending backups.

Implement:

1. Device authentication.
2. Destination authorization.
3. Pending-backup discovery.
4. Backup metadata retrieval.
5. Secure file download using SFTP.
6. Interrupted-download recovery.
7. Local checksum calculation.
8. Checksum verification.
9. Secure final storage.
10. Verification receipt submission.
11. Server-side transfer status update.
12. Synchronization logging.

Use a systemd service and timer.

The synchronization interval must be configurable.

A reasonable initial default is every 5 minutes.

The agent must work even when:

- The device is temporarily offline.
- The production server is temporarily unavailable.
- The connection is interrupted.
- A transfer is partially completed.
- The system reboots.
- Multiple backups are pending.
- A previously transferred backup is encountered again.

The agent must be idempotent.

It must not repeatedly download verified backups.

## 11.3 Verification receipt

After downloading a backup:

- Calculate its SHA-256 checksum.
- Compare it with the server-provided checksum.
- Verify the complete file size.
- Verify the encrypted file is structurally present.
- Store the file atomically.
- Only after successful validation, submit an authenticated verification receipt.

The server must independently validate the receipt's authenticity and ensure that it corresponds to the correct destination and backup.

Use authenticated communication.

Do not trust a client-provided statement of success without authentication.

Use a suitable mechanism such as device-bound credentials or signed receipts.

A checksum proves file integrity, not successful database restoration. Keep these concepts separate.

Only then should the transfer be marked VERIFIED.

## 11.4 Device monitoring

Report:

- Device online/offline state.
- Last heartbeat.
- Last successful synchronization.
- Last successful transfer.
- Pending backup count.
- Last failure.
- Agent version.

Do not treat a missing heartbeat as proof that the device is permanently unavailable.

Use configurable health thresholds.

---

# 12. BACKUP TRANSFER STATE MANAGEMENT

Track transfer status separately for every destination.

Required user-visible states:

- Pending Transfer
- Transferring
- Transferred
- Verified
- Failed

Also track protection separately.

The system must never mark a backup Verified simply because an SFTP transfer returned success.

The transition must follow:

CREATED
|
v
PENDING TRANSFER
|
v
TRANSFERRING
|
v
TRANSFERRED
|
v
CHECKSUM VERIFICATION
|
+---- FAILURE ----> FAILED
|
v
VERIFIED

Failures must be retryable.

Retries must not create duplicate backup records or corrupt remote files.

Implement exponential backoff or another sensible retry strategy.

Prevent concurrent duplicate transfers using database transactions and locking.

---

# 13. CRITICAL SERVER-COPY PROTECTION

This is an absolute safety requirement.

**NEVER DELETE THE SERVER'S ONLY USABLE RECOVERY COPY.**

A backup file on the production server must not be deleted until all necessary deletion safety conditions have been satisfied.

Before deleting a server backup, verify:

1. Its retention period has expired.
2. It is not protected.
3. It is not currently being transferred.
4. It is not being restored.
5. At least one independent external recovery copy exists.
6. The external copy has completed transfer.
7. The external copy has passed checksum verification.
8. The external destination is still recognized as a valid recovery destination.
9. The backup's decryption key remains available.
10. The backup has not been marked as required for another recovery operation.

If any check fails:

- Do not delete.
- Retain the server backup.
- Record the reason.
- Generate an alert when appropriate.

Implement the deletion process as a safe, independently testable service.

Never allow a failed destination, disabled device, missing file or invalid checksum to satisfy the recovery-copy requirement.

Never use a simple age-based filesystem cleanup script that bypasses database metadata.

Never delete files before their corresponding database state transitions have been safely recorded.

Use atomic operations where possible.

---

# 14. RETENTION MANAGEMENT

Implement configurable retention settings.

Default policy:

| Type      | Default Retention |
| --------- | ----------------- |
| Daily     | 7 days            |
| Weekly    | 4 weeks           |
| Monthly   | 3 months          |
| Protected | Indefinite        |

Retention must be configurable by the Super Administrator.

The interface should display:

- Current policy.
- Last retention execution.
- Next scheduled execution.
- Number of backups eligible for expiration.
- Number of backups retained due to missing verified copies.
- Number of protected backups.

Retention processing must:

1. Identify expired recovery points.
2. Check protection status.
3. Check active jobs.
4. Check external verified copies.
5. Confirm that another valid recovery copy exists.
6. Confirm that required encryption keys are available.
7. Record the deletion decision.
8. Delete only eligible files.
9. Update database records.
10. Write audit events.

Use safe database transactions and filesystem operations.

If deletion fails, do not incorrectly mark the backup as deleted.

Avoid permanent deletion of backup metadata. Keep historical audit information even when backup files are removed.

A retention-policy change must not immediately delete backups without evaluating all safety conditions.

---

# 15. PROTECTED BACKUPS

Provide an option:

**Protect Backup**

The Super Administrator can manually protect a backup.

A protected backup must:

- Never expire automatically.
- Never be deleted by automatic retention.
- Remain protected even when its normal retention period expires.
- Be visibly identified in backup history.
- Record who protected it.
- Record when it was protected.
- Record the protection reason.

Unprotecting must require explicit Super Administrator authorization.

Unprotecting must not immediately delete the backup.

It must only make the backup eligible for future retention evaluation.

Protected backup files must still undergo integrity and storage-health monitoring.

---

# 16. RESTORATION AND DISASTER RECOVERY

Restoration must be a completely separate, protected workflow.

**AUTOMATIC RESTORATION IS STRICTLY PROHIBITED.**

No scheduled task, backup worker, transfer agent, health check or retention process may initiate restoration.

Only the Super Administrator can initiate restoration.

## 16.1 Recovery Center

Create a separate Recovery Center.

Display:

- Available backups.
- Backup timestamp.
- Backup type.
- Database identity.
- Backup size.
- Verification status.
- External destination.
- Encryption status.
- Recovery eligibility.
- Protection status.

Allow the Super Administrator to select a recovery point.

## 16.2 Restoration safeguards

Before restoration:

1. Require Super Administrator authentication.
2. Require password re-authentication or equivalent existing strong authentication.
3. Display a clear warning.
4. Display the selected backup details.
5. Verify the backup checksum.
6. Verify the encryption key is available.
7. Verify the archive can be read.
8. Check PostgreSQL compatibility.
9. Check database permissions.
10. Create a separate pre-restoration backup of the current database.
11. Verify the pre-restoration backup.
12. Require explicit final confirmation.

## 16.3 Restore execution

Use PostgreSQL's supported restoration utilities.

Prefer:

`pg_restore`

Do not overwrite the production database without an explicit, validated restoration plan.

Design the restoration process to support:

- Restoration to a separate recovery database.
- Controlled production restoration.
- Recovery of application media where applicable.
- Restoration failure handling.
- Post-restoration validation.

Production restoration must have a separate explicit confirmation step.

Where possible, restore into a separate database first and validate it before considering production replacement.

Use maintenance mode only when necessary and integrate it with existing project conventions.

Do not modify existing application data during an unapproved restore.

Do not automatically restart, migrate or overwrite the production application without explicit authorization.

## 16.4 Restore audit trail

Record:

- Initiating Super Administrator.
- Selected backup.
- Original database identity.
- Restoration target.
- Pre-restoration backup.
- Start and completion times.
- Result.
- Failure reason.
- Confirmation details.

Never expose credentials in restoration logs.

---

# 17. APPLICATION FILES AND MEDIA BACKUPS

PostgreSQL alone is insufficient for complete CodeAxis disaster recovery.

The application also contains persistent files such as:

- Student-uploaded documents.
- Certificates.
- Certificate PDF files.
- Certificate backgrounds and templates.
- Other important uploaded media.
- Other persistent application-generated files.

Implement a separate application-files backup capability.

Requirements:

1. Inspect the actual production media configuration.
2. Identify persistent application data directories.
3. Exclude temporary files, caches and unnecessary generated data.
4. Preserve file permissions and directory structure where appropriate.
5. Generate a manifest.
6. Calculate checksums.
7. Compress and encrypt the archive.
8. Transfer it using the same destination framework.
9. Verify it independently.
10. Restore files through a protected workflow.

Do not blindly archive the complete project directory.

Never include:

- `.env` files.
- SSH private keys.
- Database passwords.
- Encryption private keys.
- Git credentials.
- Unnecessary source-control files.
- Temporary caches.

Create an explicit, configurable inclusion/exclusion policy.

Ensure that database and media backup metadata can be associated for recovery-point selection.

Do not claim full application recovery if only the database has been restored.

---

# 18. SUPER ADMINISTRATOR DASHBOARD

Integrate the new section into the existing Super Administrator dashboard.

Navigation:

**Super Administrator → System Infrastructure → Backup & Recovery**

Use the existing UI framework, design system, templates, navigation patterns and styling conventions.

Do not redesign the existing Super Administrator dashboard.

Create a professional, responsive, modern enterprise-grade interface.

The feature should look native to CodeAxis.

## 18.1 Overview dashboard

Display summary cards:

- Overall Backup Health.
- Latest Successful Backup.
- Last Successful External Transfer.
- Pending Transfers.
- Verified External Copies.
- Registered Devices.
- Online Devices.
- Failed Backup Jobs.
- Total Backup Storage.
- Protected Backups.

Do not hardcode any dashboard values.

All data must come from real database records and actual system status.

## 18.2 Quick actions

Provide:

- Backup Now.
- Manage Destinations.
- View Backup History.
- Manage Retention.
- Protected Backups.
- Recovery Center.

Every button must perform its actual intended operation.

## 18.3 Backup history

Provide a searchable, filterable and paginated history table.

Columns:

- Backup ID.
- Backup Type.
- Created At.
- Backup Size.
- Creation Status.
- Transfer Status.
- Verification Status.
- Destination.
- Protection Status.
- Expiry.
- Actions.

Actions may include:

- View Details.
- Protect.
- Unprotect.
- Retry Transfer.
- Download metadata.
- Initiate restoration.

Do not expose raw backup storage paths or credentials unnecessarily.

## 18.4 Destination management

Display:

- Destination name.
- Device type.
- Enabled status.
- Online/offline status.
- Last heartbeat.
- Last synchronization.
- Last successful transfer.
- Pending backups.
- Failed transfers.

Provide safe management actions.

## 18.5 Storage monitoring

Display:

- Total backup storage.
- Used storage.
- Available storage.
- Database backup storage.
- Application files backup storage.
- Protected storage.
- Oldest backup.
- Storage growth information.

Use actual filesystem statistics.

Never present fabricated values.

## 18.6 Retention settings

Provide an administrative interface for changing:

- Daily retention.
- Weekly retention.
- Monthly retention.
- Protected backup behavior.
- Retention execution schedule.

Validate all input server-side.

Require confirmation before saving potentially destructive retention changes.

## 18.7 Alerts and failures

Display:

- Failed scheduled backups.
- Failed transfers.
- Failed verification.
- Offline devices.
- Extended synchronization delays.
- Low disk space.
- Expired encryption keys.
- Retention deletion failures.
- Restore failures.

Allow the Super Administrator to acknowledge and resolve alerts.

Do not silently suppress unresolved critical alerts.

---

# 19. ALERTS AND NOTIFICATIONS

Integrate with the existing CodeAxis notification infrastructure where appropriate.

Generate alerts when:

1. Scheduled backup fails.
2. Manual backup fails.
3. Backup creation takes unusually long.
4. External transfer fails.
5. Verification fails.
6. Registered device has not synchronized within the configured threshold.
7. Destination becomes unavailable.
8. Disk space becomes critically low.
9. Retention cannot safely delete an expired backup.
10. Encryption key becomes unavailable.
11. Restoration fails.

Provide configurable synchronization-health thresholds.

Do not send unlimited repeated notifications for the same unresolved issue.

Implement deduplication, cooldowns or equivalent alert controls.

Keep alert history.

---

# 20. AUDIT LOG INTEGRATION

Use the existing CodeAxis audit infrastructure.

Do not create an unrelated second audit system unless the current architecture makes that unavoidable.

Record all security-relevant operations:

- Backup creation.
- Scheduled backup execution.
- Manual backup requests.
- Backup completion.
- Backup failure.
- Compression.
- Encryption.
- Destination registration.
- Destination modification.
- Destination enable/disable.
- Credential revocation.
- Transfer start.
- Transfer completion.
- Transfer failure.
- Verification.
- Protection.
- Unprotection.
- Retention evaluation.
- Automatic deletion.
- Failed deletion.
- Manual deletion.
- Restore initiation.
- Restore confirmation.
- Restore completion.
- Restore failure.
- Retention configuration changes.
- Security-related administrative actions.

Include:

- Timestamp.
- Actor or machine identity.
- Action.
- Related backup.
- Related destination.
- Result.
- Relevant non-sensitive metadata.

Never record:

- Passwords.
- SSH private keys.
- Encryption private keys.
- Secret tokens.
- Database connection strings containing credentials.

Audit events should be append-only through normal application workflows.

Do not allow ordinary dashboard operations to modify or erase historical audit records.

---

# 21. SCHEDULING AND BACKGROUND PROCESSING

Do not execute backup operations synchronously inside Django HTTP requests.

Inspect existing scheduling and background-task infrastructure first.

Reuse existing infrastructure if suitable.

If no appropriate infrastructure exists, implement reliable Django management commands that can be executed through production systemd timers or another established scheduler.

Required operations:

- Scheduled backup creation.
- Pending transfer processing.
- Backup verification.
- Retention processing.
- Device health checks.
- Alert generation.
- Storage monitoring.

Each scheduled operation must be independently executable.

Implement:

- Database-level job locking.
- Idempotency.
- Retry handling.
- Failure logging.
- Execution timeouts.
- Safe process termination.
- Duplicate-job prevention.

Do not introduce Celery, Redis or another major infrastructure dependency without a demonstrated need.

Provide production scheduling documentation.

Never silently rely on a developer running a command manually for automatic backups to work.

---

# 22. SECURITY REQUIREMENTS

This feature handles the most sensitive data in CodeAxis.

Security must be designed into every layer.

Mandatory protections:

1. Restricted Super Administrator access.
2. Dedicated SFTP identity.
3. SSH public-key authentication.
4. No shell access for the backup account.
5. Restricted remote filesystem permissions.
6. Encryption before transfer.
7. Secure secret management.
8. SHA-256 verification.
9. Secure credential rotation.
10. CSRF protection.
11. Input validation.
12. Path traversal prevention.
13. Command injection prevention.
14. Safe subprocess execution.
15. Rate limiting for sensitive endpoints.
16. Authenticated device communication.
17. Replay protection for verification receipts.
18. Secure temporary file handling.
19. Atomic file operations.
20. Safe failure handling.
21. No sensitive information in application logs.
22. No secret information in HTML or JavaScript.
23. No public backup download endpoints.
24. No public restoration endpoints.
25. No credential exposure through Django admin.

Use HTTPS for agent control and receipt communication.

Validate destination identity on every transfer request.

Do not trust a destination identifier supplied by an unauthenticated client.

Never use hardcoded credentials.

Never weaken Django security settings to make the agent work.

---

# 23. ENVIRONMENT CONFIGURATION

Use environment variables for deployment-specific settings.

Suggested names:

CODEAXIS_BACKUP_ENABLED
CODEAXIS_BACKUP_STORAGE_PATH
CODEAXIS_BACKUP_TEMP_PATH
CODEAXIS_BACKUP_TIMEZONE
CODEAXIS_BACKUP_ENCRYPTION_ENABLED
CODEAXIS_BACKUP_ENCRYPTION_KEY_REFERENCE
CODEAXIS_BACKUP_SFTP_ENABLED
CODEAXIS_BACKUP_AGENT_INTERVAL
CODEAXIS_BACKUP_DEVICE_HEARTBEAT_TIMEOUT
CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD
CODEAXIS_BACKUP_PROCESS_TIMEOUT
CODEAXIS_BACKUP_MAX_RETRIES

These are proposed names, not permission to duplicate existing settings.

Inspect existing configuration conventions and reuse them.

Requirements:

- Never commit production secrets.
- Update `.env.example` with non-sensitive placeholders.
- Do not overwrite `.env`.
- Do not print secret values.
- Validate missing configuration.
- Fail safely when critical configuration is invalid.
- Separate development and production behavior.

If backup encryption is mandatory in production, do not silently fall back to plaintext.

---

# 24. DATABASE MIGRATIONS AND DATA SAFETY

Create migrations only for the new application and absolutely necessary additive integration changes.

Requirements:

1. No destructive migration.
2. No existing table deletion.
3. No existing column removal.
4. No existing field renaming.
5. No alteration of existing records.
6. No default changes that affect unrelated modules.
7. No changes to the existing custom User model unless strictly necessary and backward-compatible.

Use appropriate:

- Foreign keys.
- Unique constraints.
- Database indexes.
- Check constraints.
- Transaction boundaries.

Test migration application against the existing database architecture.

Do not execute production migrations automatically.

Provide migration commands and deployment instructions.

---

# 25. TESTING REQUIREMENTS

Testing is mandatory.

Do not claim that the feature is complete just because the pages load.

Create comprehensive automated tests.

## 25.1 Model tests

Test:

- Backup creation.
- Backup state transitions.
- Destination registration.
- Transfer records.
- Retention policy.
- Protected backups.
- Restore jobs.
- Constraints and indexes.

## 25.2 Permission tests

Verify that:

- Super Administrator can access all authorized functions.
- Students cannot access backup management.
- Ambassadors cannot access backup management.
- Other administrative authorities cannot access it unless they already possess the actual Super Administrator permission.
- Anonymous users cannot access it.
- Direct URL requests are protected.
- Unauthorized POST requests fail safely.

## 25.3 Backup tests

Test:

- Successful PostgreSQL backup.
- Failed pg_dump execution.
- Missing PostgreSQL utilities.
- Invalid database configuration.
- Insufficient disk space.
- Corrupted backup archive.
- Compression failures.
- Encryption failures.
- Checksum generation.
- Duplicate scheduled jobs.
- Concurrent backup execution.

Use isolated test databases and mocked subprocess execution where appropriate.

Never run destructive restoration tests against the real production database.

## 25.4 Transfer tests

Test:

- Successful SFTP transfer.
- Offline device.
- Invalid SSH authentication.
- Partial download.
- Interrupted transfer.
- Duplicate transfer.
- Incorrect checksum.
- Invalid verification receipt.
- Expired credentials.
- Disabled destination.
- Destination replacement.
- Retry behavior.

## 25.5 Retention tests

Test:

- Daily retention.
- Weekly retention.
- Monthly retention.
- Protected backups.
- Expired backups.
- Verified external copies.
- Missing external copies.
- Corrupted external copies.
- Disabled destination.
- Multiple destinations.
- Active transfers.
- Active restore operations.
- Failed deletion.
- Retention-policy changes.

**Most importantly:** Explicitly test that the server's only usable recovery copy is never deleted.

## 25.6 Restoration tests

Test:

- Successful restoration into a separate test database.
- Invalid backup.
- Missing decryption key.
- Incompatible PostgreSQL version.
- Missing database permissions.
- Pre-restore backup failure.
- Restore failure.
- Unauthorized restore request.
- Missing confirmation.
- Restore audit logging.

Never use a real production database for automated destructive tests.

## 25.7 Regression testing

Run the complete existing CodeAxis test suite.

The project has previously had a large test suite, but inspect the current count rather than assuming it is unchanged.

Run:

- New application tests.
- Existing application tests.
- Full Django test suite.
- Django system checks.
- Migration checks.
- URL and template checks.
- Security-related tests.

Where practical, verify that existing workflows remain functional.

Do not modify unrelated tests merely to make the suite pass.

Do not delete or skip failing tests to hide regressions.

---

# 26. PERFORMANCE AND RELIABILITY

Implement the feature for a production environment.

Requirements:

- Stream large backup files.
- Avoid loading complete archives into memory.
- Use bounded worker concurrency.
- Avoid blocking Django web workers.
- Use safe database locking.
- Use efficient indexed queries.
- Paginate backup history.
- Avoid N+1 queries.
- Use efficient storage calculations.
- Avoid unnecessary repeated filesystem scans.
- Avoid excessive heartbeat requests.
- Handle temporary storage cleanup safely.
- Prevent orphaned backup files.
- Prevent orphaned database records.
- Recover gracefully after process crashes.

Use appropriate logging and operational metrics.

Do not add unnecessary dependencies.

---

# 27. DOCUMENTATION AND DEPLOYMENT

Create comprehensive documentation.

Suggested files:

`backup_management/README.md`

`backup_management/DEPLOYMENT.md`

`backup_management/RESTORATION.md`

`backup_management/UBUNTU_AGENT_SETUP.md`

`backup_management/SECURITY.md`

`backup_management/RETENTION_POLICY.md`

Documentation must explain:

1. Application architecture.
2. Installation.
3. Database migrations.
4. Environment configuration.
5. Production backup directory setup.
6. PostgreSQL utility requirements.
7. Encryption setup.
8. SSH key generation.
9. Restricted SFTP account configuration.
10. Ubuntu device registration.
11. Ubuntu agent installation.
12. systemd service and timer setup.
13. Automatic synchronization.
14. Backup monitoring.
15. Retention configuration.
16. Protected backups.
17. Disaster recovery.
18. Database restoration.
19. Media restoration.
20. Credential rotation.
21. Troubleshooting.
22. Recovery-key preservation.

Provide copy-paste-ready commands where appropriate.

Clearly separate development and production instructions.

Never include real secrets in documentation.

---

# 28. FUTURE EXTENSIBILITY

Design the system so that future storage providers can be added without redesigning the backup engine.

Future integrations may include:

- Amazon S3.
- Cloudflare R2.
- MinIO.
- Other S3-compatible storage.
- Additional Linux servers.
- Other secure remote storage destinations.

Do not implement unnecessary future providers now.

The current implementation must fully support Ubuntu/Linux through SFTP.

Keep:

- Backup generation.
- Encryption.
- Compression.
- Verification.
- Retention.
- Audit logging.
- Restoration.

Independent of destination-specific logic.

Do not make the core BackupRecord model depend on a specific SFTP implementation.

---

# 29. ACCEPTANCE CRITERIA

The implementation will only be considered complete when all the following conditions are satisfied.

### Backup generation

- [ ] Automatic daily backup works.
- [ ] Weekly backup works.
- [ ] Monthly backup works.
- [ ] Manual Backup Now works.
- [ ] PostgreSQL archive is valid.
- [ ] Compression works.
- [ ] Encryption works.
- [ ] Checksums are generated.
- [ ] Backup metadata is stored.

### External synchronization

- [ ] Ubuntu device can be registered.
- [ ] Restricted SSH/SFTP authentication works.
- [ ] Device can securely pull pending backups.
- [ ] Automatic synchronization works.
- [ ] Interrupted transfers recover safely.
- [ ] Checksums are verified.
- [ ] Authenticated receipts update server status.
- [ ] Multiple destinations are supported.

### Retention and protection

- [ ] Daily retention is configurable.
- [ ] Weekly retention is configurable.
- [ ] Monthly retention is configurable.
- [ ] Protected backups never expire automatically.
- [ ] Expired backups are evaluated safely.
- [ ] Server's only usable recovery copy is never deleted.
- [ ] External verification is mandatory before eligible deletion.
- [ ] Retention decisions are audited.

### Restoration

- [ ] Recovery Center works.
- [ ] Restoration is manual only.
- [ ] Super Administrator authorization is enforced.
- [ ] Re-authentication and explicit confirmation work.
- [ ] Pre-restoration backup is created and verified.
- [ ] Restoration into a separate database works.
- [ ] Restoration failures are safely handled.
- [ ] Restore events are audited.

### Dashboard and monitoring

- [ ] Dashboard displays real backup health.
- [ ] Backup history works.
- [ ] Destination management works.
- [ ] Pending transfers are visible.
- [ ] Storage monitoring works.
- [ ] Retention settings work.
- [ ] Protected backups are visible.
- [ ] Alerts work.
- [ ] Failure history is visible.

### Security and regression

- [ ] No SSH private keys exposed.
- [ ] No database passwords exposed.
- [ ] No encryption secrets exposed.
- [ ] Unauthorized access is blocked.
- [ ] No public backup download.
- [ ] No automatic restoration.
- [ ] Existing CodeAxis functionality remains intact.
- [ ] Existing test suite passes, except any independently documented pre-existing failures.
- [ ] New feature tests pass.
- [ ] Django system checks pass.
- [ ] Migrations are valid and non-destructive.

---

# 30. STRICT IMPLEMENTATION INSTRUCTIONS FOR OPENCODE

Follow this implementation sequence.

### Phase 1 — Inspection

Inspect the project and report:

- Existing architecture.
- Super Administrator integration point.
- Existing audit infrastructure.
- Existing notification infrastructure.
- Database configuration.
- Existing background processing.
- Existing media storage.
- Current test baseline.
- Potential compatibility risks.

Do not modify unrelated files.

### Phase 2 — Architecture and Models

Create the isolated Django application.

Implement:

- Models.
- Relationships.
- Constraints.
- Indexes.
- Migrations.
- Permission services.
- Destination abstraction.

### Phase 3 — Backup Engine

Implement:

- PostgreSQL backup creation.
- Compression.
- Encryption.
- Checksum generation.
- Backup metadata.
- Failure recovery.
- Manual backup operation.
- Automatic scheduling.

### Phase 4 — External Device Integration

Implement:

- Destination registration.
- Restricted SFTP configuration.
- Ubuntu synchronization agent.
- Automatic pull.
- Transfer management.
- Verification receipts.
- Heartbeat monitoring.
- Retry handling.

### Phase 5 — Retention and Protection

Implement:

- Daily/weekly/monthly retention.
- Protected backups.
- Safe expiration.
- Verified-copy checks.
- Server-copy protection.
- Safe deletion.

### Phase 6 — Restoration

Implement:

- Recovery Center.
- Re-authentication.
- Confirmation workflow.
- Pre-restoration backup.
- Separate-database restoration.
- Controlled production restoration.
- Restore auditing.

### Phase 7 — Dashboard and Audit

Integrate the feature into the existing Super Administrator Panel.

Implement:

- Overview.
- Backup history.
- Device management.
- Transfer monitoring.
- Storage monitoring.
- Retention settings.
- Protected backups.
- Recovery Center.
- Alerts.
- Audit integration.

### Phase 8 — Testing

Run all new tests.

Run existing CodeAxis regression tests.

Fix failures introduced by your implementation.

Do not hide failures by skipping tests or changing unrelated business logic.

### Phase 9 — Documentation

Create the deployment, security, agent installation, retention and restoration documentation.

### Phase 10 — Final Verification

Inspect every changed file.

Check migrations.

Check permissions.

Check secret exposure.

Check retention safety.

Check restoration safeguards.

Check existing functionality.

Prepare a detailed implementation report.

---

# 31. FINAL REPORT REQUIREMENTS

After completing the implementation, provide a structured report containing:

1. Summary of implemented functionality.
2. New files created.
3. Existing files modified.
4. New Django models.
5. New migrations.
6. New URLs and dashboard pages.
7. New management commands.
8. New environment variables.
9. New dependencies.
10. Backup architecture explanation.
11. Ubuntu agent installation instructions.
12. Production scheduling instructions.
13. SSH/SFTP setup instructions.
14. Encryption and key-management instructions.
15. Retention and deletion safety explanation.
16. Restoration instructions.
17. Audit integration details.
18. Automated test results.
19. Existing regression test results.
20. Outstanding limitations or production prerequisites.

Clearly identify anything that is implemented but has not been verified in a real production environment.

Do not claim that an external transfer, encryption setup, restoration or scheduled backup works unless it has actually been tested or appropriately verified.

---

# 32. NON-NEGOTIABLE FINAL RULES

1. Never break existing CodeAxis functionality.
2. Never introduce a separate backup authority.
3. Never expose credentials or private keys.
4. Never delete the only usable recovery copy.
5. Never automatically restore a database.
6. Never perform unsafe production database operations.
7. Never silently ignore backup failures.
8. Never mark a backup verified without actual verification.
9. Never mark a backup deleted before successful deletion.
10. Never make the SFTP implementation mandatory for future storage providers.
11. Never execute large backup operations directly in HTTP requests.
12. Never bypass existing authorization.
13. Never overwrite existing user data.
14. Never remove or reset existing database records.
15. Never alter unrelated modules to simplify this implementation.
16. Never report untested functionality as production-ready.
17. Never sacrifice data safety for convenience or implementation speed.

If any requirement conflicts with the current architecture, inspect the conflict, choose the safest backward-compatible solution, and document the decision.

If a feature cannot be implemented safely with the available infrastructure, do not fake it or silently omit it. Explain the blocker and implement only the safe portions.

**FINAL OBJECTIVE:**

Deliver a complete, modular, secure, maintainable and production-oriented Backup & Recovery Management System for CodeAxis, controlled exclusively by the existing Super Administrator, with automated PostgreSQL and application-file backups, encrypted offsite Ubuntu synchronization, integrity verification, safe retention, protected recovery points, manual disaster restoration, complete audit logging and a professional administrative dashboard.

The existing CodeAxis application must continue functioning without unintended behavioral changes.

**Data safety and backward compatibility take priority over implementation speed.**
