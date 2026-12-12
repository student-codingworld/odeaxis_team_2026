# MASTER IMPLEMENTATION PROMPT: CODEAXIS SYSTEM HEALTH CENTER

Act as a Senior Django Architect, Python Backend Engineer, Database Administrator, DevOps Engineer, Security Engineer, and Professional Frontend Developer.

Your task is to implement a complete, professional, lightweight, secure, and production-ready **System Health Center** inside my existing CodeAxis software, exclusively accessible to the SUPER ADMINISTRATOR.

The purpose is to provide centralized monitoring of the entire CodeAxis infrastructure, including PostgreSQL, email delivery, storage, backups, Google Drive connectivity, scheduled jobs, background tasks, application performance, and system alerts.

This is an ADDITIVE FEATURE ONLY.

The existing CodeAxis project is already functional and contains multiple developed modules, workflows, database records, permissions, and business logic.

Your highest priority is to implement this feature WITHOUT breaking, modifying, replacing, refactoring, or disturbing any existing functionality.

---

# 1. PROJECT CONTEXT

Existing project:

- Framework: Django 6.1.2
- Database: PostgreSQL 18.6
- Database name: codeaxis
- Database user: codeaxis
- Settings module: config.settings.development
- Base settings: config/settings/base.py
- Project path: ~/Projects/certify

Existing Django applications include:

- core
- accounts
- students
- programs
- campaigns
- enrollments
- pricing
- projects
- examinations
- payments
- certificates
- notifications
- reports
- audit
- marketing
- ambassadors
- ai_tools

The project has an existing custom User model with role-based authorization and a SUPER ADMINISTRATOR role.

Existing infrastructure includes:

1. PostgreSQL database.
2. Existing email delivery infrastructure.
3. Existing local backup system.
4. Google Drive integration for secondary backup storage.
5. Existing scheduled operations and maintenance processes.
6. Existing Reports & Audit Manager.
7. Existing notification infrastructure.
8. Existing media and document storage.
9. Existing authentication and authorization.
10. Existing administrative dashboards.

IMPORTANT:

These details are project context, not permission to assume the exact implementation.

First inspect the complete project and identify the actual implementation of every infrastructure component before writing code.

Never assume that Celery, Redis, Celery Beat, Django-Q, cron, or any other scheduler is installed.

Reuse the actual existing infrastructure.

---

# 2. ABSOLUTE NON-REGRESSION REQUIREMENTS

These requirements are mandatory.

DO NOT:

- Modify existing business logic.
- Replace existing applications.
- Refactor unrelated modules.
- Rename existing models, fields, URLs, templates, or functions.
- Change existing authentication workflows.
- Change existing role permissions.
- Modify student registration or enrollment workflows.
- Modify examination or certificate workflows.
- Modify payment processing.
- Modify ambassador functionality.
- Modify backup execution logic.
- Modify Google Drive OAuth implementation.
- Modify email delivery implementation.
- Change existing database configurations.
- Change existing environment variables unnecessarily.
- Replace existing frontend frameworks or design systems.
- Change existing sidebar navigation structure except for adding the new menu item.
- Remove existing features.
- Modify existing database records.
- Introduce unnecessary dependencies.
- Introduce a new background task system just for monitoring.
- Introduce a second scheduler.
- Add expensive queries to existing request workflows.
- Add synchronous health checks to every dashboard page load.

DO NOT perform unrelated cleanup or optimization.

Do not change existing workflows just because you discover something that could be improved.

If an existing infrastructure integration cannot be monitored safely, report that limitation instead of modifying the infrastructure to force integration.

The new functionality must remain isolated.

---

# 3. FIRST STEP: COMPLETE PROJECT AUDIT

Before implementation, inspect the existing project.

Identify:

1. Django app registration structure.
2. Existing SUPER ADMINISTRATOR role constant and permission implementation.
3. Existing sidebar and navigation templates.
4. PostgreSQL connection configuration.
5. Existing database backup implementation.
6. Existing Google Drive integration.
7. Existing email backend and delivery implementation.
8. Existing storage configuration.
9. Existing scheduled jobs and their execution mechanisms.
10. Existing background processing mechanisms, if any.
11. Existing logging configuration.
12. Existing Reports & Audit Manager.
13. Existing notification system.
14. Existing test infrastructure.
15. Existing frontend styling and JavaScript conventions.

Read relevant source code before implementation.

Create an internal implementation map identifying:

- Existing component.
- Existing source file.
- Monitoring integration point.
- Whether it supports safe monitoring.
- Any limitations.

Do not duplicate an existing capability.

If an existing feature already provides suitable monitoring data, reuse it.

After the audit, proceed with implementation. Do not stop unnecessarily to ask questions when the repository provides the answer.

---

# 4. CREATE A NEW INDEPENDENT DJANGO APPLICATION

Create a new Django application named:

system_health

Keep all new monitoring functionality inside this application wherever possible.

Suggested architecture:

system_health/
**init**.py
admin.py
apps.py
models.py
urls.py
views.py
permissions.py
forms.py

    services/
        __init__.py
        database_monitor.py
        email_monitor.py
        storage_monitor.py
        backup_monitor.py
        google_drive_monitor.py
        scheduled_job_monitor.py
        performance_monitor.py
        background_task_monitor.py
        security_monitor.py
        diagnostics.py
        health_aggregator.py

    tasks/
        __init__.py
        health_checks.py

    templates/
        system_health/
            overview.html
            database.html
            email.html
            storage.html
            backups.html
            scheduled_jobs.html
            performance.html
            background_tasks.html
            security.html
            alerts.html
            diagnostics.html
            partials/

    static/
        system_health/
            css/
            js/

    migrations/
    tests/

Adjust this structure to follow existing CodeAxis conventions.

Register the new application using the existing app registration pattern.

Do not restructure the project.

---

# 5. SUPER ADMINISTRATOR ACCESS CONTROL

This feature must be exclusively accessible to the existing SUPER ADMINISTRATOR role.

Requirements:

1. Reuse the existing custom user role and permission system.
2. Never invent a new administrator role.
3. Protect every page, view, API endpoint, AJAX request, and diagnostic action.
4. Enforce permissions on the backend, not just by hiding sidebar links.
5. Unauthorized users must receive an appropriate 403 response.
6. Prevent direct URL access by other roles.
7. Do not expose infrastructure information through public endpoints.
8. Protect all state-changing operations with CSRF protection.
9. Never expose database passwords, SMTP passwords, OAuth tokens, client secrets, or secret keys.
10. Never expose sensitive environment variables in templates, JSON responses, or logs.

Do not weaken existing permissions.

---

# 6. SYSTEM HEALTH CENTER OVERVIEW

Add one new sidebar navigation entry:

System Health Center

Use an appropriate existing icon library and follow the existing CodeAxis design system.

The overview page should contain:

A. Overall System Health

Display:

- Overall health status.
- Number of monitored services.
- Number of healthy services.
- Number of warning services.
- Number of critical services.
- Number of unavailable or unmonitored services.
- Active incident count.
- Last monitoring update timestamp.

Use clear status indicators:

- Healthy.
- Warning.
- Critical.
- Unavailable.
- Unknown.
- Not Configured.

Do not incorrectly display an unmonitored service as healthy.

B. Service Health Cards

Create cards for:

1. PostgreSQL Database.
2. Email System.
3. Local Storage.
4. Media Storage.
5. Backup System.
6. Google Drive.
7. Scheduled Jobs.
8. Background Tasks, if applicable.
9. Application Performance.
10. Security Monitoring.

Each card should display:

- Service name.
- Current status.
- Last checked timestamp.
- Important metrics.
- Relevant warning or error.
- View Details action.

C. Recent System Events

Display recent:

- Health check failures.
- Backup failures.
- Email errors.
- Scheduled job failures.
- Storage warnings.
- Database connectivity problems.
- Resolved incidents.

D. Monitoring Controls

Provide:

- Manual refresh.
- Configurable automatic refresh.
- Last updated timestamp.
- Historical health timeline.
- Export system health report.

The dashboard must use stored health snapshots and must not run every infrastructure check whenever the page loads.

---

# 7. DATABASE HEALTH MONITOR

Monitor the existing PostgreSQL database.

Features:

1. Database connectivity.
2. Database name.
3. PostgreSQL server version.
4. Database size.
5. Active connections.
6. Maximum connections.
7. Connection utilization percentage.
8. Database response time.
9. Database uptime, where safely available.
10. Database connection errors.
11. Long-running query indicators.
12. Last successful health check.

Implementation requirements:

- Use lightweight, read-only queries.
- Use safe database connection handling.
- Apply query timeouts.
- Handle database connection failures gracefully.
- Do not modify existing database settings.
- Do not run expensive queries on every page load.
- Avoid retrieving sensitive query parameters or student data.
- Never expose raw SQL execution controls.

A simple connectivity test should use a lightweight query such as SELECT 1.

If a metric cannot be collected reliably, display Not Available rather than inventing a value.

---

# 8. EMAIL HEALTH MONITOR

Integrate with the existing CodeAxis email configuration.

Features:

1. Email backend status.
2. SMTP host connectivity.
3. SMTP port connectivity.
4. Email configuration status.
5. Total email attempts.
6. Successful delivery count, if confirmed by the provider.
7. Failed email count.
8. Pending email count.
9. Last successful email timestamp.
10. Last failed email timestamp.
11. Email failure history.
12. Email success percentage, only where sufficient data exists.

Important:

Reuse existing email delivery records and infrastructure.

Do not introduce a new email delivery mechanism.

Do not modify the existing email sending process.

Add an optional:

SEND TEST EMAIL

Requirements:

- Super Administrator only.
- Send to a configured administrative email address.
- Reuse the existing email backend.
- Add CSRF protection.
- Add rate limiting or a cooldown.
- Log the test result.
- Never reveal SMTP credentials.

Do not send actual test emails automatically during ordinary health checks.

---

# 9. STORAGE HEALTH MONITOR

Monitor:

1. Server disk capacity.
2. Used disk space.
3. Available disk space.
4. Storage utilization percentage.
5. Media storage.
6. Document storage.
7. Certificate storage.
8. Local backup storage.
9. Application log storage.

Display:

- Total capacity.
- Used capacity.
- Free capacity.
- Usage percentage.
- Category breakdown, where reliably available.

Configurable threshold defaults:

- Below 70%: Healthy.
- 70–84%: Warning.
- 85–94%: Critical.
- 95% or above: Emergency.

Use safe and efficient filesystem operations.

Do not recursively scan every media file on every request.

Do not delete files or clean storage automatically.

Do not expose file contents or private document paths.

Clearly distinguish filesystem disk usage from logical media usage.

---

# 10. BACKUP HEALTH MONITOR

This is a very important integration.

Reuse the existing CodeAxis backup implementation.

Integrate with:

- Existing local backup mechanism.
- Existing Google Drive backup mechanism.
- Existing backup history and records.
- Existing backup configurations.

Monitor:

1. Last successful backup.
2. Last failed backup.
3. Backup file name.
4. Backup size.
5. Backup creation timestamp.
6. Backup duration, if recorded.
7. Local backup destination.
8. Google Drive backup destination.
9. Backup synchronization status.
10. Backup age.
11. Missing backup detection.
12. Incomplete backup detection.
13. Backup history.
14. Backup retention information.

Add backup integrity monitoring:

- Verify that the expected backup file exists.
- Verify file readability.
- Verify SHA-256 checksum where possible.
- Compare stored checksum with actual checksum.
- Detect missing or corrupted files.
- Display the last verification timestamp.

Google Drive:

- Reuse the existing OAuth credentials and token management.
- Check whether authorization is valid.
- Check connectivity using a lightweight operation.
- Reuse existing backup metadata.
- Never display access tokens or client secrets.
- Do not initiate a full backup just to check health.

IMPORTANT:

Do not modify the existing backup generation, deletion, restoration, or Google Drive synchronization workflow.

Do not automatically restore backups.

Do not delete or overwrite backup files.

Do not claim a backup is restorable merely because its file exists or checksum matches.

A restore test must be treated as a separate future feature.

---

# 11. SCHEDULED JOBS MONITOR

Inspect the actual existing scheduling implementation first.

Support only the scheduling mechanisms that are already present in the project.

Potential mechanisms include:

- Linux cron.
- Celery Beat.
- Existing Django management commands.
- Existing custom scheduler.
- Existing scheduled backup tasks.

Do not install a new scheduler.

Monitor:

1. Job name.
2. Job description.
3. Schedule.
4. Last execution time.
5. Last successful execution.
6. Last failed execution.
7. Next expected execution, if determinable.
8. Execution duration.
9. Execution status.
10. Failure reason.
11. Consecutive failures.
12. Missed execution detection.
13. Execution history.

Suggested statuses:

- Success.
- Running.
- Failed.
- Pending.
- Missed.
- Unknown.

IMPORTANT:

Do not invent scheduled jobs.

Do not claim a job is running merely because it is configured.

Integrate monitoring at existing job execution boundaries where safe.

If existing scheduled tasks have no execution tracking, introduce lightweight monitoring hooks only where they can be added without changing task behavior.

Do not modify business logic or task schedules.

---

# 12. APPLICATION PERFORMANCE MONITOR

Provide lightweight application monitoring.

Features:

1. Application availability.
2. Application response time.
3. Request volume, where existing metrics support it.
4. HTTP 4xx error count.
5. HTTP 5xx error count.
6. Slow request indicators.
7. CPU utilization.
8. Memory utilization.
9. Application uptime, where reliably available.
10. Application exception count.

Requirements:

- Avoid expensive request-level database logging.
- Do not introduce heavyweight monitoring infrastructure.
- Do not collect sensitive request payloads.
- Do not store passwords or personal student information.
- Use lightweight aggregated metrics.
- Reuse existing logs where possible.

If reliable metrics are unavailable, clearly indicate this.

Do not add middleware to every request unless absolutely necessary.

Prefer existing monitoring data and periodic lightweight measurements.

---

# 13. BACKGROUND TASK MONITOR

Only activate this module if the existing project uses a background task or queue mechanism.

Monitor:

- Pending tasks.
- Running tasks.
- Successful tasks.
- Failed tasks.
- Retry counts.
- Task duration.
- Queue backlog.
- Stuck tasks.

If no background queue exists, show:

Not Configured / Not Applicable.

Do not install Redis, Celery, or another queue system just for this feature.

---

# 14. SECURITY AND SYSTEM EVENTS MONITOR

Integrate with the existing Reports & Audit Manager.

Display relevant system events:

- Repeated failed authentication attempts.
- Critical permission errors.
- Application exceptions.
- Backup configuration changes.
- Email configuration changes.
- Google Drive authorization failures.
- Critical infrastructure failures.

Requirements:

- Reuse existing audit records where appropriate.
- Do not duplicate the existing audit system.
- Do not expose sensitive information.
- Do not create unnecessary logging for every request.
- Apply appropriate data retention.

---

# 15. SYSTEM ALERTS AND INCIDENT MANAGEMENT

Create a centralized alert system.

Alert severities:

- Informational.
- Warning.
- Critical.
- Emergency.

Alert lifecycle:

Detected → Active → Acknowledged → Resolved.

Each alert should contain:

- Unique incident ID.
- Service name.
- Alert title.
- Description.
- Severity.
- Detection timestamp.
- Last occurrence timestamp.
- Acknowledged by.
- Resolution timestamp.
- Resolution details.
- Current status.

Implement:

1. Automatic alert creation.
2. Duplicate alert prevention.
3. Alert grouping.
4. Alert acknowledgement.
5. Alert resolution.
6. Alert history.
7. Active incident filtering.
8. Severity filtering.

Avoid generating a new alert every time the same health check fails.

Use stable alert fingerprints or equivalent deduplication logic.

When an issue is resolved, update the corresponding incident rather than repeatedly generating duplicate incidents.

Optional notifications:

- Existing CodeAxis notification system.
- Existing administrative email system.

Do not send repeated emails for the same incident.

Support configurable notification thresholds and cooldowns.

---

# 16. SYSTEM HEALTH DIAGNOSTICS

Create a safe diagnostics page.

Provide these diagnostic actions:

1. Test Database Connection.
2. Test Email Connection.
3. Test Google Drive Connection.
4. Check Storage Capacity.
5. Verify Latest Backup.
6. Check Scheduled Job Status.
7. Run Application Diagnostics.
8. Export Health Report.

All diagnostic actions must:

- Require Super Administrator permission.
- Be protected against CSRF.
- Use safe read-only operations wherever possible.
- Have appropriate timeouts.
- Handle failures without crashing the dashboard.
- Record diagnostic execution history.
- Return understandable results.

Do not implement destructive operations such as:

- Database reset.
- Database repair or modification.
- Backup deletion.
- Automatic restore.
- Storage cleanup.
- Queue purging.
- Service restart.
- Arbitrary shell command execution.
- Arbitrary SQL execution.

These are explicitly outside the scope of this implementation.

---

# 17. DATA MODELS

Design a minimal and efficient database schema.

Suggested models:

A. HealthCheckResult

Fields:

- service_name
- status
- message
- metrics (JSONField)
- checked_at
- duration_ms

B. SystemHealthSnapshot

Fields:

- overall_status
- healthy_services
- warning_services
- critical_services
- unavailable_services
- metrics (JSONField)
- created_at

C. SystemAlert

Fields:

- fingerprint
- service_name
- title
- description
- severity
- status
- first_detected_at
- last_detected_at
- acknowledged_by
- acknowledged_at
- resolved_at
- resolution_details

D. ScheduledJobExecution

Fields:

- job_name
- execution_status
- started_at
- finished_at
- duration_ms
- error_summary
- execution_reference

E. HealthCheckConfiguration

Fields:

- service_name
- enabled
- check_interval
- warning_thresholds
- critical_thresholds
- notification_enabled
- updated_at

F. DiagnosticExecution

Fields:

- diagnostic_name
- initiated_by
- status
- started_at
- completed_at
- result_summary

Adjust fields and models to avoid duplicating existing records or existing monitoring information.

Use appropriate database indexes.

Use timezone-aware timestamps.

Use safe JSON serialization.

Avoid storing sensitive credentials or excessive metric data.

---

# 18. PERFORMANCE OPTIMIZATION — EXTREMELY IMPORTANT

The new module must not slow down the existing CodeAxis application.

Implement these requirements:

1. Dashboard pages must primarily read stored health snapshots.
2. Never run all health checks synchronously during page rendering.
3. Use lightweight monitoring operations.
4. Use the existing scheduler or background infrastructure where available.
5. Do not introduce a new scheduler.
6. Do not create database queries for every dashboard card.
7. Avoid N+1 query problems.
8. Use select_related, prefetch_related, aggregation, and indexes appropriately.
9. Cache expensive calculations.
10. Limit the number of historical records loaded.
11. Paginate execution and alert history.
12. Use database transaction boundaries carefully.
13. Handle monitor timeouts.
14. Prevent concurrent duplicate health checks.
15. Do not run multiple expensive backup integrity checks simultaneously.
16. Do not calculate checksums for large backup files on every page load.
17. Do not perform recursive storage scans on every refresh.
18. Do not run external API calls during template rendering.
19. Do not add unnecessary JavaScript polling.
20. Ensure monitoring failures never interrupt existing business operations.

Suggested initial monitoring intervals:

- Database: 60 seconds.
- Email connectivity: 5 minutes.
- Storage: 5 minutes.
- Google Drive: 5–15 minutes.
- Backup metadata: 5 minutes.
- Backup integrity: After backup completion or an explicitly scheduled verification.
- Scheduled jobs: 1–5 minutes.
- Performance snapshots: 1 minute.

Make intervals configurable.

Use sensible defaults and avoid overlapping execution.

Automatic dashboard refresh should default to 60 seconds and be configurable or disableable.

If no existing background scheduler is available, implement manual/on-demand checks and clearly display monitoring as not automatically scheduled. Do not create an always-running process or an additional scheduler just for this module.

---

# 19. PROFESSIONAL UI/UX REQUIREMENTS

Follow the existing CodeAxis visual design.

The interface must be:

- Professional.
- Modern.
- Responsive.
- Lightweight.
- Consistent with the existing Super Administrator dashboard.
- Easy to understand.
- Suitable for desktop, tablet, and mobile.

Use:

- Clean dashboard cards.
- Status indicators.
- Progress bars.
- Simple charts.
- Responsive tables.
- Filterable history.
- Clear empty states.
- Loading indicators.
- Helpful error messages.
- Confirmation dialogs for applicable actions.

Avoid:

- Excessive animations.
- Unnecessary graphical effects.
- Heavy JavaScript libraries.
- Duplicate CSS frameworks.
- Large dependencies.
- Excessive API polling.
- Unnecessary nested navigation.

Every button must perform its advertised action.

Every chart must use real stored monitoring data.

Never display fake metrics or hardcoded healthy statuses.

Use skeleton/loading states only where appropriate.

---

# 20. REPORT EXPORT

Implement a lightweight health report export.

Support:

- CSV.
- PDF, if an appropriate existing PDF generation dependency is available.

Report contents:

1. Overall health status.
2. Service health summary.
3. Database health.
4. Email health.
5. Storage utilization.
6. Backup history.
7. Scheduled job execution history.
8. Active alerts.
9. Resolved incidents.
10. Report generation timestamp.

Use existing export conventions and dependencies where possible.

Do not introduce a large dependency unnecessarily.

Only authorized Super Administrators can download reports.

---

# 21. TESTING REQUIREMENTS

This project already has an extensive test suite.

You must add comprehensive tests for the new application.

Test at least:

A. Access control

- Super Administrator can access the module.
- Other administrator roles cannot access it.
- Student cannot access it.
- Ambassador cannot access it.
- Anonymous users cannot access it.
- Direct API endpoints are protected.
- Diagnostic actions are protected.

B. Database monitoring

- Successful database connection.
- Failed database connection.
- Timeout handling.
- Missing metric handling.

C. Email monitoring

- Valid configuration.
- Invalid configuration.
- SMTP connection failure.
- Test email success/failure.
- Cooldown and permission enforcement.

D. Storage monitoring

- Normal storage.
- Warning threshold.
- Critical threshold.
- Emergency threshold.
- Missing storage path.

E. Backup monitoring

- Successful backup.
- Failed backup.
- Missing backup.
- Invalid checksum.
- Google Drive authorization failure.
- Unconfigured Google Drive.

F. Scheduled jobs

- Successful execution.
- Failed execution.
- Missed execution.
- Unknown status.
- Duplicate execution prevention.

G. Alerts

- Alert creation.
- Duplicate prevention.
- Acknowledgement.
- Resolution.
- Repeated failure handling.

H. Performance

- Cached dashboard response.
- No synchronous expensive checks.
- No N+1 query problems.
- Pagination.
- Monitoring failure isolation.

I. Regression

- Existing functionality remains operational.
- Existing permissions remain unchanged.
- Existing backup workflow remains operational.
- Existing email delivery remains operational.
- Existing authentication remains operational.

Use mocks for external services and avoid making actual emails, Google Drive API requests, or real backup operations during ordinary automated tests.

Do not modify existing tests merely to make them pass.

---

# 22. MIGRATIONS AND DATABASE SAFETY

Create migrations only for the new system_health application.

Before applying migrations:

- Inspect migration dependencies.
- Check for naming conflicts.
- Check compatibility with the existing custom User model.
- Check that existing records are unaffected.

Never drop, rename, or alter existing tables or columns.

Do not run destructive migration commands.

Do not reset the database.

Do not delete existing migration files.

---

# 23. IMPLEMENTATION WORKFLOW

Follow this exact workflow:

PHASE 1 — PROJECT AUDIT

Inspect the repository and identify all relevant existing infrastructure.

PHASE 2 — ARCHITECTURE

Design the independent application and integration points.

PHASE 3 — BACKEND

Implement models, permissions, services, health aggregation, caching, and safe monitoring operations.

PHASE 4 — FRONTEND

Implement the System Health Center overview and individual monitoring pages.

PHASE 5 — INTEGRATION

Add the Super Administrator sidebar entry and integrate existing infrastructure read-only wherever possible.

PHASE 6 — ALERTS

Implement alert lifecycle and incident history.

PHASE 7 — DIAGNOSTICS

Implement safe diagnostic operations and report export.

PHASE 8 — TESTING

Run new tests and the complete existing test suite.

PHASE 9 — QUALITY CHECKS

Run:

python manage.py check

python manage.py makemigrations --check --dry-run

python manage.py test

If the repository has additional linting, formatting, or frontend test commands, use the existing project conventions.

PHASE 10 — FINAL REVIEW

Inspect the final Git diff.

Confirm:

- No unrelated files were changed.
- No existing business logic was modified.
- No secrets were exposed.
- No destructive operations were introduced.
- No unnecessary dependencies were added.
- No new scheduler was introduced.
- All new routes are protected.
- All new templates load correctly.
- All tests pass.

Do not claim success if a test or check failed.

---

# 24. GIT SAFETY

Before implementation:

1. Inspect git status.
2. Identify existing uncommitted changes.
3. Never discard user changes.
4. Never run git reset --hard.
5. Never run git clean.
6. Never overwrite existing user work.
7. Do not automatically commit or push.

Keep all new work isolated and reviewable.

---

# 25. FINAL ACCEPTANCE CRITERIA

The feature is considered complete only when:

1. A new System Health Center appears in the Super Administrator sidebar.
2. Only the existing SUPER ADMINISTRATOR role can access it.
3. Database monitoring works.
4. Email monitoring works.
5. Storage monitoring works.
6. Existing backup monitoring integration works.
7. Google Drive connectivity can be monitored when configured.
8. Scheduled jobs are monitored using the existing scheduler.
9. Background tasks are monitored only if applicable.
10. Alerts and incidents work.
11. Safe diagnostics work.
12. Historical health information is available.
13. Health report export works.
14. The dashboard uses cached or persisted results.
15. No expensive monitoring operations run on every page load.
16. Existing CodeAxis functionality remains unchanged.
17. Existing database records remain intact.
18. Existing tests pass.
19. New tests pass.
20. No critical security issue is introduced.

---

# 26. FINAL IMPLEMENTATION REPORT

After completing the work, provide a detailed report containing:

1. New files created.
2. Existing files modified.
3. New Django application structure.
4. New database models.
5. Migration files created.
6. Monitoring modules implemented.
7. Existing infrastructure integrations reused.
8. Monitoring intervals.
9. Permission implementation.
10. New URLs.
11. New sidebar integration.
12. Tests executed.
13. Total tests passed and failed.
14. Any known limitations.
15. Any manual setup required.
16. Exact commands needed to apply migrations and run the feature.

Clearly distinguish between:

- Fully implemented.
- Partially implemented.
- Not applicable.
- Requires manual configuration.

Never mark an incomplete integration as completed.

---

# FINAL NON-NEGOTIABLE INSTRUCTION

Build this as a clean, independent, additive System Health Center for CodeAxis.

Preserve the existing application architecture, existing database records, existing business workflows, existing permissions, and existing UI behavior.

Prioritize reliability, security, minimal resource consumption, maintainability, and backward compatibility over adding unnecessary features.

Do not overengineer.

Do not introduce unnecessary infrastructure.

Do not sacrifice existing functionality for the new feature.

First understand the existing project, then implement the feature using the safest possible integration points.

Work through all phases, execute the tests, inspect the final changes, and provide the complete implementation report.

**The existing CodeAxis application must continue functioning exactly as it did before this feature was introduced.**
