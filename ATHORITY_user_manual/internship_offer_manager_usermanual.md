# CodeAxis Internship Offer Manager User Manual

## 1. Purpose and role

This guide explains how an **Internship Offer Manager** can maintain the
program catalogue, create and publish internship campaigns, configure batches
and capacity, set prices, manage offers, and check the public pages.

The manager role can manage these commercial and campaign records. It does not
allow the manager to activate students, allocate projects, review submissions,
verify payments, issue certificates, or change system security. Those tasks
belong to other authorized roles.

The screens enforce role permissions on the server. Do not share your account
or password. If a page denies access, confirm that your signed-in account has
the **Internship Offer Manager** role; hiding a menu link does not grant
permission.

## 2. Sign in and find the management screens

1. Open the [CodeAxis sign-in page](http://127.0.0.1:8000/accounts/login/) on a
   local development site. On a deployed site, use the same path on the
   organization's approved site address.
2. Sign in using the username and password issued for your own account.
3. CodeAxis redirects you to the **Internship Offer Manager Dashboard**.
4. Use the dashboard/sidebar:

   | Menu item | What it opens |
   | --- | --- |
   | Manage programs | Program catalogue and program create/edit screens |
   | Branches | Academic branch list and create/edit screens |
   | Manage campaigns | Campaign list and campaign create/edit screens |
   | Offers | Offer list and offer create/edit screens |

The management routes are also available directly:

| Task | Local development path |
| --- | --- |
| Programs | `/programs/manage/` |
| Add a program | `/programs/manage/add/` |
| Branches | `/programs/branches/` |
| Campaigns | `/campaigns/manage/` |
| Add a campaign | `/campaigns/manage/add/` |
| Offers | `/offers/` |
| Add an offer | `/offers/add/` |
| Public program catalogue | `/programs/` |
| Public campaign catalogue | `/campaigns/` |

## 3. How the catalogue and campaigns fit together

Think of the records in this order:

1. A **Branch** classifies the subject area, such as Computer Science or
   Information Technology.
2. A reusable **Program** describes the learning track, such as Python
   Foundations or Data Analytics.
3. A **Campaign** is a time-bounded commercial/public offering, such as a
   summer internship, winter internship, pilot, or bootcamp.
4. A **Batch** connects one campaign to one program and supplies the run dates,
   registration window, seat capacity, and waitlist setting.
5. A **Batch price** sets the original and current base price for that batch.
6. An **Offer** optionally discounts a campaign or a particular batch.

Create a program once and reuse it for future campaigns. Summer/winter
variants, campaign names, dates, prices, and offers are not separate hard-coded
program types; they are configured in campaign, batch, price, and offer
records. There is no separate program **Publish** button: an active program
can be shown in the public catalogue, while a campaign is published using its
own publication action.

## 4. Suggested codes

Codes are operational identifiers, not secrets. Keep them short, unique,
readable, and consistent. Use uppercase letters, digits, and hyphens. These
are **suggestions only**; check the existing list before using one. Program,
branch, campaign, batch, and offer codes must each be unique in their own
record type. The program and campaign forms normalize their codes to uppercase.

### Program code suggestions

Suggested pattern: `<SUBJECT>-<TRACK>` (at most 30 characters).

| Program name (example) | Suggested program code | Branch code example | Notes |
| --- | --- | --- | --- |
| Python Foundations | `PY-FOUND` | `CSE` | Introductory Python track |
| Full-Stack Web Development | `WEB-FS` | `CSE` | Front-end and back-end web track |
| Data Analytics | `DATA-ANA` | `IT` | Data handling and analysis track |
| Java Backend Development | `JAVA-BE` | `CSE` | Backend-focused Java track |
| Artificial Intelligence and Machine Learning | `AI-ML` | `CSE` | AI/ML learning track |
| UI/UX Design | `UIUX-DES` | `DESIGN` | Use only if this branch exists or is created |

### Other code patterns

| Record | Suggested pattern | Example | Important rule |
| --- | --- | --- | --- |
| Branch | Short department abbreviation | `CSE`, `IT`, `ECE` | Branch code and branch name are each unique. |
| Campaign | `<TYPE>-<YEAR>-<SEQUENCE>` | `SUM-2026-01` | Campaign code is unique; type and actual dates are separate fields. |
| Batch | `<CAMPAIGN>-<PROGRAM>-<SEQUENCE>` | `SUM-2026-PY-01` | Batch code is globally unique across batches. |
| Offer | `<PURPOSE>-<VALUE>` | `EARLY-10`, `PY-COUPON` | Offer code is unique; the entered code is normalized to uppercase. |

Use the examples as naming illustrations, not as campaigns, prices, dates, or
offers preloaded into CodeAxis. Choose codes to match your organization's
existing catalogue and naming policy.

## 5. Create or maintain a branch

Create a branch before creating a program that needs it.

1. Open **Branches** from the dashboard or go to `/programs/branches/`.
2. Select **Add branch**.
3. Enter a short unique **Code** (for example, `CSE`), a unique **Name**
   (for example, `Computer Science and Engineering`), and an optional
   description.
4. Leave **Active** selected if this branch should be available for program
   creation.
5. Select **Save branch**.
6. To change a branch later, find it in the list and select **Edit**.

The branch code is stored in uppercase. A branch already used by a program
cannot be deleted through normal foreign-key behavior; deactivate it instead
when it should no longer be selected for new programs.

## 6. Create or maintain a program

1. Open **Manage programs** or go to `/programs/manage/`.
2. Select **Add program**.
3. Complete the required fields:

   | Field | What to enter |
   | --- | --- |
   | Name | Clear learner-facing name; must be unique. |
   | Program code | Unique short code from the code policy; the form converts it to uppercase. |
   | Short description | Concise catalogue summary (required, maximum 250 characters). |
   | Branch | An active branch from the dropdown (required). |
   | Duration label | Human-readable duration, for example `8 weeks` (required). |
   | Duration (weeks) | Positive whole number matching the duration label (required). |
   | Difficulty | Easy, Medium, or Hard. |
   | Full description | Optional detailed learner-facing description. |
   | Eligibility | Optional entry requirements. |
   | Prerequisites | Optional expected prior knowledge. |
   | Learning outcomes | Optional concrete skills or outcomes. |
   | Thumbnail / Banner | Optional image for the public catalogue. |
   | Featured | Select only if the program should receive featured treatment. |
   | Active | Keep selected when the program should be available for current use. |

4. Check spelling, branch, duration, and code, then select **Save program**.
   The system creates a URL slug from the name automatically; you do not need
   to invent one.
5. To update details or change the active/featured state, find the program and
   select **Edit**.
6. Check `/programs/` to review the public catalogue and open the relevant
   program page.

An inactive program cannot be used for student enrollment even if it is
included in a batch. Before deactivating a program used by a running campaign,
coordinate with the responsible administrator.

## 7. Create a campaign as an unpublished draft

1. Open **Manage campaigns** or go to `/campaigns/manage/`.
2. Select **Add campaign**.
3. Complete the campaign details:

   | Field | Guidance |
   | --- | --- |
   | Name | The learner-facing campaign title. |
   | Campaign code | A unique identifier, for example `SUM-<YEAR>-01`. |
   | Type | Summer, Winter, Regular, Pilot, Bootcamp, or Special. |
   | Short description | The concise description shown in campaign listings. |
   | Full description | Optional expanded details, expectations, and what is included. |
   | Banner image / Mobile banner | Optional campaign artwork; upload appropriate image files. |
   | Display start / Display end | The period in which the public campaign page may be listed. |
   | Registration start / Registration end | The intended registration period; both must be inside the display window. |
   | Featured on the homepage | Select when this campaign should be featured. |

4. Choose real dates and times approved for the actual offering. The project
   uses timezone-aware date/time values; the default configured timezone is
   `Asia/Kolkata`. Confirm the displayed times carefully, especially when
   coordinating across locations.
5. Select **Save campaign**. A newly created campaign is an **unpublished
   draft**; saving it does not make it public.
6. Open the campaign detail page from the campaign list. It shows the
   publication controls, dates, and batches.

Validation requires the display end not to precede display start, and the
registration end not to precede registration start. Registration dates must
also fit inside the display window.

## 8. Add a batch and set its capacity

Create at least one batch to connect the campaign to a program.

1. Open the campaign detail page and select **Add batch**.
2. Select the **Program**. The program should be complete and active.
3. Enter a unique **Batch code**, a descriptive **Name**, and an optional
   description.
4. Set the **Start date** and **End date** for the learning run.
5. Set the batch **Registration start** and **Registration end**. The batch
   registration dates determine when learners can apply to this batch.
6. Set **Maximum students** to a positive number. This is the seat capacity.
7. Decide whether **Allow waitlist** should be selected. A full batch blocks
   new seats; if waitlisting is enabled, the site can indicate that waitlist
   entries are available.
8. Keep **Active** selected for a batch that should be available.
9. Select **Save batch**, then confirm that it appears under the right
   campaign with the intended program, dates, and capacity.

The campaign and batch each have registration dates. The campaign dates
contribute to the campaign's displayed lifecycle status; the batch registration
dates are the dates checked when a learner applies to that batch. Keep them
aligned with the approved enrollment plan.

## 9. Configure the batch price

1. From the campaign detail page, select **Price** next to the batch.
2. Enter a currency code (for example, `INR`), **Original price**, and
   **Base price**.
3. The base price must not exceed the original price. Enter non-negative
   amounts using two decimal places where needed.
4. For a free batch, select **Free batch** and set both prices to zero.
5. Select **Save price**.
6. Return to the campaign detail page and confirm the displayed price.

Saving a changed price creates a new price version and closes the previous
version. This preserves historic price information for enrollments and
calculations; it does not overwrite the old price history. A batch without a
configured price may show as price not set and cannot produce a price quote.

## 10. Create and operate an offer

1. Open **Offers** from the dashboard, from a campaign's **Manage offers**
   link, or go to `/offers/`.
2. Select **Add offer**.
3. Enter a unique offer **Name** and **Offer code**.
4. Choose an **Offer type**:

   | Type | Typical use |
   | --- | --- |
   | Early bird | Time-limited early-registration offer |
   | Promotional | General promotion |
   | Festival | Event or festival offer |
   | Special | Other approved special offer |
   | Coupon | Learner-entered coupon code |

5. Set the scope:
   - **Campaign scope only:** select a campaign and leave batch empty. This
     makes the offer available to eligible batches in that campaign.
   - **One batch:** select the batch. The campaign can be left blank, or
     selected if it is the same campaign as the batch.
   - If both campaign and batch are selected, they must match.
6. Choose the **Discount type** and value:

   | Discount type | Meaning | Example calculation on a base price of 1,000 |
   | --- | --- | --- |
   | Percentage | Subtract the entered percentage; optionally cap it with Maximum discount. | 10% gives 100 off, before any maximum cap. |
   | Flat amount | Subtract the entered currency amount. | 100 gives 100 off. |
   | Fixed price | Set the learner's price to the entered value. | A fixed price of 800 gives 200 off. |

   The numbers above are illustrations only. The entered values should reflect
   an approved price and offer. Percentage values cannot exceed 100. Discounts
   cannot reduce the final price below zero.

7. Set **Minimum amount** if the offer requires a minimum base price. For a
   percentage offer, optionally set **Maximum discount** to cap the amount off.
8. Set the offer **Starts** and **Ends** time. The end must be after the start.
   Use the intended operational timezone and check the times before saving.
9. Optionally configure **Total usage limit** and **Per-student limit**.
   Leaving a limit blank means no limit for that limit field.
10. Select **Auto-apply** if an eligible offer should be applied automatically
    without a learner entering a code. Leave it unselected for an offer that
    should be applied by offer code.
11. Set **Priority**. Higher values are considered first among eligible
    auto-applied offers.
12. Leave **Active** checked to enable the offer (subject to its dates, scope,
    minimum, and limits), then select **Save offer**.
13. Check the offer list. It can be filtered by name/code, type, and status.
    Use **Edit** to correct it, or **Deactivate** to pause it. A deactivated
    offer is not eligible. Reactivate it only when it should be available
    again.

An offer is not eligible before its start, after its end, when deactivated,
outside its campaign/batch scope, or after its usage limit is reached. If no
eligible offer applies, the configured batch price remains in force. If a
percentage offer has a minimum amount and the batch's base price is below it,
the offer does not discount the price.

## 11. Review and publish the campaign

Before publishing, use this readiness check:

- Campaign name, code, type, and learner-facing descriptions are correct.
- Display and registration windows are valid and in the intended timezone.
- At least one appropriate active batch is present.
- Each batch points to the intended active program.
- Each batch's dates, capacity, waitlist setting, and activity state are
  correct.
- A price has been configured for every batch that should accept paid
  enrollment; any free batch has both prices set to zero.
- Offers, scopes, codes, limits, and effective windows have been checked.
- Images display correctly and contain no private or unapproved content.

Then:

1. From the campaign detail page, select **Preview public page**. A manager
   preview can display a draft that is not yet visible to the public.
2. Check the title, descriptions, campaign type, images, batch names, program,
   dates, capacity, and price quote.
3. Return to the campaign detail page and select **Publish**.
4. Open the public campaign catalogue at `/campaigns/` and confirm that the
   campaign is visible when its display window is in effect. Open the public
   detail page to check the full presentation.

Publishing does not make the campaign appear outside its display window.
Public listing requires a campaign to be published, not cancelled, and within
its display dates. Registration additionally depends on the batch registration
window, registration not being paused, active campaign / batch / program
records, and remaining capacity. The campaign-level registration dates drive
the campaign's displayed lifecycle status; keep them consistent with the
batch window.

## 12. Pause, resume, unpublish, or duplicate

All these actions are available on the campaign detail page:

- **Pause registration:** available for a published campaign. This blocks new
  registrations without changing existing applications.
- **Resume registration:** reopens registration after a pause, subject to the
  configured time windows, capacity, and active states.
- **Unpublish:** removes the campaign from public listings. Unpublishing also
  clears the registration-paused flag. Publishing again is still subject to
  the campaign's dates and cancellation state.
- **Duplicate campaign:** creates an unpublished draft copy, including its
  batches and current prices. It does **not** copy offers. Review and update
  the copied dates, batch details, capacity, and prices, create any needed
  offers, preview, and publish the new draft separately.

The campaign's lifecycle status is derived from publication state and dates;
it is not an independent status field to set manually from the campaign form.
For example, a published campaign can be Scheduled before the display /
registration period, Registration open during the effective window,
Registration closed after registration ends while the display period
continues, In progress after a batch starts, and Completed after the display
period. Check the displayed status rather than trying to edit it directly.

## 13. Complete example workflow

This example shows the order of operations. Names, codes, dates, capacity,
prices, currency, and discount amounts below are illustrative; replace them
with values approved for the real offering.

1. Confirm that the `CSE` branch exists and is active; otherwise create it.
2. Create a reusable `Python Foundations` program with suggested code
   `PY-FOUND`, an appropriate short description, difficulty, duration,
   eligibility, prerequisites, and learning outcomes. Keep it active if it
   should be selectable and visible.
3. Create a **Summer** campaign with code such as `SUM-<YEAR>-01`. Set a
   display window and a registration window inside it. Save it as a draft.
4. Add a batch such as `SUM-<YEAR>-PY-01`, select `Python Foundations`, enter
   the approved run and registration dates, set the seat capacity, and choose
   whether to allow a waitlist.
5. Set the batch's approved original and base price in the approved currency.
   If the batch is free, set both amounts to zero and select the free option.
6. If approved, create an offer scoped to the campaign or batch. Choose its
   type, discount math, validity dates, usage limits, and whether it is
   auto-applied or entered as a coupon code.
7. Preview the draft. Correct any content or schedule issue before publishing.
8. Publish the campaign, then check the public campaign list and detail page.
9. As the campaign runs, review its status, remaining batch capacity, and
   offer status. Pause registration if needed; resume only when enrollment
   should continue.
10. When the offering should no longer be publicly available, unpublish it.
    Update schedules through the campaign or batch edit forms only after
    confirming the change with the relevant operational owner.

## 14. Common problems and what to check

| Message or symptom | Check |
| --- | --- |
| Access denied or redirected | Sign in with an account whose assigned role is Internship Offer Manager or Super Administrator. |
| Program code already in use | Search the program list and choose a different unique code. Codes are compared without regard to case. |
| Branch missing from program dropdown | Create or reactivate the branch first; only active branches are selectable for programs. |
| Campaign cannot be saved | Check required name/code/short description, unique code, date order, and that registration dates fall within the display window. |
| Batch cannot be saved | Check required program/code/name/dates, date ordering, positive capacity, and uniqueness of the batch code. |
| Campaign is not visible publicly | Confirm it is published, not cancelled, and current time is within the display window; then check that the public route uses the correct site address. |
| Learner cannot register | Check the batch and program are active, campaign is published, registration is not paused, the batch registration window is open, and seats or waitlist are available. Confirm the campaign-level dates are aligned with the batch window. |
| Price is not shown or no quote is available | Open the batch's Price screen and ensure a current price is saved. |
| Offer does not reduce the price | Check active state, start/end times, scope, auto-apply selection (or coupon code flow), usage limits, minimum amount, and maximum discount. |
| Error says campaign and batch do not match | Select a batch belonging to the selected campaign, or clear the campaign when configuring a batch-only scope. |
| New price changes the current display | This is expected: the previous price version is closed and retained as history. Check the price history shown on the price screen. |

If the issue persists, report the record's name/code, the screen, the exact
error message, and the time it occurred to the appropriate administrator.
Never send passwords, session cookies, or other authentication secrets.

## 15. Responsibilities and handoff boundaries

The Internship Offer Manager owns the accuracy of program catalogue
descriptions and commercial campaign configuration. Coordinate with the
Administrator for student activation, applications, project allocation and
review, examination assignment, payment verification, and certificates.
Coordinate with the Academic Content Manager for project and examination
content. The manager portal does not provide those operational controls.

Campaign and offer changes are recorded in the audit log. Use the application's
normal forms and buttons rather than editing records directly in the database.
