# Feature Implementation: CodeAxis Team Greetings & Announcements Management Module

## 1. Project Context

I want to introduce a professional, reusable **Team Greetings & Announcements Management Module** in my existing CodeAxis Django application.

This module must be accessible through the existing Super Administrator panel and should allow the Super Administrator to create, manage, schedule, publish, and distribute personalized or organization-wide greetings and announcements to registered CodeAxis authorities.

This is NOT just a festival greeting feature.

It must function as a centralized internal communication system supporting:

- Festival and holiday greetings.
- Birthday wishes.
- Work anniversary celebrations.
- Organizational announcements.
- Team achievements.
- Special recognition.
- Welcome messages.
- Important organizational updates.
- Custom occasions and future communication categories.

**Most importantly, do not hard-code occasion types.** The Super Administrator must be able to enter a custom occasion/category while creating an announcement.

## 2. Mandatory Pre-Implementation Analysis

Before writing or modifying any code:

1. Analyze the complete existing Django project architecture.
2. Identify the existing custom User model and authority/role management system.
3. Identify all currently registered authority roles and their active/inactive status.
4. Inspect the existing Super Administrator dashboard, navigation, permissions, templates, views, forms, models, and frontend styling.
5. Inspect existing notification, announcement, popup, media upload, and audit logging functionality, if present.
6. Reuse existing infrastructure wherever possible.
7. Identify potential conflicts with existing applications and database relationships.

Prepare a short implementation plan before making changes.

Do not create duplicate functionality if an existing reusable component is available.

## 3. Super Administrator Management Panel

Add a dedicated section to the existing Super Administrator dashboard:

**Suggested navigation name:**
Team Greetings & Announcements

Suggested URL:
`/super-administrator/team-announcements/`

The Super Administrator must be able to:

- Create a new greeting or announcement.
- View all previously created announcements.
- Edit existing announcements.
- Delete announcements with confirmation.
- Save announcements as drafts.
- Schedule announcements for future publication.
- Publish announcements immediately.
- View active, scheduled, expired, and draft announcements.
- Preview announcements before publishing.
- View recipient targeting information.
- View publication and expiry information.
- View relevant audit history.

Create a professional, responsive management interface consistent with the existing CodeAxis design system.

## 4. Flexible Occasion and Category Management

Do not use a hard-coded Python choices list or fixed database choices for occasions.

The Super Administrator should be able to enter any occasion name manually.

Examples of suggested occasions:

- Birthday
- Work Anniversary
- New Year
- Diwali
- Holi
- Christmas
- Eid
- Janmashtami
- Makar Sankranti
- Navratri
- Dussehra
- Independence Day
- Republic Day
- Team Celebration
- Team Achievement
- CodeAxis Anniversary
- Special Recognition
- Welcome Message
- Organizational Announcement
- Custom Occasion

These are examples, not a restricted list.

Allow the Super Administrator to enter completely new occasions without requiring a developer to modify the source code or database schema.

Consider providing reusable category suggestions with the ability to enter custom values.

## 5. Announcement and Greeting Creation Form

Provide the following fields:

### Required fields

- Announcement title.
- Message/content.
- Occasion/category.
- Recipient targeting.
- Publication start date and time.
- Expiry date and time.

### Optional fields

- Celebration/banner image.
- Short description or subtitle.
- Call-to-action text.
- Call-to-action URL.
- Display priority.
- Display style.
- Internal administrative notes.

The message field should support appropriate multiline formatting and safe rendering.

Validate all inputs on the server side, not just through JavaScript.

## 6. Advanced Image Upload and Security

Allow the Super Administrator to upload custom celebration banners, greeting images, and announcement graphics.

Supported formats ONLY:

- JPG
- JPEG
- PNG
- WEBP

Maximum upload size: 5 MB.

Implement the following security requirements:

1. Validate file extensions.
2. Validate actual file content/MIME type rather than trusting the filename.
3. Verify that uploaded files are valid images.
4. Reject unsupported formats and malformed files.
5. Enforce the 5 MB maximum on the server.
6. Rename uploaded files using UUID-generated filenames.
7. Never trust or directly retain the original uploaded filename.
8. Prevent path traversal and unsafe file access.
9. Store uploads using an organized media directory.
10. Follow the existing project's media storage configuration.

Suggested media directory:

`media/team_announcements/`

### Image preview

Before publishing, the Super Administrator must be able to:

- Preview the uploaded image.
- Replace the image.
- Remove the image.
- See the selected image in the announcement preview.

### Responsive banner recommendations

Recommend the following aspect ratios in the upload interface:

- 16:9 for standard announcement banners.
- 3:1 for wide dashboard banners.

Do not force users to upload an exact resolution or aspect ratio.

Use responsive image rendering with suitable object-fit behavior, automatic resizing, and cropping where appropriate.

Preserve the original image sufficiently for the intended display.

## 7. Advanced Recipient Targeting

This is a critical requirement.

The Super Administrator must be able to select recipients through three targeting modes.

### A. All Authorities

Send the announcement to all eligible registered authorities.

### B. Specific Roles

Allow the Super Administrator to select one or multiple authority roles.

Important:

- Fetch available authority roles dynamically from the latest existing role-management system.
- Never maintain a separate hard-coded role list.
- Include newly created roles automatically.
- Exclude unauthorized or inactive accounts according to existing project policies.

### C. Individual Authorities

Allow the Super Administrator to search and select individual registered authorities.

Provide:

- Search by name.
- Search by email.
- Role information.
- Active/inactive status.
- Individual selection.
- Multiple individual selection.

Support combinations of role-based and individual targeting where practical, without generating duplicate recipients.

Do not assume that the existing authority list will remain unchanged.

Fetch the latest eligible authority records from the database when creating or updating an announcement.

Define clearly whether a user's eligibility is evaluated at publication time or announcement creation time. Prefer resolving recipients at publication time so newly eligible authorities are included.

## 8. Publication Scheduling and Lifecycle

Implement the following lifecycle:

- DRAFT
- SCHEDULED
- ACTIVE
- EXPIRED

Expected behavior:

**Draft:**

- Visible only to authorized administrators.
- Not visible to recipients.

**Scheduled:**

- Automatically becomes active when the configured start date/time arrives.
- Must not be visible before its scheduled start time.

**Active:**

- Visible to the selected recipients.
- Must automatically stop appearing after the expiry date/time.

**Expired:**

- No longer appears in the active announcement area.
- Remains available in the administrative history.

Important:

- Use timezone-aware Django datetime handling.
- Respect the project's configured timezone.
- Validate that expiry is later than publication start.
- Do not rely exclusively on a browser timer for publication and expiry.
- Use reliable server-side status evaluation and background scheduling infrastructure only if appropriate for the existing project.

## 9. Dashboard Display System

Announcements must appear inside the existing authority dashboards.

Support three display styles:

### A. Dashboard Popup

Useful for important announcements and celebrations.

Requirements:

- Display when appropriate after dashboard initialization.
- Provide a clear close/dismiss option.
- Avoid showing the same dismissed announcement repeatedly.
- Do not interrupt the user's normal dashboard workflow.

### B. Dashboard Card

Display announcements as cards in a suitable dashboard section.

### C. Dashboard Banner

Display visually attractive announcement banners.

Requirements:

- Responsive across desktop, tablet, and mobile.
- Support both 16:9 and 3:1 images.
- Display title and relevant message.
- Respect start and expiry dates.
- Respect recipient targeting.
- Avoid layout shifts where practical.

Allow the Super Administrator to select the preferred display style during announcement creation.

## 10. User Dismissal and Visibility

Recipients should be able to dismiss an announcement or greeting.

Implement a suitable database relationship to track individual dismissal.

Requirements:

- Dismissal should be specific to the individual recipient and announcement.
- One user's dismissal must not affect other recipients.
- A dismissed popup should not repeatedly reappear.
- Dismissal should not delete the original announcement.
- Important announcements may optionally be configured as non-dismissible.
- Expired announcements should automatically disappear from recipient dashboards.

Use proper authentication and authorization checks.

## 11. Audit Logging

Every important administrative action must be recorded.

Maintain audit logs for:

- Announcement creation.
- Announcement modification.
- Scheduling.
- Publication/activation.
- Deletion.
- Relevant status changes.

Each audit entry should record:

- Performing Super Administrator.
- Announcement reference.
- Action performed.
- Timestamp.
- Previous values where applicable.
- Updated values where applicable.

Use the existing CodeAxis audit logging infrastructure if available.

Do not create a duplicate audit system unnecessarily.

Audit logs should be accessible only to appropriately authorized administrative users.

## 12. Dashboard Performance and Progressive Loading

Performance is a major requirement.

Do not make the existing dashboard wait for all widgets, images, announcements, or other non-critical components.

Target behavior:

- The existing dashboard shell should remain visible roughly within 1 second when infrastructure and network conditions permit.
- Non-critical content should progressively appear afterward.
- Announcement data should load asynchronously where appropriate.
- Do not block dashboard rendering while retrieving announcement images.
- Avoid downloading a 3–5 MB celebration image before displaying the dashboard.
- Do not preload every announcement image.
- Use lazy loading for non-critical images.
- Generate or serve optimized thumbnails for dashboard previews.
- Use appropriately sized responsive images.
- Load full-resolution images only when genuinely required.
- Avoid unnecessary database queries and N+1 query problems.
- Use pagination in the administrative announcement history.
- Avoid introducing unnecessary dependencies or expensive background operations.

The existing dashboard must remain usable even if the announcement service or image loading fails.

Do not promise a guaranteed one-second load time; optimize toward this target under normal infrastructure and network conditions.

## 13. Suggested Database Architecture

Analyze the existing database and choose the best architecture.

Potential models:

### TeamAnnouncement

Suggested fields:

- id
- title
- message
- occasion/category
- image
- display_style
- targeting_mode
- start_at
- expires_at
- status
- priority
- is_dismissible
- created_by
- created_at
- updated_at

### AnnouncementRecipient

Suggested fields:

- id
- announcement
- user
- dismissed_at
- first_seen_at
- created_at

### AnnouncementAuditLog

Suggested fields:

- id
- announcement reference
- performed_by
- action
- previous_data
- updated_data
- created_at

These are architectural suggestions, not mandatory model names.

Use suitable database relationships, indexes, uniqueness constraints, and transaction handling.

For role targeting, use the existing role model or authority-role system rather than creating duplicate role definitions.

Ensure that deleting an announcement does not accidentally delete user accounts or unrelated records.

Preserve the appropriate audit history even when an announcement is deleted, using a suitable deletion strategy.

## 14. Strict Permission Requirements

Only the existing `SUPER_ADMINISTRATOR` role may:

- Create announcements.
- Edit announcements.
- Delete announcements.
- Schedule announcements.
- Publish announcements.
- Manage targeting configurations.

Other authority roles must never gain administrative access through direct URL access, modified requests, or frontend manipulation.

Enforce permissions in:

- Views.
- Forms.
- APIs, if introduced.
- Service-layer operations.
- Relevant administrative actions.

Recipients may only view and dismiss announcements assigned to them.

Never rely exclusively on hiding buttons or navigation links.

## 15. UI/UX Requirements

Use the existing CodeAxis visual identity.

The module should look professional and consistent with the existing administration panel.

Suggested management dashboard statistics:

- Total announcements.
- Draft announcements.
- Scheduled announcements.
- Currently active announcements.
- Expired announcements.

Suggested interface sections:

1. Overview.
2. Create Announcement.
3. Manage Announcements.
4. Scheduled Announcements.
5. Active Announcements.
6. Expired/Archived Announcements.
7. Audit History.

The create/edit form should have clear sections for:

- Content.
- Occasion.
- Image.
- Recipients.
- Scheduling.
- Display settings.
- Preview.

Provide appropriate success/error messages, confirmation dialogs, empty states, loading states, and responsive behavior.

Do not unnecessarily redesign the existing Super Administrator dashboard.

## 16. Testing Requirements

Write comprehensive tests covering:

### Permissions

- Super Administrator can create, update, schedule, publish, and delete.
- Other authorities cannot perform administrative actions.
- Direct unauthorized URL access is rejected.

### Recipients

- All-authority targeting.
- Role-specific targeting.
- Individual targeting.
- Multiple role selection.
- Multiple individual selection.
- Newly created roles are discovered dynamically.
- Newly eligible authorities are included according to the publication-time policy.
- Duplicate recipients are prevented.

### Images

- JPG accepted.
- JPEG accepted.
- PNG accepted.
- WEBP accepted.
- Files above 5 MB rejected.
- Invalid MIME/content rejected.
- Malformed image rejected.
- UUID filename generation verified.
- Original filename is not trusted.

### Scheduling

- Draft remains unpublished.
- Scheduled announcement activates at the correct time.
- Expired announcement disappears.
- Invalid date ranges are rejected.
- Timezone handling is correct.

### Dashboard

- Only assigned authorities can see announcements.
- Dismissal works independently for each user.
- Dismissed popups do not repeatedly appear.
- Expired announcements are hidden.
- Existing dashboard functionality remains intact.

### Audit

- Creation is logged.
- Modification is logged.
- Scheduling is logged.
- Deletion is logged.
- Actor and timestamp are recorded.

## 17. Non-Negotiable Existing Project Protection

This is an enhancement to the existing CodeAxis application, NOT a replacement or redesign.

STRICTLY DO NOT:

- Remove existing features.
- Modify existing business workflows unnecessarily.
- Change existing authority roles.
- Change existing login or authentication behavior.
- Change existing permissions for unrelated modules.
- Break existing dashboard components.
- Modify existing student registration or enrollment processes.
- Change payment or certificate functionality.
- Replace the current notification infrastructure without justification.
- Rename existing URLs or models unnecessarily.
- Introduce migrations that destroy existing data.
- Change the existing UI globally.
- Introduce unrelated dependencies.

Reuse existing components, utilities, permissions, and audit infrastructure wherever possible.

All new functionality must be isolated, maintainable, and backward-compatible.

## 18. Implementation and Delivery Process

Follow this order:

Phase 1: Analyze existing architecture and prepare an implementation plan.

Phase 2: Implement database models, relationships, indexes, and safe migrations.

Phase 3: Implement secure image upload and validation.

Phase 4: Implement Super Administrator permissions and management views.

Phase 5: Implement dynamic recipient targeting.

Phase 6: Implement draft, scheduling, activation, and expiry logic.

Phase 7: Implement recipient dashboard cards, banners, and popups.

Phase 8: Implement dismissal tracking and audit logging.

Phase 9: Implement responsive image optimization and progressive loading.

Phase 10: Add and execute comprehensive automated tests.

Phase 11: Review existing functionality for regressions.

Phase 12: Provide a final implementation report.

## 19. Final Acceptance Criteria

The implementation will be considered successful only when:

1. Super Administrator can create, edit, and delete greetings and announcements.
2. Custom occasions can be entered without code changes.
3. Images can be securely uploaded and previewed before publishing.
4. Only JPG, JPEG, PNG, and WEBP images up to 5 MB are accepted.
5. UUID filenames are used.
6. All-authority, role-specific, and individual targeting work correctly.
7. The latest authority roles and eligible users are fetched dynamically.
8. Start and expiry scheduling work correctly.
9. Draft, Scheduled, Active, and Expired states work correctly.
10. Popup, card, and banner displays work correctly.
11. Recipients can independently dismiss announcements.
12. All required administrative actions are audited.
13. Dashboard performance is not negatively affected by this feature.
14. Large images are not unnecessarily downloaded during initial dashboard rendering.
15. Existing CodeAxis features and workflows remain unaffected.
16. All relevant existing and new automated tests pass.

## 20. Final Developer Instructions

Work directly within the existing CodeAxis codebase.

Do not produce a standalone demo or an isolated mockup.

Do not assume model names, app names, URL structures, or role implementations without inspecting the project.

Before implementation, identify the exact existing files that need modification and the new files that need creation.

Implement the complete feature in a modular and production-conscious manner.

After implementation, provide:

- Summary of implemented functionality.
- New files created.
- Existing files modified.
- Database migrations created and their purpose.
- New URLs and navigation locations.
- Security measures implemented.
- Automated tests executed and results.
- Any remaining limitations or configuration requirements.

**Most important:** Preserve all existing CodeAxis functionality. If a proposed change risks breaking an existing feature, find a compatible alternative instead of modifying or removing that feature.
