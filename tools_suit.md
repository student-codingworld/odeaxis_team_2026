MASTER IMPLEMENTATION PROMPT — CODEAXIS AI TOOLS SUITE

1. Project Overview

I have an existing Django + PostgreSQL web application named CodeAxis.
It already contains multiple features, role-based authentication,
academic programs, offers, student functionality, and administrative
modules.

I want to introduce a new, modular, student-facing AI Tools section.

The AI Tools section must be accessible through the main public website
navbar. Clicking it should open a dedicated landing page displaying all
available tools as responsive cards. Every tool must have its own
dedicated page and backend implementation.

The initial tools are:

1.  ATS Resume Checker
2.  AI Resume Analyzer
3.  Career Roadmap Generator
4.  Internship Readiness Score
5.  CGPA and Percentage Calculator

The system must be designed so additional tools can be added in the
future without restructuring the entire application.

Most important requirements

- Preserve all existing CodeAxis functionality.
- Preserve the existing UI and design system.
- Do not unnecessarily modify existing files or business logic.
- All basic tools must work without an external AI API key.
- Public visitors must be able to use the tools without creating an
  account wherever specified.
- Uploaded guest resumes must not be permanently stored.
- Reuse existing models, authentication, programs, pricing, offers,
  and assessment data wherever appropriate.
- Do not introduce paid dependencies or services unnecessarily.
- Implement actual working functionality, not just UI mockups.
- Test the new features and existing regression suite.

---

2. Mandatory Phase Zero: Audit Before Implementation

Before making any modifications, thoroughly inspect the existing
repository.

Inspect:

- Django project structure and installed applications.
- Settings modules and environment-variable configuration.
- Main URL configuration and application URL patterns.
- Base templates, navbar templates, footer, and shared components.
- Existing CSS framework, design tokens, icons, JavaScript, and
  responsive styles.
- Existing authentication system and custom User model.
- Existing student profiles and role-based permissions.
- Existing academic programs, prices, offers, and enrollment
  workflows.
- Existing assessment, project, and certification models.
- Existing upload handling, logging, middleware, and storage
  configuration.
- Existing tests, dependencies, migrations, and database conventions.
- Git branch, current Git status, and uncommitted changes.

Produce a concise audit report and implementation plan before editing
files.

For every existing file you plan to modify, explain why the modification
is necessary.

Do not assume model names, field names, application paths, template
paths, or settings. Inspect the actual repository.

Do not reset Git, delete existing code, overwrite user changes, or
perform destructive database operations.

Preserve all existing migrations and user data.

After the audit, proceed with implementation in small, reviewable
stages. Do not stop after producing the plan unless a genuine blocker or
potentially destructive decision requires clarification.

---

3. Navbar Integration

Add a new navigation item labelled AI Tools to the existing public
navbar.

Requirements:

- Link to /ai-tools/.
- Use Django URL reversing.
- Follow the existing navbar’s styling, typography, spacing, colors,
  and hover behavior.
- Preserve all existing navbar items and their order as far as
  practical.
- Support desktop and mobile navigation.
- Do not create a duplicate navbar.
- Do not redesign the website header.
- Do not break role-specific navigation or authentication links.
- Avoid unnecessary global CSS or JavaScript changes.

Only make the smallest changes needed to integrate the new item.

---

4. AI Tools Landing Page

Create a public landing page at:

/ai-tools/

Suggested heading:

AI Tools for Students

Suggested description:

Explore free tools to improve your resume, plan your career, prepare for
internships, and calculate academic results.

Display responsive cards for all five tools.

Each card should contain:

- Tool name.
- Relevant icon.
- Short description.
- Key benefit.
- Free/basic availability label where appropriate.
- A working link to its dedicated tool page.

The landing page must follow the existing CodeAxis design system. Do not
introduce an unrelated visual design.

Requirements:

- Responsive on desktop, tablet, and mobile.
- Accessible labels, keyboard navigation, and adequate contrast.
- Appropriate loading, empty, and error states.
- Clear descriptions and useful calls to action.
- No dead links or placeholder buttons.
- Reuse existing template components where appropriate.
- Keep tool-specific CSS scoped to the new feature.

Suggested URLs:

- /ai-tools/
- /ai-tools/ats-resume-checker/
- /ai-tools/resume-analyzer/
- /ai-tools/career-roadmap/
- /ai-tools/internship-readiness/
- /ai-tools/cgpa-calculator/

Follow existing URL naming conventions if they differ.

---

5. Recommended Modular Architecture

Create a dedicated ai_tools Django application or follow the existing
repository’s established conventions.

The following is a conceptual structure, not a requirement to create
unnecessary nested Django applications:

ai_tools/

- urls.py
- views.py
- forms.py
- services/
  - resume_parser.py
  - ats_scoring.py
  - resume_analysis.py
  - role_matching.py
  - roadmap_generator.py
  - readiness_scoring.py
  - cgpa_calculator.py
- templates/ai_tools/
- static/ai_tools/
- tests/

Organize code by responsibility.

Do not place all scoring, parsing, AI calls, and business logic inside
views.

Use separate services and clear interfaces. Keep the external AI
integration optional and isolated from the core tools.

Do not create duplicate models for existing CodeAxis concepts. Add new
database models only when persistent storage is genuinely needed.

If persistent report storage is implemented, make it optional and ensure
ownership checks and consent requirements are enforced.

---

6. Tool One: ATS Resume Checker

Purpose

Allow any visitor to upload a PDF or DOCX resume and receive a useful
first-scan report without logging in.

User workflow

1.  Visitor opens the ATS Resume Checker.
2.  Visitor uploads a resume.
3.  The server validates the uploaded file.
4.  The system extracts readable text.
5.  The scoring engine analyzes the resume.
6.  The visitor receives a results page.
7.  The visitor may optionally create a CodeAxis account to save their
    report, provided they explicitly consent to saving it.

Supported inputs

- PDF.
- DOCX.

Set a configurable upload size limit, with a conservative default such
as 5 MB.

Reject unsupported, malformed, encrypted, empty, and unreadable
documents gracefully.

Use appropriate Python libraries for PDF and DOCX text extraction.
Inspect existing dependencies before installing new ones.

Results

Display the following scores:

- ATS compatibility.
- Formatting score.
- Skills score.
- Keyword score.
- Experience score.
- Education score.
- Overall ATS score.

Every score must have a clear explanation of what it measures.

Show:

- Detected skills.
- Missing or weakly represented keywords.
- Missing or unclear resume sections.
- Practical improvement suggestions.
- Parsing warnings where applicable.

Scoring rules

Implement a transparent, deterministic scoring engine.

Do not invent scores without a defined calculation.

Use role-specific skill profiles and configurable weights where
appropriate.

For a visitor who has not selected a target role, calculate general
resume quality and parsing compatibility without pretending to measure
role-specific relevance.

Clearly explain that the score is an estimate based on CodeAxis
criteria, not an actual score from a specific employer’s ATS.

Guest privacy

For guest scans:

- Do not create a permanent database record for the resume.
- Do not save the extracted text.
- Do not permanently save the report.
- Return the result directly to the visitor.
- Delete temporary files immediately after processing.
- Do not log resume contents.
- Do not place uploaded files in publicly accessible media
  directories.

Prefer in-memory processing when practical.

If temporary files are required, use a secure temporary location and
guarantee cleanup on both success and failure.

Do not rely exclusively on browser-side deletion or session expiration
to clean up server files.

Optional account conversion

After displaying useful results, offer:

“Create a free CodeAxis account to save your report and track your
improvements.”

Do not make account creation mandatory for the basic scan.

Do not save the uploaded file or report unless the user has explicitly
chosen the relevant saving option and the retention policy has been
disclosed.

---

7. Tool Two: AI Resume Analyzer

Purpose

Provide deeper, target-role-specific recommendations.

Supported target roles

Initially support:

- Python Developer.
- Java Developer.
- Data Analyst.
- Cloud Engineer.
- DevOps Engineer.

Structure role profiles so additional roles can be added without
rewriting the scoring engine.

Inputs

- Resume PDF/DOCX.
- Target role.
- Optional job description.
- Optional experience level.

Use the same secure document-processing and privacy requirements as the
ATS checker.

Results

Display:

1.  Overall resume score.
2.  Estimated target-role match percentage.
3.  Detected strengths.
4.  Missing or weakly demonstrated skills.
5.  Weak resume sections.
6.  Relevant keywords to consider adding when truthful.
7.  Suggested portfolio projects.
8.  Relevant certification options.
9.  Prioritized next steps.
10. Recommended CodeAxis programs.

Example

A visitor selects Python Developer.

The report might identify:

- Python programming.
- Django.
- REST API development.
- PostgreSQL.
- Git and GitHub.
- Testing and deployment.

If REST API development is not demonstrated in the resume, suggest an
appropriate project and explain why it could improve the applicant’s
evidence of relevant skills.

Do not automatically claim that the student lacks a skill merely because
it is absent from the resume. Use wording such as “not demonstrated in
the provided resume.”

Role matching

Create a configurable role-to-skill mapping.

Calculate the estimated role match from a documented set of factors,
such as:

- Required skill coverage.
- Preferred skill coverage.
- Relevant project evidence.
- Experience relevance.
- Job-description keyword coverage when a description is provided.

Normalize the calculation to a 0–100 scale.

Avoid double-counting identical evidence.

Label the result as an estimate of resume alignment, not the probability
of being hired.

Star-priority recommendations

Display a 1–5 star priority rating for each suggested action.

The rating must indicate the recommended priority of the action, not the
student’s hiring probability.

Base the priority on documented criteria, such as:

- Importance to the selected role.
- Severity of the identified gap.
- Whether the gap can be addressed through a practical task.
- Relevance to the supplied job description, if present.

Provide a short explanation for each rating.

CodeAxis program recommendations

Use existing configured program, price, eligibility, and offer records.

Recommend programs based on:

- Target role.
- Relevant missing skills.
- Program syllabus and outcomes.
- Program availability and eligibility.

Never invent a course, price, discount, certification partnership, or
offer.

If no matching program exists, display useful free next steps rather
than a fabricated recommendation.

Do not imply that purchasing a CodeAxis program guarantees a job or
internship.

---

8. Tool Three: Career Roadmap Generator

Purpose

Help students plan a learning path for a target role.

Inputs

- Current level: Beginner, Intermediate, or Advanced.
- Target role.
- Available study time per day.
- Optional current skills.
- Optional target completion period.

Initial role roadmaps

Create structured roadmaps for the five initial roles.

For example, a DevOps roadmap might include:

1.  Linux fundamentals.
2.  Git and version control.
3.  Networking fundamentals.
4.  Python or shell scripting.
5.  Containers and Docker.
6.  Cloud fundamentals.
7.  CI/CD pipelines.
8.  Infrastructure as code.
9.  Kubernetes fundamentals.
10. Monitoring and security.
11. Portfolio projects.
12. Interview preparation.

Adapt the roadmap to the student’s current level and available time.

Do not assume every stage takes the same amount of time.

Every roadmap stage should support

- What to learn.
- Why it matters.
- Practice tasks.
- Suggested project.
- Completion criteria.
- Optional certification.
- Relevant CodeAxis program.
- Relevant current offer, when available.

Do not fabricate external course links or claim that a certification is
included in a CodeAxis program unless the configured data supports that
statement.

Access

Allow guests to generate and preview a roadmap.

Registered users may save roadmaps and track progress.

Ensure private roadmaps are visible only to their owners.

Initially use structured, rules-based roadmap templates. Do not require
an AI API to generate a basic roadmap.

---

9. Tool Four: Internship Readiness Score

Purpose

Provide registered students with a measurable view of their preparation
for internships.

This feature must use verified CodeAxis platform data wherever possible.

Initial scoring weights

- Resume: 20%.
- Skills: 25%.
- Assessments: 20%.
- Projects: 20%.
- Certifications: 10%.
- Profile completion: 5%.

Total: 100%.

Calculation

Score each component on a 0–100 scale.

Calculate:

Overall score =

(Resume score × 0.20) +

(Skills score × 0.25) +

(Assessment score × 0.20) +

(Project score × 0.20) +

(Certification score × 0.10) +

(Profile completion score × 0.05)

Round only for presentation unless the existing project requires a
documented alternative.

Data integrity

Reuse existing CodeAxis data where available.

Examples:

- Resume score: a verified saved report or an explicit, consented
  assessment workflow.
- Skills: completed or verified skills assessments.
- Assessments: actual completed assessment results.
- Projects: verified project submissions or completed milestones.
- Certifications: verified credentials where applicable.
- Profile completion: required profile fields actually completed.

Do not treat a claimed skill as equivalent to a verified assessment.

If data is unavailable, clearly mark the component as unassessed and
define how the overall score should be handled. Do not silently assign
arbitrary full marks or zero marks without explanation.

Recommendations

Show concrete next steps.

Examples:

- Complete a relevant project.
- Take a Python assessment.
- Improve resume evidence.
- Complete required profile fields.
- Practice weak technical topics.

Calculate potential score improvements from the actual scoring model.

Do not award arbitrary bonus points on top of the weighted score.

Recalculate the score when qualifying evidence changes.

Clearly state that the score measures preparation according to CodeAxis
criteria and does not guarantee an internship.

Require authentication to view personal readiness results.

Never allow one student to view or alter another student’s data.

---

10. Tool Five: CGPA and Percentage Calculator

This tool should be fully usable without login or an external AI
service.

Required calculators

- CGPA to percentage.
- Percentage to CGPA when the relevant formula is known.
- Semester GPA/SGPA calculation.
- Overall CGPA calculation.
- Target CGPA calculator.

Requirements

- Support decimal values.
- Validate inputs and reject invalid ranges.
- Explain the selected formula.
- Support credit-weighted calculations when appropriate.
- Allow users to select or enter an institution-specific conversion
  rule.
- Do not assume a universal CGPA-to-percentage formula.
- Clearly distinguish semester GPA from cumulative CGPA.
- Explain any assumptions about grading scales and credits.

Use ordinary Python calculations and client-side presentation where
appropriate.

Do not require an AI model for arithmetic.

Create a useful, public landing page for each distinct calculator if it
provides genuinely different functionality and search intent.

---

11. AI API and Provider Architecture

Mandatory requirement: no API key required initially

All five tools must work in their basic form without any external AI API
key.

Claude’s ability to write the code must not be confused with an AI
service running inside CodeAxis.

Implement:

- Deterministic ATS scoring.
- Rule-based role matching.
- Structured resume recommendations.
- Template-based career roadmaps.
- Weighted internship readiness calculations.
- Ordinary CGPA calculations.

Do not require a paid API or external AI provider for these features.

Optional future AI integration

If advanced natural-language analysis would be useful, create an
optional provider service with a clearly defined interface.

Use environment variables such as:

AI_PROVIDER=none

AI_API_KEY=

AI_MODEL=

These are configuration examples; follow the existing settings and
environment-variable conventions in the repository.

Requirements:

- When the provider is disabled or no key is configured, use the
  rules-based fallback.
- Never hardcode API keys.
- Never expose API keys in templates or browser JavaScript.
- Use timeouts and handle rate limits and provider failures.
- Do not make an AI call simply to render the tools landing page.
- Make provider-specific code replaceable.
- Test the provider integration with mocked API responses.
- Keep the basic application usable if an external provider is
  unavailable.

Before sending resume text to an external provider, clearly disclose the
processing and obtain any required user consent.

Do not send resume content by default.

Check the chosen provider’s current data-retention and training terms
before enabling resume processing in production.

Do not claim that an API provider is free forever or that its free tier
has unlimited usage.

---

12. Privacy-First Resume Processing

Privacy is a core requirement, not an optional enhancement.

Guest scans

For anonymous visitors:

- Process the resume temporarily.
- Do not store the uploaded file in PostgreSQL.
- Do not save extracted resume text.
- Do not create permanent guest resume records.
- Do not permanently save the report.
- Clean up temporary files even when parsing, scoring, or rendering
  fails.
- Avoid placing sensitive information in logs, error messages,
  analytics, or tracing systems.

Registered users

Saving a report must be an explicit choice.

Where possible, save the derived report without retaining the original
resume file.

Explain what information will be saved and why.

Use strict ownership checks and secure access controls.

Provide an appropriate report-deletion mechanism if saved reports are
supported.

Define a retention policy for saved reports.

Additional security

- Validate file extensions and file signatures.
- Enforce file-size limits.
- Handle malicious or malformed documents safely.
- Restrict file parsing resources and processing time.
- Prevent path traversal and unsafe file access.
- Apply rate limiting to public upload endpoints.
- Protect against CSRF and cross-user data access.
- Never execute uploaded files or code.
- Do not assume that deleting a database row removes copies from logs,
  backups, or external services.
- Keep upload storage outside public static and media paths.
- Avoid retaining uploaded files in backups.
- Document any residual temporary storage and cleanup limitations.

Prefer in-memory processing when practical, but do not create an
implementation that exhausts memory under concurrent requests.

---

13. SEO and Organic Traffic

Make public tool landing pages indexable where appropriate.

Provide:

- Unique page titles.
- Useful meta descriptions.
- Canonical URLs.
- Descriptive headings.
- Helpful instructions.
- Real examples.
- Useful FAQs.
- Internal links between relevant tools.
- Links to relevant CodeAxis programs when appropriate.

Potential pages include:

- /tools/cgpa-to-percentage/
- /tools/percentage-to-cgpa/
- /tools/semester-cgpa-calculator/
- /tools/target-cgpa-calculator/
- /tools/ats-resume-checker/
- /tools/career-roadmap-generator/

Follow the actual URL conventions discovered during the audit.

Avoid duplicate, thin, automatically generated pages that offer no
additional value.

Do not index private reports, personal resumes, account-specific
results, or private roadmaps.

Never include resume content or personal information in page metadata or
public URLs.

Do not promise specific search rankings or traffic volumes.

---

14. CodeAxis Conversion Integration

Integrate program recommendations with the existing CodeAxis program and
offer system.

Requirements:

- Read actual configured programs.
- Use existing prices and eligibility rules.
- Respect offer start dates, expiry dates, publication status, and
  eligibility.
- Do not hardcode example prices or discounts.
- Do not invent programs that are not configured.
- Link to the actual program details or enrollment page using Django
  URL reversing.
- Use relevant skill gaps to explain why a program may help.
- Show useful free next steps even when no program matches.
- Keep recommendations informative rather than manipulative.

Do not alter existing enrollment, payment, or offer business logic for
the purpose of promoting tools.

The new suite must not grant enrollment, payment, or certification
privileges.

---

15. Database and Migrations

Inspect the current schema before adding models.

Reuse existing User, StudentProfile, Program, Offer, Assessment,
Project, and Certification models as appropriate.

Do not create duplicate models for concepts already represented in
CodeAxis.

Avoid persistent guest upload records.

If saved reports or roadmaps require new models:

- Define clear ownership relationships.
- Add appropriate database constraints and indexes.
- Protect private data.
- Provide deletion and retention behavior.
- Add tests for ownership and permissions.

Create and review migrations carefully.

Never drop or rename existing columns or tables unnecessarily.

Do not delete production data or run destructive database commands.

Do not change existing models merely for architectural neatness when a
safe integration layer would suffice.

---

16. Testing Requirements

Write meaningful automated tests.

Landing page and navbar

- Public visitors can access /ai-tools/.
- The navbar link resolves correctly.
- Every tool card points to a working URL.
- Existing navbar links remain functional.
- Existing role-based navigation remains unchanged.

ATS checker

- Valid PDF and DOCX processing.
- Unsupported file rejection.
- Malformed file handling.
- Oversized upload rejection.
- Empty document handling.
- Correct scoring calculations.
- Guest scans do not create permanent resume records.
- Temporary files are cleaned up on success and failure.
- Reports are not leaked between users.

Resume analyzer

- Every supported target role.
- Missing skill detection.
- Job-description matching.
- Stable score normalization.
- Star-priority rules.
- No fabricated program or offer recommendations.
- Graceful fallback when no AI provider is configured.

Career roadmap

- Different levels and target roles.
- Available study-time validation.
- Correct roadmap stages.
- Guest preview.
- Private saved roadmaps.
- Accurate program links.

Internship readiness

- Exact weight calculations.
- Boundary conditions.
- Missing assessment data.
- Verified versus unverified information.
- Recalculation after qualifying changes.
- Cross-user access protection.

CGPA tools

- Decimal values.
- Invalid input.
- Boundary conditions.
- Institution-specific conversion formulas.
- Credit-weighted calculations.
- Target CGPA edge cases.

Regression testing

Run the new tests first, then the existing project test suite.

Do not remove, skip, or weaken existing tests to make the suite pass.

Do not claim that tests pass unless they have actually run successfully.

Report any pre-existing failures separately from newly introduced
failures.

---

17. Implementation Order

Implement in the following sequence.

Phase 1: Audit and landing page

- Audit the repository.
- Document the implementation plan.
- Create the isolated app or modules.
- Add the navbar link.
- Build the public AI Tools landing page.
- Verify the existing UI remains intact.

Phase 2: ATS Resume Checker

- Secure document upload.
- Temporary text extraction.
- Deterministic scoring.
- Results page.
- Guest privacy and cleanup.
- Automated tests.

Phase 3: AI Resume Analyzer

- Role profiles.
- Skill mapping.
- Resume analysis.
- Project and certification recommendations.
- Star-priority recommendations.
- CodeAxis program matching.
- Optional AI provider interface.

Phase 4: Career Roadmap Generator

- Structured role roadmaps.
- Study-time adaptation.
- Guest preview.
- Optional authenticated saving and progress tracking.

Phase 5: Internship Readiness

- Integrate existing verified student data.
- Implement the weighted scoring engine.
- Display improvement recommendations.
- Add ownership and permission tests.

Phase 6: CGPA Calculator Suite

- Conversion calculators.
- Semester and cumulative GPA calculations.
- Target CGPA calculations.
- Validation and SEO landing pages.

Phase 7: Final security and regression review

- Run automated tests.
- Review all changed files.
- Check dependencies.
- Review privacy and file-cleanup behavior.
- Verify all URLs and templates.
- Confirm existing features still work.
- Document deployment and environment setup.

Complete each phase before proceeding to the next. Fix failures before
building additional layers on top.

---

18. Final Acceptance Criteria

The work is complete only when:

1.  The existing navbar contains a working AI Tools link.
2.  The AI Tools landing page displays all five tools as responsive
    cards.
3.  Each card opens a working, dedicated tool page.
4.  Public tools are usable without login as specified.
5.  Guest resume scans do not persist uploaded files, extracted text, or
    reports.
6.  The basic tools work without an external AI API key.
7.  An optional AI provider can be enabled through server-side
    environment configuration.
8.  Internship readiness uses transparent, verified data and the
    specified weights.
9.  Program recommendations use actual configured CodeAxis records.
10. Private reports and roadmaps cannot be accessed by other users.
11. SEO metadata is appropriate and personal reports remain private.
12. Automated tests cover the new functionality and security-sensitive
    paths.
13. Existing CodeAxis features, migrations, payments, enrollment flows,
    and UI remain intact.
14. Documentation explains setup, environment variables, migrations,
    testing, limitations, and future AI integration.

At completion, provide:

- A concise summary of the implementation.
- The actual files created and modified.
- The URLs of all new pages.
- Any migrations created.
- Dependencies added and why.
- Tests executed and their actual results.
- Any outstanding security, deployment, or configuration requirements.
- A clear statement of whether the system currently requires any
  external AI API key.

Do not claim a feature is implemented unless the code and tests support
that claim.

Start with the repository audit and then implement the feature suite
carefully without disrupting existing CodeAxis functionality.

---

19. Project-Wide Performance and Fast Loading Requirements

Performance optimization applies to the entire existing CodeAxis
application and every new AI Tools page. The goal is the fastest
practical experience for both first-time visitors and returning users,
without breaking existing functionality.

Requirements

- Audit current performance before changing code. Record the Git
  status and preserve all uncommitted changes.
- Measure server response time separately from browser rendering time.
  Identify real bottlenecks before optimizing.
- Inspect slow Django views, N+1 ORM queries, unnecessary database
  calls, missing justified indexes, duplicate requests, oversized
  images/assets, render-blocking CSS/JavaScript, and expensive
  repeated computations.
- Optimize Django ORM queries using select_related() and
  prefetch_related() where appropriate; paginate large tables and
  avoid loading unused fields or entire datasets.
- Use caching only where suitable, with correct invalidation. Never
  publicly cache private user data, personalized dashboards, resume
  reports, or role-protected content.
- Optimize CSS, JavaScript, images, fonts, compression, static-file
  serving, and browser cache headers while preserving the current
  CodeAxis design and responsive behavior.
- Optimize first-time visits as well as repeat visits. Do not rely
  solely on browser caching; keep critical HTML/CSS lightweight and
  avoid unnecessary requests before showing useful content.
- Keep the AI Tools landing page lightweight. Do not initialize an AI
  provider or make an external AI API call just to render a page.
- Do not sacrifice security, privacy, accessibility, database
  integrity, or correct business logic for speed.
- Avoid unnecessary dependencies, infrastructure, rewrites, or
  destructive operations. Introduce Redis, Celery, a CDN, or other
  infrastructure only when justified by measured needs and the
  deployment environment.
- Use local profiling tools such as Django Debug Toolbar where
  appropriate, and production-safe tools for deployed measurements.
- Compare before-and-after results under a documented test setup. Test
  important public pages, login, student dashboards, management pages,
  program pages, and AI Tools pages using realistic data.
- Treat these as targets, not guarantees: common server-rendered pages
  p95 under 500 ms where practical; Core Web Vitals targets of LCP ≤
  2.5 seconds, INP ≤ 200 ms, and CLS ≤ 0.1 on representative
  production visits. Measure first visits separately from repeat
  visits.
- Run relevant automated tests and the existing regression suite after
  changes. Report actual measurements, changed files, test results,
  and remaining bottlenecks. Never claim millisecond loading or a
  target achieved without evidence.

Make small, evidence-based improvements and preserve existing features,
authentication, permissions, payment/enrollment workflows, and
uncommitted user changes.
