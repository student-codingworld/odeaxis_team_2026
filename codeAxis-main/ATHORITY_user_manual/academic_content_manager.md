# CodeAxis Academic Content Manager User Manual

This manual explains how to prepare and maintain project templates, MCQ questions, question categories, examination templates, and content coverage in CodeAxis.

The examples use invented program, branch, and category values. Replace them with records already configured in your CodeAxis environment; do not assume the example records exist.

## 1. Role and Scope

The Academic Content Manager maintains reusable academic content. The role can:

- Create and edit project templates and project categories.
- Create and edit question categories, MCQ questions, and answer options.
- Import MCQ questions from a validated CSV file.
- Submit, approve, reject, activate, deactivate, archive, and restore content when the current status permits that action.
- Create and maintain examination templates.
- View content coverage for programs, qualifications, and difficulty levels.

Content-management pages are available to the `ACADEMIC_CONTENT_MANAGER` and `SUPER_ADMINISTRATOR` roles. Access is checked on the server, not just hidden from navigation. An account with another role cannot gain access by typing a URL directly.

This role does **not** activate students, allocate projects to individual students, review student submissions, assign examinations, verify payments, issue certificates, or manage campaign pricing. Those operational actions belong to authorized administrators or other roles.

## 2. Sign In and Open the Dashboard

1. Open the CodeAxis site and select **Sign in**, or visit `/accounts/login/`.
2. Sign in with the account issued by the Super Administrator.
3. Complete any required email verification or forced password change. Use a unique password and do not share the account.
4. Open the Academic Content Manager dashboard at `/content-manager/`.
5. From the dashboard, choose **Manage projects**, **Question bank**, **Examination templates**, or **Content coverage**.

If the account has the wrong role, is inactive, or has not completed a required account step, ask the Super Administrator to check the account. Do not try another role's dashboard or use another person's login.

## 3. Main Pages

| Work area                     | Page                             |
| ----------------------------- | -------------------------------- |
| Project templates and filters | `/content/projects/`             |
| Create project template       | `/content/projects/add/`         |
| Project categories            | `/content/projects/categories/`  |
| Question bank and filters     | `/content/questions/`            |
| Add MCQ question              | `/content/questions/add/`        |
| Question categories           | `/content/questions/categories/` |
| Import questions from CSV     | `/content/questions/import/`     |
| Examination templates         | `/content/examinations/`         |
| Create examination template   | `/content/examinations/add/`     |
| Content coverage              | `/content/coverage/`             |

Use the page links and buttons for ordinary navigation. Editing and lifecycle changes are submitted through protected forms. Keep the browser session private, especially when reviewing question previews because they show the correct answer to authorized content managers.

## 4. Before Creating Content

Confirm the following with the relevant team before entering a large content set:

- The target **Program** exists and its code/name is the one intended for this content.
- The target **Branch** exists and matches the program's intended audience.
- You know the applicable academic qualification(s): Diploma, BCA, B.Tech, and/or Other.
- The project category or question category exists. You can create categories from their respective category pages.
- The content has been reviewed for accuracy, spelling, accessibility, and appropriate difficulty.
- Any uploaded supporting file contains only material intended for the authorized audience.

The student's current academic qualification is separate from CodeAxis Program and Branch. Select all three dimensions correctly; they are not interchangeable.

### Difficulty guidance

When exactly one qualification is selected, CodeAxis suggests a default difficulty:

| Qualification | Suggested difficulty |
| ------------- | -------------------- |
| Diploma       | Easy                 |
| BCA           | Medium               |
| B.Tech        | Hard                 |
| Other         | Medium               |

This is a suggestion, not a fixed rule. You may choose a different difficulty when pedagogically appropriate. If more than one qualification applies, choose a difficulty explicitly. The qualification and difficulty together affect which content can be considered for a student's project or examination.

## 5. Project Categories

Project categories help organize reusable project templates; they are separate from question categories.

1. Open `/content/projects/categories/`.
2. Choose the option to add a category.
3. Enter a concise, reusable name, such as `Web Development` or `Data Analysis`.
4. Add a description if it will help other content managers distinguish the category.
5. Leave the category active if it should be available when creating or editing project templates. Save.
6. To change a category, use its edit action. Deactivate rather than creating a near-duplicate name when a category should no longer be offered.

Choose categories consistently. For example, do not create `Web`, `Web Dev`, and `Web Development` for the same subject unless they represent genuinely different classifications.

## 6. Create a Project Template

Project templates are reusable assignments. Creating a template does not allocate it to a student.

1. Open `/content/projects/` and select **Add project**, or visit `/content/projects/add/`.
2. Complete the required basics:
   - **Title:** a clear student-facing project name.
   - **Project code:** a unique code. It is normalized to uppercase; choose a concise, stable code such as `WEB-01`.
   - **Program**, **Branch**, and **Category:** select the intended existing records.
3. Select one or more **Applicable qualifications**, or choose **All qualifications** to include Diploma, BCA, B.Tech, and Other.
4. Choose the difficulty. For one qualification, check whether the suggested value is appropriate. For multiple qualifications, an explicit value is required.
5. Write the project brief:
   - **Description:** explain the scenario, task, and expected scope.
   - **Objectives:** state what the learner should demonstrate.
   - **Requirements:** list required features, constraints, or tools.
   - **Expected output:** describe the deliverables.
   - **Submission instructions:** specify what to upload and how it should be organized.
6. Set a realistic suggested duration in days.
7. Set allowed file extensions as a comma-separated list, without needing leading dots. Example: `pdf,zip,docx`.
8. Set the maximum submission file size in MB.
9. Set maximum marks and passing marks. Passing marks cannot exceed maximum marks.
10. Optionally upload a supporting reference file, then select **Save project template**.

The new template starts in **Draft**. After saving, the detail page displays its code, audience, difficulty, duration, marks, file rules, supporting-file link (if present), and the lifecycle actions currently allowed.

### Example project template

This is an illustration only; select actual configured Program, Branch, and Category records in the form.

| Field                     | Example                                                                                                            |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| Title                     | Accessible Event Registration Page                                                                                 |
| Project code              | WEB-01                                                                                                             |
| Program                   | Web Development (select the matching configured program)                                                           |
| Branch                    | CSE (select the matching configured branch)                                                                        |
| Category                  | Web Development (select or create the project category)                                                            |
| Applicable qualifications | BCA                                                                                                                |
| Difficulty                | Medium                                                                                                             |
| Description               | Build a responsive event registration page that collects attendee details and displays a clear confirmation state. |
| Objectives                | Practice semantic HTML, responsive layout, form validation, and accessible feedback.                               |
| Requirements              | Include name, email, and session selection; validate required inputs; provide labels and keyboard-visible focus.   |
| Expected output           | Source files and a short README describing how to run the page.                                                    |
| Submission instructions   | Upload a ZIP containing the source and README. Do not include credentials or private personal data.                |
| Suggested duration        | 7 days                                                                                                             |
| Allowed file types        | `zip,pdf`                                                                                                          |
| Maximum file size         | 10 MB                                                                                                              |
| Maximum / passing marks   | 100 / 40                                                                                                           |

Before submission, verify that the requested deliverables fit the allowed file type and size settings. A mismatch causes avoidable student submission problems.

## 7. Project Template Lifecycle

Open a template's detail page to see the actions permitted for its current state. Lifecycle actions are POST form submissions and are only available from valid source states.

| Current state | Available next action(s) | Result                                                |
| ------------- | ------------------------ | ----------------------------------------------------- |
| Draft         | Submit                   | Moves to Under review                                 |
| Under review  | Approve or Reject        | Approve moves to Approved; Reject returns it to Draft |
| Approved      | Activate or Archive      | Moves to Active or Archived                           |
| Active        | Deactivate or Archive    | Moves to Inactive or Archived                         |
| Inactive      | Activate or Archive      | Moves to Active or Archived                           |
| Archived      | Revert                   | Returns to Draft for revision                         |

Recommended workflow:

1. Save the complete draft and inspect its detail page.
2. Select **Submit** when the content is ready for review.
3. Review the template as a student would: check clarity, requirements, expected output, marks, and upload constraints.
4. Select **Approve** after it passes review. Select **Reject** if it needs changes; provide a concise reason when prompted, then edit the returned draft and submit it again.
5. Select **Activate** when the approved content is ready for use. Approved and Active content are the finalized states used by the project matching and coverage logic.
6. Deactivate content that should stop being offered. Archive content that is obsolete. Revert archived content only when it is to be revised and reconsidered.

An edit does not replace the lifecycle review. Check the current status after editing and use the available action buttons shown on the detail page.

## 8. Question Categories

Question categories organize MCQs and are separate from project categories.

1. Open `/content/questions/categories/`.
2. Add a clear name, for example `Web Fundamentals`.
3. Add a short description if useful. Keep the category active to make it selectable for new questions and examination templates.
4. Use the edit action to change the name, description, or active status.

An examination template can select only an active question category. Keep category names stable after they are used by questions or templates.

## 9. Create an MCQ Question

1. Open `/content/questions/` and select **Add question**, or visit `/content/questions/add/`.
2. Select the Program, Branch, and active question Category.
3. Select the applicable qualification(s), or **All qualifications**. Choose the difficulty, using the single-qualification suggestion only when it matches the intended learning level. Multiple qualifications require an explicit difficulty.
4. Enter one unambiguous question in **Question text**. Include all information needed to answer it.
5. Enter an optional explanation. It is content-manager-only in the authoring preview; the application controls what students can see during and after an attempt.
6. Set marks and non-negative negative marks, if used by the assessment policy.
7. Enter at least two non-empty answer options and mark **exactly one** option as correct.
8. Save the question. It starts in **Draft**.
9. Open its detail preview and carefully verify the metadata, wording, all options, the correct option, and explanation. The preview intentionally reveals the correct answer to authorized content managers; do not share screenshots or this page with students.
10. Use the lifecycle actions to submit, approve, and activate the question as appropriate.

### Example MCQ

| Field                    | Example                                                                                                                |
| ------------------------ | ---------------------------------------------------------------------------------------------------------------------- |
| Program / Branch         | Select the configured Web Development program and its intended branch                                                  |
| Category                 | Web Fundamentals                                                                                                       |
| Applicable qualification | BCA                                                                                                                    |
| Difficulty               | Medium                                                                                                                 |
| Question                 | Which HTML element associates a visible caption with a form control?                                                   |
| Option 1                 | `<label>` **(mark this as the single correct option)**                                                                 |
| Option 2                 | `<section>`                                                                                                            |
| Option 3                 | `<footer>`                                                                                                             |
| Option 4                 | `<aside>`                                                                                                              |
| Explanation              | A label is associated with a form control using its `for` attribute and the control's `id`, or by nesting the control. |
| Marks / negative marks   | 1 / 0                                                                                                                  |

Use a real, technically correct explanation. Avoid encoding the answer in the question text, option ordering, filenames, or student-visible instructions.

## 10. Import MCQs from CSV

CSV import is useful for a prepared question set. The upload must be a `.csv` file no larger than 2 MB and encoded as UTF-8 (a UTF-8 BOM is accepted). All rows are validated before saving. If any row is invalid, the import is aborted and no questions from that upload are saved. Successful imported questions start as drafts.

1. Create the required Program, Branch, and Question Category records first.
2. Prepare a CSV with all of these required column names. The importer reads columns by name, so their order is not significant; using this order is recommended:

```csv
program_code,branch_code,category,question_text,explanation,difficulty,marks,negative_marks,qualifications,option1,option2,option3,option4,correct_option
```

3. Add one question per row. Use existing program and branch codes and an existing category name. Lookups ignore letter case, but the record must exist.
4. Use `ALL` or pipe-separated qualification codes such as `DIPLOMA|BCA`. Valid codes are `DIPLOMA`, `BCA`, `BTECH`, and `OTHER`.
5. Use `EASY`, `MEDIUM`, or `HARD`. Difficulty may be blank only when one qualification is specified and CodeAxis can suggest the default.
6. Provide at least two non-empty options. `correct_option` must be `A`, `B`, `C`, or `D`, or `1`, `2`, `3`, or `4`, and must point to a non-empty option.
7. Open `/content/questions/import/`, choose the file, and select **Validate & import**.
8. If errors are reported, correct the specified row(s) in the source CSV and upload the corrected file. Do not assume a partially successful import; a failed upload saves nothing.
9. After success, open the question bank, filter for Draft, and review each imported question and correct answer before moving it through the lifecycle.

### Example CSV data row

Replace `WEB`, `CSE`, and `Web Fundamentals` with codes and a category name that actually exist in your environment. Because the question text and explanation contain commas, they are quoted according to CSV rules.

```csv
WEB,CSE,Web Fundamentals,"Which HTML element associates a visible caption with a form control?","A label is associated with a control using for and id, or by nesting the control.",MEDIUM,1,0,BCA,"<label>","<section>","<footer>","<aside>",A
```

Include every required header exactly as shown; additional columns are ignored by the importer. If an option contains a comma, quote that field using standard CSV quoting. Keep the correct answer and explanation restricted to authorized content staff.

## 11. Question Lifecycle and Answer Security

Questions use the same lifecycle as project templates: **Draft → Under review → Approved → Active**, with rejection returning Under review content to Draft. Active content can be deactivated or archived; archived content can be reverted to Draft. The detail page shows only actions valid for the current state.

Only authorized content managers can open the question detail preview that identifies the correct answer. Students must not receive the answer key before they submit an examination. Never send or publish question-preview URLs, answer-key screenshots, CSV files containing correct answers, or administrator-only notes to students.

Check that the question has the intended Program, Branch, category, qualification, and difficulty before activation. Those values govern question matching; a question in the wrong pool may not be selected for the intended student group.

## 12. Create an Examination Template

An examination template defines reusable exam rules. It does not assign an exam to a student; assignment is an administrator workflow.

1. Open `/content/examinations/` and select **Add examination template**, or visit `/content/examinations/add/`.
2. Enter a clear title.
3. Select the Program, Branch, and active Question Category.
4. Write concise instructions for students, including any allowed materials or submission expectations that apply.
5. Set the time limit in minutes (at least 1), passing percentage (1 through 100), and maximum attempts (at least 1).
6. Choose whether to randomize question order and option order.
7. Leave **Active** unchecked while drafting or verifying the template. Select it only when the template is ready for authorized administrators to assign.
8. Save, then verify the template appears in the examination-template list with the intended program, branch, category, status, and rules.

The question count is fixed at **20** by the application and cannot be changed in the form. An administrator assigning an examination selects a difficulty. CodeAxis then matches questions to the student's program, branch, registered academic qualification, the template's category, and the selected difficulty. It requires exactly 20 eligible approved/active questions; if fewer are available, the administrator cannot create an incomplete assignment. The selected question set is saved with the assignment so it does not change on refresh or retry.

Before activating a template, coordinate with the administrator and check that the matching question pool is sufficiently populated across the relevant qualifications and difficulties. A large total question count is not enough if those questions belong to another program, branch, category, qualification, or difficulty.

### Example examination template

| Field               | Example                                                                                                                     |
| ------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Title               | Web Fundamentals Assessment                                                                                                 |
| Program / Branch    | Select the actual configured program and branch                                                                             |
| Question category   | Web Fundamentals                                                                                                            |
| Instructions        | Answer all questions. Select one option per question. Your answers are submitted when you finish or the time limit expires. |
| Questions           | 20 (fixed)                                                                                                                  |
| Time limit          | 45 minutes                                                                                                                  |
| Passing percentage  | 60                                                                                                                          |
| Maximum attempts    | 2                                                                                                                           |
| Randomize questions | On                                                                                                                          |
| Randomize options   | On                                                                                                                          |
| Active              | On only after the template and question pool have been checked                                                              |

The values above are examples, not default policy. Confirm assessment rules with the responsible academic and operations owners before activating a real template.

## 13. Content Coverage Report

Open `/content/coverage/` to view coverage by Program and Difficulty. The report shows question counts for Diploma, BCA, B.Tech, and Other, plus the question total and project-template total. It also displays the number of active examination templates.

Use this report to spot missing pools before an administrator assigns an exam or project. A zero can mean content is missing for that program/difficulty/qualification combination, or that existing content has not reached the finalized eligible statuses. Return to the project list or question bank and filter by Program, Qualification, Difficulty, and Status to investigate.

The report is a count, not an assessment of content quality. Verify that content matches the template category and the student's branch as well; counts alone do not guarantee a complete eligible set of 20 exam questions.

## 14. Search, Filter, Edit, and Review

The project list supports search and filters for status, program, branch, qualification, difficulty, and category. The question bank supports the same filters. Search for a title/code or question text, narrow the results, then open **View** for the detail page or **Edit** to correct it.

The examination-template list supports search, Program, and Branch filters. Category lists support name/description search where provided. Lists are paginated; use the page controls to reach additional results.

After every edit:

- Recheck audience, difficulty, wording, and all options or deliverables.
- Confirm that the status is still appropriate and use only the actions shown on the detail page.
- Check coverage if the change affects an assessment pool.
- If content was previously activated or assigned, coordinate with the administrator before changing it. Existing assignments may have saved a fixed question snapshot, so editing the question bank does not imply an existing assignment will be rebuilt.

## 15. Quality and Safety Checklist

Before submitting or activating a project template:

- The project code is unique and the title describes the task.
- Program, Branch, category, qualifications, and difficulty are correct.
- The brief is achievable within the suggested duration.
- Requirements, expected output, and submission instructions agree.
- Passing marks do not exceed maximum marks.
- Allowed extensions and maximum file size support the required deliverables.
- Any supporting file is relevant and contains no credentials or unintended private data.

Before submitting or activating questions:

- The question has one clear interpretation and one correct option.
- There are at least two non-empty options and exactly one is marked correct.
- Distractors are plausible, distinct, and not accidentally correct.
- Marks and negative marks match the approved assessment policy.
- Program, Branch, category, qualification, and difficulty are correct.
- The explanation is correct and does not disclose an answer in a student-facing field.
- Question wording and options render correctly, including symbols or code examples.

Before activating an examination template:

- The selected category is active and the template targets the right Program and Branch.
- Time, passing percentage, attempts, instructions, and randomization are correct.
- The coverage report indicates sufficient matching question content for relevant qualifications and difficulties; coordinate with the administrator to confirm the full 20-question pool.
- The template is active only when ready for assignment.

## 16. Common Problems and What to Do

| Problem                                                         | Likely cause and next step                                                                                                                                                                                                                        |
| --------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Sign-in redirects or dashboard access is denied                 | Confirm the account is active, has completed any required verification/password change, and has the Academic Content Manager or Super Administrator role. Contact the Super Administrator.                                                        |
| Program or Branch is missing                                    | Ask the Super Administrator or Internship Offer Manager to configure the required program/branch. Do not select a different record as a substitute.                                                                                               |
| Category is missing from a form                                 | Create the correct project or question category in its own category area and make it active. Examination templates require an active question category.                                                                                           |
| A project/question cannot be saved with multiple qualifications | Select an explicit Easy, Medium, or Hard difficulty. A default is suggested only for one selected qualification.                                                                                                                                  |
| A question cannot be saved                                      | Check that at least two options are filled and exactly one is marked correct; also verify all required classification fields.                                                                                                                     |
| CSV import reports unknown program or branch                    | Use the code on the configured Program or Branch record. Codes must refer to existing records.                                                                                                                                                    |
| CSV import reports unknown category                             | Create or use the exact existing question-category name. Category matching ignores case but does not create a category automatically.                                                                                                             |
| CSV import reports a bad answer or empty option                 | Ensure `correct_option` is A-D or 1-4 and points to an option column containing text. Provide at least two non-empty options.                                                                                                                     |
| One bad CSV row aborts the import                               | This is intentional all-or-nothing validation. Correct every reported row and upload the complete corrected file; none of the failed upload was saved.                                                                                            |
| Exam template cannot be assigned or there are too few questions | Ask the administrator to verify the student's enrollment and selected difficulty, then use coverage and question filters to build the matching program/branch/category/qualification/difficulty pool. Exactly 20 eligible questions are required. |
| A status action is not shown or fails                           | The action is invalid from the current status. Read the detail page's current status and lifecycle actions; proceed through the allowed states.                                                                                                   |
| A student cannot open a content page                            | Content-management pages are staff-only. The student should use their student dashboard; contact an administrator for enrollment or assignment questions.                                                                                         |

## 17. Records, Privacy, and Audit Trail

Content creation, edits, imports, and lifecycle changes are recorded in the application audit trail. Use your individual account so the record identifies the correct actor. Never share accounts or attempt to alter records directly in the database.

Keep answer keys, CSV source files, supporting resources, and manager previews within authorized staff channels. Do not include passwords, OTPs, session tokens, payment secrets, or private student information in question text, explanations, filenames, or supporting resources. Use the application's forms and upload controls; do not share private file links with unauthorized people.

If content is inaccurate, exposed, or assigned to the wrong audience, stop further use by deactivating it when appropriate and promptly notify the Super Administrator and responsible Administrator. Preserve the relevant content identifier and report what happened; do not delete or rewrite audit records.

## 18. Quick End-to-End Example

To prepare one small Web Fundamentals learning and assessment set:

1. Confirm that the Web Development Program and CSE Branch exist.
2. Create an active project category named `Web Development` and an active question category named `Web Fundamentals` if those categories do not already exist.
3. Create a project template such as `WEB-01`, applicable to BCA at Medium difficulty. Add a clear brief, one-week suggested duration, `zip,pdf` file types, and suitable marks. Save as Draft, review it, submit, approve, and activate it when ready.
4. Create MCQs for the same Program, Branch, and BCA qualification at the intended difficulty, with the Web Fundamentals category. Provide at least two options and mark exactly one correct answer on each. Preview every question, then submit, approve, and activate it.
5. Create a Web Fundamentals examination template for the same Program and Branch. Configure the instructions, time limit, passing percentage, attempts, and randomization. Keep it inactive until the rules and question pool have been checked.
6. Open Content coverage and review the relevant program, difficulty, and BCA counts. Because the exam requires 20 matching questions, prepare sufficient categorized content; the administrator's exact assignment check is authoritative.
7. Activate the examination template when it is ready for administrators. Tell the Administrator which program, branch, category, qualification, and difficulty the content supports.
8. The Administrator, not the content manager, selects an eligible student enrollment and assigns the examination. The assignment stores its 20-question snapshot.

## 19. Support and Escalation

For account, role, program, branch, or access problems, contact the Super Administrator. For student activation, project allocation/review, examination assignment, payment, or certificate questions, contact an authorized Administrator. For unclear academic policy, assessment rules, or content approval standards, consult the designated academic owner before activating content.

When reporting a technical problem, include the page URL, content ID/code, current status, the action attempted, and the exact non-sensitive error message. Do not send passwords, OTPs, session cookies, or answer-key files in a support request.
