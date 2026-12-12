# Task: Create Complete CodeAxis Backup & Recovery Super Administrator User Manual

Act as a Senior Technical Documentation Engineer, Django System Analyst, DevOps Engineer and Database Administrator.

The Backup & Recovery Management System has already been implemented in my CodeAxis Django project.

Your task is to inspect the ACTUAL IMPLEMENTED CODE and create a comprehensive, practical, step-by-step user manual for operating this feature as the CodeAxis Super Administrator.

**Output file:**
`CODEAXIS_BACKUP_RECOVERY_USER_MANUAL.md`

Save this file in the project root.

## 1. Important Instructions

- First inspect the complete `backup_management` application.
- Inspect its models, views, URLs, templates, forms, permissions, services, management commands, settings and environment variables.
- Inspect the Ubuntu synchronization agent and its installation files.
- Inspect the actual dashboard and available actions.
- Identify all implemented features and their real workflows.
- Do not assume functionality exists just because it was mentioned in the original implementation specification.
- Document only features that actually exist.
- Clearly identify features requiring additional server-side configuration or manual setup.
- Do not modify existing application functionality.
- Do not change any business logic, models, settings or permissions.
- Only create or update the requested Markdown documentation file.
- Never invent commands, environment variables, URL paths, dashboard buttons or configuration fields.

## 2. Required Documentation Sections

### A. Introduction

Explain:

- What Backup & Recovery Management does.
- Why CodeAxis needs it.
- What the Super Administrator controls.
- How the production server and external Ubuntu device communicate.
- Difference between database backups and application media backups.

### B. Complete System Architecture

Explain the complete workflow:

CodeAxis Production Server → Backup Engine → Compression → Encryption → Temporary Server Storage → Ubuntu Device Pull → Checksum Verification → Verified External Recovery Copy.

Explain the responsibilities of each component.

### C. Initial Setup — First-Time Configuration

Provide a complete step-by-step procedure covering:

1. How to open Backup & Recovery in the Super Administrator Panel.
2. How to configure backup storage.
3. How to configure PostgreSQL backup utilities.
4. How to configure encryption.
5. How to preserve encryption recovery keys.
6. How to configure backup scheduling.
7. How to configure retention.
8. How to register the first Ubuntu device.
9. How to configure restricted SSH/SFTP access.
10. How to install the synchronization agent.
11. How to enable automatic synchronization.
12. How to verify the first successful backup.

For every step include:

- Where to navigate.
- What field or option to use.
- What value to enter.
- A realistic example.
- Expected result.
- Common mistakes.

### D. Ubuntu/Linux Device Registration

Explain the complete device registration process with practical examples.

Include:

- Device name.
- Destination type.
- SSH/SFTP hostname.
- Port.
- Username.
- Authentication method.
- Remote backup directory.
- Public/private SSH key handling.
- Agent configuration.
- Device registration and activation.
- Connection testing.
- First synchronization.

Show example configuration files using placeholder values.

Never use real credentials or private keys.

Clearly explain which commands execute on the production server and which execute on the Ubuntu backup device.

### E. Automatic Backup Workflow

Explain:

- Daily backups.
- Weekly backups.
- Monthly backups.
- Manual Backup Now.
- How backup jobs are created.
- How to monitor progress.
- How to identify failures.
- How to retry failed jobs.
- How to confirm successful backup creation.

Include a realistic example:

For example, a daily CodeAxis backup created on 23 November 2026 at 02:00 AM, transferred to the registered Ubuntu device, checksum verified and marked Verified.

Use illustrative examples, not fabricated claims about actual system status.

### F. Understanding Backup Statuses

Explain each implemented status separately:

- Queued.
- Running.
- Completed.
- Pending Transfer.
- Transferring.
- Transferred.
- Verified.
- Failed.
- Protected.
- Expired.

If the implementation uses separate status fields, explain how they interact.

Provide a practical example of a backup moving from creation to verification.

### G. Backup Destination Management

Explain:

- Adding a new destination.
- Enabling a destination.
- Disabling a destination.
- Replacing a destination.
- Revoking credentials.
- Checking online/offline status.
- Understanding heartbeat.
- Monitoring synchronization.
- Managing multiple destinations.

Explain what happens to existing backups when a destination is disabled or replaced.

### H. Retention Policy Management

Explain the default policy:

| Backup Type | Retention |
| Daily | 7 days |
| Weekly | 4 weeks |
| Monthly | 3 months |
| Protected | Never automatically delete |

Provide a realistic date-based example.

Explain:

- How backups become eligible for expiration.
- Why expired backups may still remain on the server.
- How verified external copies affect deletion eligibility.
- How protected backups work.
- How to protect and unprotect a backup.
- Why the system must preserve the only usable recovery copy.

### I. Manual Backup Procedure

Provide a numbered, beginner-friendly procedure:

1. Open Backup & Recovery.
2. Click Backup Now.
3. Select the available backup options, if implemented.
4. Confirm the operation.
5. Monitor the job.
6. Inspect the generated backup.
7. Confirm external synchronization.
8. Confirm verification.

Include expected results and troubleshooting.

### J. Complete Restoration Workflow

This section is especially important.

Explain the complete disaster recovery process.

Include:

1. How to identify an appropriate recovery point.
2. How to inspect backup verification status.
3. How to identify the destination containing the backup.
4. How to confirm encryption-key availability.
5. How to obtain the backup.
6. How to validate its checksum.
7. How to restore into a separate test database.
8. How to verify the restored database.
9. How to create a pre-restoration backup.
10. How to initiate controlled production restoration.
11. How to verify CodeAxis after restoration.
12. How to inspect the restore audit log.

Clearly explain the difference between:

- Test restoration.
- Production restoration.

Emphasize that restoration must NEVER happen automatically.

Include an illustrative disaster scenario in which the production PostgreSQL database becomes unavailable and the Super Administrator recovers CodeAxis using a verified external backup.

### K. Application Files and Certificate Recovery

Explain how to recover:

- Student-uploaded documents.
- Certificate PDFs.
- Certificate templates.
- Uploaded media.
- Other included persistent application files.

Clearly distinguish database restoration from media restoration.

Do not claim that these files are backed up if the actual implementation does not support them.

### L. Monitoring and Dashboard Guide

Explain every dashboard card, table, status indicator and action.

Include:

- Backup health.
- Latest backup.
- Last successful transfer.
- Pending transfers.
- Verified copies.
- Registered devices.
- Storage usage.
- Backup history.
- Alerts.
- Failure history.
- Protected backups.

Explain what actions the Super Administrator should take when a warning or failure appears.

### M. Troubleshooting Guide

Include practical solutions for:

- PostgreSQL pg_dump not found.
- Invalid database configuration.
- Insufficient disk space.
- Encryption failure.
- Missing encryption key.
- SSH authentication failure.
- SFTP permission denied.
- Ubuntu device offline.
- Agent not running.
- systemd timer not executing.
- Pending transfers not downloading.
- Checksum mismatch.
- Verification receipt rejected.
- Backup stuck in processing.
- Retention not deleting expired backups.
- Restore failure.
- PostgreSQL version incompatibility.

For each issue provide:

- Possible cause.
- Diagnostic command.
- Safe solution.
- Expected successful output or status.

Only use commands verified against the actual implementation and operating environment.

### N. Recommended Daily and Weekly Administration Routine

Provide a practical checklist.

Daily:

- Check backup health.
- Check latest successful backup.
- Check pending transfers.
- Check device synchronization.
- Check failed jobs.
- Check available storage.

Weekly:

- Review backup history.
- Confirm verified external copies.
- Inspect alerts.
- Check retention execution.
- Review protected backups.

Monthly:

- Perform a test restoration.
- Review encryption-key availability.
- Review destination credentials.
- Review storage growth.
- Verify disaster recovery documentation.

### O. Security Best Practices

Explain:

- Why credentials must remain secret.
- Why private SSH keys must never be uploaded to the dashboard.
- How to protect encryption keys.
- Why backup devices should use restricted accounts.
- Why backup downloads must not be public.
- Why the only recovery copy must never be deleted.
- Why production restoration needs explicit confirmation.

### P. Complete Practical Example

Create one end-to-end example showing how a Super Administrator configures CodeAxis from scratch.

Use this scenario:

- Production server: `codeaxis.example.com` (illustrative hostname).
- External device: Ubuntu Linux.
- Device name: `CodeAxis-Offsite-Ubuntu-01`.
- Backup schedule: Daily at 02:00 AM.
- Weekly backup: Sunday.
- Monthly backup: First day of the month.
- Retention: 7 days / 4 weeks / 3 months.
- Encryption: Enabled.
- Transfer: Restricted SSH/SFTP.
- Verification: SHA-256.
- Restoration: Manual Super Administrator approval.

Walk through the entire process until a backup is successfully verified on the external device.

Explain what the Super Administrator sees at every stage.

Clearly label all example credentials and hostnames as placeholders.

## 3. Documentation Quality Requirements

The manual must be:

- Beginner-friendly.
- Detailed and practical.
- Written in clear English.
- Organized with a table of contents.
- Rich in numbered procedures.
- Equipped with command examples.
- Equipped with example configurations.
- Equipped with troubleshooting tables.
- Suitable for future CodeAxis Super Administrators.
- Accurate to the actual implementation.

Use Markdown tables and code blocks where appropriate.

Add warnings for destructive and security-sensitive operations.

Do not write vague instructions such as "configure the server accordingly."

Explain exactly what to do, where to do it, and how to verify the result.

## 4. Final Verification

After writing the documentation:

1. Verify every referenced command against the implementation.
2. Verify all dashboard navigation paths.
3. Verify all model and status names.
4. Verify all environment variable names.
5. Verify all management command names.
6. Verify the Ubuntu agent setup instructions.
7. Verify the restoration procedure.
8. Identify undocumented or incomplete implementation features.
9. Clearly distinguish automatic operations from manual operations.

If an operation is not implemented, state that explicitly and do not invent a workaround that could compromise data safety.

## 5. Final Output

Create:

`CODEAXIS_BACKUP_RECOVERY_USER_MANUAL.md`

The final manual should serve as the official operational handbook for the CodeAxis Super Administrator.

Do not modify any other file.

At completion, report:

- Documentation file created.
- Sections included.
- Actual implementation limitations discovered.
- Any production configuration still required.

**Remember: This task is documentation-only. Inspect the existing implementation thoroughly, but do not modify the application code or its functionality.**
