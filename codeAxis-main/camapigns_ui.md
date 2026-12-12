# CodeAxis – Campaign Pricing UI Enhancement (Frontend Only)

## Objective

Improve the visual presentation of campaign pricing on the existing `/campaigns/` page so students can easily identify original prices, discounted prices, and savings.

This is strictly a **frontend UI/UX enhancement**. The existing backend, database, business logic, and application functionality must remain completely untouched.

## 1. Expected Pricing UI

For example, if a campaign has:

- Original price: ₹600
- Current offer price: ₹499

Display the pricing as:

- **₹499** – Large, prominent current price.
- ~~₹600~~ – Smaller grey strikethrough original price.
- **17% OFF** – Attractive discount badge.
- **Save ₹101** – Clearly visible savings indicator.

Make the pricing section visually attractive, professional, and consistent with CodeAxis branding.

## 2. Strict Backend Protection

**DO NOT MODIFY ANY BACKEND FUNCTIONALITY.**

The following must remain completely unchanged:

- Django models and model fields.
- Database schema and existing database records.
- Database migrations.
- Views and business logic.
- Forms and serializers.
- URLs and routing.
- Registration and enrollment workflows.
- Payment processing and payment calculations.
- Authentication and authorization.
- Admin functionality.
- Existing campaign creation, editing, publishing, and management.
- Existing APIs and their response structures.

Do not add new models, fields, database tables, or migrations.

Do not change existing pricing calculations or registration validation.

## 3. Frontend Implementation

1. Inspect the existing campaign templates, CSS, JavaScript, and available campaign data.
2. Reuse the existing original and current price values wherever available.
3. Calculate discount percentage and savings only for frontend display, using the existing price values.
4. Display the discounted price prominently.
5. Display the original price with a strikethrough.
6. Add a visually attractive discount badge.
7. Display the actual savings amount.
8. Hide discount elements when no genuine discount exists.
9. Add subtle hover animations and transitions.
10. Ensure the layout works properly on desktop, tablet, and mobile.
11. Maintain existing CodeAxis colors, typography, navbar, footer, and design system.
12. Improve spacing, alignment, typography, and pricing hierarchy.

## 4. Functional Preservation

All existing functionality must continue working exactly as before.

- Keep existing Register Now buttons.
- Preserve their current URLs and navigation behavior.
- Preserve campaign detail page navigation.
- Preserve existing campaign filters and search functionality, if present.
- Do not change how campaign data is retrieved.
- Do not change how registration or payment amounts are determined.
- Do not introduce frontend values into backend payment processing.

The UI must display existing backend-provided values without changing their source or meaning.

## 5. Files and Code Restrictions

- Modify only the frontend files necessary for the campaign pricing presentation.
- Prefer existing campaign templates and stylesheets.
- Avoid unnecessary JavaScript.
- Do not introduce new dependencies or packages.
- Do not refactor unrelated code.
- Do not modify shared components unless absolutely necessary for this specific UI enhancement.
- Do not overwrite existing styles or break other pages.

## 6. Testing and Verification

After implementation:

1. Verify the `/campaigns/` page.
2. Verify discounted and non-discounted campaigns.
3. Verify responsive layouts.
4. Verify existing registration buttons and navigation.
5. Verify campaign detail pages remain functional.
6. Confirm that no backend files, migrations, models, database records, or business logic were modified.

## 7. Final Report

Provide:

- List of modified frontend files.
- Description of UI improvements.
- Confirmation that backend functionality was untouched.
- Confirmation that no database changes or migrations were made.
- Testing results.

## MOST IMPORTANT INSTRUCTION

This task is ONLY about improving the visual pricing presentation of existing campaigns.

**Do not change, modify, refactor, optimize, replace, or interfere with any existing backend functionality, database data, registration workflow, payment logic, or business rules.**

Use the existing campaign data and existing application architecture. Make the smallest possible frontend-only changes while delivering a polished, professional CodeAxis campaign pricing experience.
