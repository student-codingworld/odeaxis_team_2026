# FEATURE REQUEST: IMPLEMENT ANALYTICS & LIVE DASHBOARD INSIDE CODEAXIS REPORTS & AUDIT MANAGER

Act as a Senior Django Backend Developer, Frontend Engineer, Database Architect, and Application Security Engineer.

I want to implement a professional, interactive, enterprise-grade **Analytics & Live Dashboard** exclusively inside the existing **Reports & Audit Manager** section of my CodeAxis software.

The objective is to provide authorized Reports & Audit Managers with a centralized interface to monitor application activity, analyze operational statistics, visualize existing database records, and explore exported CSV datasets.

This must be a strictly additive feature.

---

# 1. CRITICAL IMPLEMENTATION PROTOCOL

My CodeAxis application is an existing software platform with established database structures, authentication, authorization, business workflows, and reporting functionality.

**Production stability, data integrity, and backward compatibility are more important than feature completeness.**

Follow these rules throughout the implementation.

## Strict non-regression requirements

DO NOT:

- Modify, replace, refactor, rename, remove, or break existing functionality.
- Modify existing database models or their fields.
- Create unnecessary database migrations.
- Change existing database schemas or records.
- Modify authentication or authorization systems.
- Change existing user roles, permissions, or role-based redirects.
- Modify existing Reports Manager functionality.
- Modify existing Audit Manager functionality.
- Change existing CSV, Excel, PDF, or other export functionality.
- Modify existing report-generation workflows.
- Modify existing audit logging mechanisms.
- Modify payment, enrollment, certificate, student, examination, ambassador, AI tools, or other application modules.
- Change existing URLs or their behavior.
- Redesign existing dashboards, sidebars, headers, or shared navigation.
- Modify global CSS, JavaScript, middleware, signals, or scheduled tasks unnecessarily.
- Change production settings, environment variables, or database connection configurations.
- Introduce unnecessary third-party dependencies.

## Mandatory implementation rules

1. Prefer new, isolated files over modifications to existing files.
2. Reuse existing services, models, querysets, permissions, and design conventions wherever possible.
3. Use read-only queries for existing business data.
4. Keep all new analytics functionality isolated.
5. Do not duplicate existing business logic.
6. Do not create alternative authentication or authorization mechanisms.
7. Do not expose analytics to unauthorized roles.
8. Do not generate fake statistics or sample production data.
9. Do not compromise security to achieve a requested feature.
10. If a feature requires risky changes to an existing workflow, stop that part and document the limitation.

---

# 2. PHASE 1 — PROJECT INSPECTION (MANDATORY)

Before writing or modifying any code, inspect the existing CodeAxis project.

Pay particular attention to:

- Existing project and application structure.
- Reports Manager implementation.
- Audit Manager implementation.
- Existing report-generation services.
- Existing audit logging models and mechanisms.
- Existing user model and role definitions.
- Existing authorization decorators, mixins, and permission checks.
- Existing URL configurations.
- Existing templates and frontend conventions.
- Existing JavaScript and CSS organization.
- Existing database relationships.
- Existing export implementations.
- Existing charting libraries, if installed.
- Existing testing conventions.

Identify the actual data sources available for analytics.

For example:

- User records.
- Login and logout events, if tracked.
- Audit events.
- Report-generation records.
- Enrollment records.
- Payment records.
- Certificate records.
- Examination records.
- Failed activities and security events, if tracked.

Do not assume that a particular model, field, status, or relationship exists.

Inspect the actual source code before using it.

## Phase 1 deliverable

Before implementing anything, provide:

1. A short architecture assessment.
2. Existing files and components that can be reused.
3. Actual database models and fields suitable for analytics.
4. Existing permission mechanism to be reused.
5. Proposed new files.
6. Existing files that may require minimal modifications.
7. Potential implementation risks.
8. Features that cannot safely be implemented using the existing architecture.

**Do not modify any files during Phase 1.**

After presenting the assessment and implementation plan, proceed with implementation only if the proposed changes can respect all non-regression requirements.

---

# 3. NEW SECTION — ANALYTICS & LIVE DASHBOARD

Add one new navigation item inside the existing Reports & Audit Manager panel.

Navigation label:

**Analytics & Live Dashboard**

Requirements:

- Add it using the existing navigation conventions.
- Keep the existing sidebar and navigation design unchanged.
- Use the existing CodeAxis layout and design system.
- Follow existing authentication and authorization rules.
- Make it accessible only to the currently authorized Reports & Audit Manager roles.
- Do not expose it as an application-wide dashboard.
- Do not modify existing role-based redirects.
- Do not change the behavior of existing navigation items.

Create a separate page using the existing layout and shared components.

Suggested URL:

`/reports-audit/analytics/`

However, inspect the existing URL namespace and routing conventions before selecting the final URL.

Do not overwrite an existing route.

---

# 4. DASHBOARD OVERVIEW — KPI CARDS

Create professional KPI cards showing actual information retrieved from existing database records.

Potential metrics:

1. Total audit events.
2. Total registered users.
3. Active users, if reliably available.
4. Total reports generated.
5. Successful activities, where tracked.
6. Failed activities, where tracked.
7. Pending operations, where applicable.

Requirements:

- Display actual database-derived values.
- Use efficient Django ORM aggregation.
- Avoid loading unnecessary records into application memory.
- Avoid N+1 queries.
- Respect existing authorization boundaries.
- Use appropriate date and status filters.
- Handle empty datasets.
- Display unavailable metrics clearly.

If a metric cannot be calculated from existing records, show:

"Data unavailable"

Never fabricate values.

---

# 5. INTERACTIVE DATA VISUALIZATION

Use Chart.js or an already installed compatible charting library.

Do not introduce a new charting dependency if a suitable library already exists.

Implement the following charts wherever the underlying data is available.

## Audit analytics

- Audit activity over time.
- Create, update, and delete operations.
- Activity distribution by event type.
- User activity distribution.
- Failed activities.
- Security-related events, if tracked.

## Authentication analytics

- Login activity over time.
- Logout activity over time, if tracked.
- Successful login attempts.
- Failed login attempts.
- User authentication trends.

Do not assume logout events exist.

## Report analytics

- Reports generated over time.
- Report category distribution.
- Report-generation status distribution.
- Successful and failed report-generation activities, if tracked.

## Business analytics

Where existing data sources and permissions allow:

- Enrollment statistics.
- Payment statistics.
- Certificate statistics.
- Examination statistics.

These visualizations must only read existing application records.

Do not modify the business logic of the modules providing the data.

## Chart requirements

Each chart must include:

- Meaningful title.
- Proper axis labels.
- Appropriate legends.
- Tooltips.
- Responsive sizing.
- Loading indicator.
- Empty-state message.
- Error handling.
- Correct number formatting.
- Accessible presentation.

Use suitable visualization types:

- Line charts for time-based trends.
- Bar charts for comparisons.
- Doughnut charts for distributions.
- Pie charts where appropriate.

Do not display misleading charts when the underlying dataset is empty or unavailable.

---

# 6. LIVE DATA REFRESH

Implement automatic dashboard refreshing.

Requirements:

- Automatically refresh dashboard information every 30 seconds.
- Provide a manual Refresh button.
- Display the last-updated timestamp.
- Do not reload the entire page.
- Do not refresh the entire browser.
- Prevent overlapping refresh requests.
- Handle slow network responses.
- Handle server errors gracefully.
- Preserve currently selected filters during refresh.
- Avoid unnecessary database queries.
- Refresh only the required analytics information.

Use isolated, read-only analytics endpoints if necessary.

Prefer a lightweight JSON response.

Do not modify existing API contracts or existing report endpoints.

Use appropriate frontend request cancellation or request locking to prevent overlapping requests.

Ensure that periodic refresh stops or is cleaned up appropriately when the page is no longer active.

---

# 7. CSV ANALYTICS EXPLORER

Add a separate subsection inside Analytics & Live Dashboard.

Section name:

**CSV Analytics Explorer**

Purpose:

Allow authorized Reports & Audit Managers to upload previously exported CSV files and independently analyze their contents without importing any information into the CodeAxis business database.

## CSV functionality

The user should be able to:

1. Upload an exported CSV file.
2. Validate the uploaded file.
3. Read and identify column headers.
4. Detect basic data types.
5. Display a data preview.
6. Select columns for visualization.
7. Select chart types.
8. Apply basic filters.
9. Explore the uploaded dataset.
10. Generate charts dynamically.
11. Clear the currently loaded dataset.

## Supported chart types

- Bar chart.
- Line chart.
- Pie chart.
- Doughnut chart.

## CSV preview

Display:

- Column names.
- Detected data types.
- Total row count.
- Total column count.
- A reasonable preview of the records.
- Appropriate pagination or row limits.

Do not render unlimited CSV rows in the browser.

## Dynamic chart generation

Allow the user to select:

- Category or label column.
- Numeric value column, where applicable.
- Chart type.
- Optional grouping or aggregation.

For example:

If a CSV contains:

`Date, User, Activity, Status`

The manager should be able to explore activity counts by date, activity type, or status.

For pie and doughnut charts, use appropriate categorical aggregation.

Do not attempt invalid numeric operations on text columns.

Display useful validation messages if the selected columns cannot generate the requested chart.

## CSV security requirements

This section is extremely important.

- Maximum upload size: 5 MB.
- Validate the `.csv` extension.
- Validate MIME type where practical.
- Validate file encoding.
- Reject malformed CSV files.
- Handle empty files.
- Handle missing headers.
- Handle duplicate headers safely.
- Prevent excessively large row or column counts.
- Never execute uploaded file contents.
- Never evaluate uploaded data as Python, JavaScript, SQL, or executable code.
- Never import CSV records into existing application tables.
- Never modify PostgreSQL records through CSV uploads.
- Do not permanently store uploaded CSV files.
- Prefer in-memory processing.
- If temporary storage is necessary, use a secure temporary-file mechanism and clean up files safely.
- Prevent CSV formula injection in any newly introduced CSV export functionality.
- Do not expose uploaded data to other users or sessions.

If a CSV cannot be processed, display a helpful error message instead of crashing.

## CSV isolation

The CSV Analytics Explorer must operate independently of the live dashboard.

Live analytics:

Reads existing authorized CodeAxis database records.

CSV analytics:

Processes only the currently uploaded dataset.

Never merge CSV-uploaded records into live application analytics.

---

# 8. FILTERS AND DATA EXPLORATION

Provide useful filters for live analytics.

Potential filters:

- Date range.
- Activity type.
- User.
- User role.
- Report category.
- Activity status.

Only implement filters supported by actual existing fields.

Requirements:

- Filters should dynamically update relevant KPI cards.
- Filters should update applicable charts.
- Provide a Clear Filters option.
- Preserve filters during manual refresh.
- Validate date inputs.
- Handle invalid date ranges.
- Use timezone-aware datetime handling consistent with the existing Django project.
- Avoid unnecessary repeated database queries.

## Authorization and privacy

User-level and role-level filtering must respect existing permissions.

Do not expose:

- Passwords.
- Authentication tokens.
- Session identifiers.
- OTP values.
- Secret keys.
- Sensitive personal information.
- Private uploaded documents.
- Payment credentials.
- Any information outside the manager's existing authorization scope.

Show aggregated statistics wherever possible instead of exposing unnecessary individual records.

---

# 9. UI/UX REQUIREMENTS

Create a modern, enterprise-grade analytics interface consistent with CodeAxis branding.

Do not redesign existing Reports & Audit Manager pages.

Use the existing design conventions.

The new page should include:

## Dashboard header

- Analytics & Live Dashboard title.
- Short description.
- Last-updated timestamp.
- Manual Refresh button.
- Auto-refresh status.

## Overview section

- Clean KPI cards.
- Appropriate icons.
- Actual metric values.
- Supporting labels.

## Charts section

- Responsive chart grid.
- Clear chart titles.
- Legends.
- Tooltips.
- Empty states.
- Loading skeletons.

## Filters section

- Date range selectors.
- Activity filters.
- Status filters.
- Clear Filters option.

## CSV Analytics Explorer

- Professional upload area.
- File validation messages.
- Data preview table.
- Column selectors.
- Chart-type selectors.
- Dynamic charts.
- Clear Dataset option.

## Responsive behavior

Ensure compatibility with:

- Desktop.
- Laptop.
- Tablet.
- Mobile.

Use existing CodeAxis colors, typography, spacing, buttons, cards, and responsive conventions.

Do not introduce unrelated design changes.

---

# 10. BACKEND AND DATABASE SAFETY

All live analytics functionality must operate in read-only mode against existing business data.

Requirements:

- Use Django ORM.
- Use aggregation functions where appropriate.
- Use `values()`, `annotate()`, `Count()`, and other suitable ORM operations.
- Use date-based aggregation efficiently.
- Avoid N+1 queries.
- Avoid unnecessary full-table reads.
- Avoid expensive calculations on every 30-second refresh.
- Respect existing database indexes.
- Apply reasonable limits to large datasets.
- Use pagination where individual records must be displayed.
- Avoid unnecessary caching complexity.

Do not:

- Modify existing model managers.
- Modify existing querysets globally.
- Add unnecessary database fields.
- Add new business models.
- Modify existing signals.
- Modify existing middleware.
- Modify existing scheduled tasks.
- Change database connection settings.
- Create unnecessary migrations.

If an isolated analytics helper or service is required, create it separately.

## Database integrity verification

Ensure that dashboard requests do not:

- Insert records into business tables.
- Update existing records.
- Delete existing records.
- Change existing statuses.
- Trigger business workflows.
- Modify audit-log records.

Analytics should only read existing application information.

---

# 11. PERFORMANCE AND RELIABILITY

The dashboard must not create unnecessary load on the CodeAxis application.

Implement:

- Efficient aggregation queries.
- Reasonable date-range defaults.
- Query limits.
- Minimal JSON responses.
- Safe refresh intervals.
- Request overlap prevention.
- Error handling.
- Appropriate empty states.

Do not run an unrestricted full-database aggregation for every chart on every refresh.

Where necessary, reuse results from a single analytics service rather than executing duplicate queries.

Do not introduce Redis, Celery, or other infrastructure solely for this feature unless the existing architecture genuinely requires it.

---

# 12. TESTING AND VERIFICATION

Testing is mandatory.

Do not mark the feature complete without executing relevant tests.

## A. Existing regression tests

Run the existing test suite before and after implementation.

Do not delete, skip, weaken, or rewrite existing tests to make new tests pass.

Compare the results.

## B. New analytics tests

Add tests for:

- Authorized manager access.
- Unauthorized user access.
- Analytics page rendering.
- Analytics JSON endpoints.
- Correct KPI calculations.
- Empty database datasets.
- Date-range filtering.
- Activity-type filtering.
- Report category filtering.
- Aggregation correctness.
- Missing or unavailable data sources.
- Read-only database behavior.
- Refresh endpoint responses.

## C. CSV tests

Test:

- Valid CSV uploads.
- Invalid file extensions.
- Incorrect MIME types.
- Files larger than 5 MB.
- Empty CSV files.
- Malformed CSV files.
- Invalid encoding.
- Missing headers.
- Duplicate headers.
- Numeric and categorical columns.
- Chart generation.
- Invalid column selections.
- Dataset clearing.
- Temporary-file cleanup, if applicable.
- CSV formula-injection protection for any new export functionality.

## D. Frontend tests

Verify:

- Chart rendering.
- Empty states.
- Loading indicators.
- Error notifications.
- Manual refresh.
- Automatic 30-second refresh.
- Request overlap prevention.
- Filter updates.
- CSV preview.
- Dynamic chart selection.
- Responsive layout.

## E. Existing functionality regression checks

Verify that the following remain operational:

- Existing Reports Manager.
- Existing Audit Manager.
- Existing report generation.
- Existing CSV exports.
- Existing Excel exports.
- Existing PDF exports.
- Existing authentication.
- Existing role-based access.
- Existing navigation.
- Existing URLs.
- Existing audit logging.

## F. Final verification

Check for:

- Django system-check errors.
- Template rendering errors.
- Broken URLs.
- JavaScript console errors.
- Missing static assets.
- Permission bypasses.
- Database modifications.
- CSS regressions.
- Unnecessary database queries.

If the full existing test suite cannot run, explicitly state why and list the tests that were actually executed.

Never claim that a test passed unless it was executed successfully.

---

# 13. FILE ORGANIZATION AND CODE QUALITY

Follow the existing CodeAxis project structure.

Prefer isolated files for the new feature.

Possible file organization, subject to existing project conventions:

- New analytics views or isolated endpoint handlers.
- New analytics service/helper module.
- New analytics URL configuration, if appropriate.
- New analytics dashboard template.
- New analytics-specific JavaScript.
- New analytics-specific CSS.
- New analytics tests.

Do not create unnecessary applications or duplicate existing modules.

Keep the code:

- Maintainable.
- Modular.
- Readable.
- Secure.
- Properly documented.
- Consistent with existing coding conventions.

Do not refactor unrelated code.

---

# 14. FINAL IMPLEMENTATION REPORT

After implementation and verification, provide a detailed report containing:

## Implementation summary

1. Features successfully implemented.
2. New files created.
3. Existing files modified.
4. New URLs/endpoints added.
5. Frontend components added.
6. Backend services added.
7. Existing data sources reused.

## Database and security

8. Confirmation that existing database schemas were not changed.
9. Confirmation of whether migrations were required.
10. Confirmation that live analytics uses read-only queries.
11. Confirmation that CSV uploads do not modify business database records.
12. Confirmation of authorization checks.

## Dependencies

13. New dependencies introduced, if any.
14. Existing libraries reused.

## Testing results

15. Existing test suite results before implementation.
16. Existing test suite results after implementation.
17. New analytics test results.
18. CSV validation test results.
19. Regression test results.
20. Any tests that could not be executed and the reasons.

## Limitations

21. Metrics unavailable due to missing existing data sources.
22. Features not implemented because they would require risky existing-system changes.
23. Any remaining technical limitations.

Do not claim complete success if some requested features remain unavailable.

---

# 15. FINAL NON-NEGOTIABLE INSTRUCTIONS

This is a strictly additive implementation request.

My priority is protecting the existing CodeAxis software and its production data.

Do not perform:

- Unrelated improvements.
- Code cleanup.
- Refactoring.
- Redesigns.
- Database restructuring.
- Authentication changes.
- Permission changes.
- Business logic modifications.
- Unrequested dependency upgrades.

Do not replace existing implementations with new alternatives.

Do not modify existing workflows simply to make analytics easier.

If an implementation step risks affecting existing functionality, STOP that step, explain the risk, and continue only with independent features that can be implemented safely.

**The final objective is to add a secure, professional, interactive Analytics & Live Dashboard inside the existing Reports & Audit Manager without compromising any existing CodeAxis functionality.**

Production stability and backward compatibility take absolute priority over feature completeness.
