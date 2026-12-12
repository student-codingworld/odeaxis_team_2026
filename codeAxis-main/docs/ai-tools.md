# AI Tools Suite

CodeAxis AI Tools (`ai_tools` app) provides five student-facing tools
mounted at `/ai-tools/`. All tools work without an external AI API key;
every score is produced by deterministic, documented rules engines.

## Tools and URLs

| Tool | URL | Access |
| --- | --- | --- |
| Landing page | `/ai-tools/` | Public |
| ATS Resume Checker | `/ai-tools/ats-resume-checker/` | Public, rate-limited |
| AI Resume Analyzer | `/ai-tools/resume-analyzer/` | Public |
| Career Roadmap Generator | `/ai-tools/career-roadmap/` | Public preview; save requires login |
| Saved roadmaps | `/ai-tools/career-roadmap/mine/` | Owner-only (`login_required`) |
| Internship Readiness Score | `/ai-tools/internship-readiness/` | Students only (403 for other roles) |
| CGPA Calculator hub | `/ai-tools/cgpa-calculator/` | Public |
| CGPA to percentage | `/ai-tools/cgpa-calculator/cgpa-to-percentage/` | Public |
| Percentage to CGPA | `/ai-tools/cgpa-calculator/percentage-to-cgpa/` | Public |
| Semester GPA (SGPA) | `/ai-tools/cgpa-calculator/semester-gpa/` | Public |
| Overall CGPA | `/ai-tools/cgpa-calculator/overall-cgpa/` | Public |
| Target CGPA planner | `/ai-tools/cgpa-calculator/target-cgpa/` | Public |

## Setup

1. Install dependencies (already pinned in `requirements.txt`):

   ```bash
   pip install -r requirements.txt
   ```

   New dependencies added for this suite: `pypdf` (PDF text extraction)
   and `python-docx` (DOCX extraction). Both are pure Python.

2. Register the app (already done in `config/settings/base.py`):

   ```python
   INSTALLED_APPS = [..., "ai_tools"]
   ```

3. Mount the URLs (already done in `config/urls.py`):

   ```python
   path("ai-tools/", include("ai_tools.urls")),
   ```

4. Apply migrations (one migration, for saved roadmaps only):

   ```bash
   python manage.py migrate
   ```

## Environment variables

All are optional; defaults make every tool fully functional.

| Variable | Default | Purpose |
| --- | --- | --- |
| `AI_TOOLS_UPLOAD_MAX_BYTES` | `5242880` (5 MB) | Max size for public resume uploads |
| `AI_TOOLS_UPLOAD_RATE_LIMIT` | `10` | Uploads allowed per IP per hour (ATS checker) |
| `AI_PROVIDER` | `none` | External AI provider selection; `none` = rules engines only |
| `AI_API_KEY` | empty | Server-side API key for the optional AI provider. Never sent to the browser or logged |
| `AI_MODEL` | empty | Model name for the optional AI provider |

Secrets stay server-side in the environment; nothing in this suite is
hard-coded.

## Migrations

- `ai_tools.0001_initial` - creates `ai_tools.SavedRoadmap` (owner FK
  with cascade, JSON snapshot of the generated roadmap, completed-stage
  tracking, `noindex` private pages). Guest tools create no rows.
- Guest resume scans (ATS checker and resume analyzer) never write
  uploads, extracted text, scores or reports anywhere - no files, no
  media storage, no session or database records.

## Testing

```bash
python manage.py check
python manage.py makemigrations --check
python manage.py test ai_tools --keepdb
python manage.py test --keepdb          # full regression suite
```

Test files: `ai_tools/tests/test_landing.py`, `test_ats_checker.py`,
`test_resume_analyzer.py`, `test_roadmap.py`, `test_readiness.py`,
`test_cgpa.py`. The suite covers public access, permission boundaries
(login redirects, student-only readiness, owner-only roadmap access),
validation errors, exact score/formula calculations, and meta SEO tags.

## How scoring works (no AI key required)

- **ATS Resume Checker** - six weighted components: ATS compatibility
  0.20, formatting 0.15, skills 0.25, keywords 0.15, experience 0.15,
  education 0.10. Labelled a CodeAxis estimate, not an employer ATS
  score.
- **Resume Analyzer** - role matching against five role profiles,
  star-priority formula (`importance*2 + gap_severity*2 + actionable +
  JD-relevant`, thresholds 5/4/3/2), program matching from live
  `Program` records only (falls back to free next steps when nothing
  is configured - never fabricates program names).
- **Career Roadmap** - five role templates with level-based stage
  skipping (0/1/2) and study-time scaling (15-600 min/day).
- **Internship Readiness** - weights: resume 0.20, skills 0.25,
  assessments 0.20, projects 0.20, certifications 0.10, profile
  completion 0.05. Only verified CodeAxis data is used; components
  without evidence are excluded and the remaining weight is
  re-normalised (no silent zeros). Resume stays unassessed until a
  consented storage workflow exists.
- **CGPA suite** - exact `Decimal` math with selectable institution
  conversion rules; credit-weighted SGPA/CGPA; honest target-CGPA notes
  when a goal is unreachable or already exceeded.

## Limitations

- Resume parsing supports PDF and DOCX only; scanned/image-only PDFs
  yield no text and are reported with a parsing warning.
- Extracted resume text is capped at 100,000 characters.
- Program recommendations depend on what administrators have actually
  configured; with no active programs the tools suggest free next steps
  instead of inventing offers.
- CGPA conversion formulas vary by institution - the tools present
  presets and custom options rather than asserting one universal rule.
- Readiness "resume" component is unassessed by design (guest scans are
  not stored), so its weight is excluded from the overall score.
- The external AI provider interface (`ai_tools.services.ai_provider`)
  is a disabled-by-default seam; no tool calls a remote model today.

## Future AI integration

Set `AI_PROVIDER`, `AI_API_KEY` and `AI_MODEL` in the environment to
enable an external provider for enhanced analysis. The rules engines
remain the fallback, keys never reach the client, and no tool currently
requires a key to function.
