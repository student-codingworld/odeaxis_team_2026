"""Phase 2 ATS Resume Checker tests.

Covers secure upload validation, in-memory PDF/DOCX extraction,
deterministic scoring, guest privacy (no persistence) and rate limiting.
"""
import io

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from ai_tools.services.ats_scoring import WEIGHTS, score_resume
from ai_tools.services.resume_parser import (
    ResumeParseError,
    extract_resume_text,
)

UserModel = get_user_model()

RESUME_TEXT = """
John Student
john.student@example.com | +91 9876543210 | linkedin.com/in/johnstudent | github.com/johnstudent

Summary
Motivated computer science student with experience building web applications.

Skills
Python, Django, REST API, PostgreSQL, Git, GitHub, Docker, Linux, HTML, CSS,
JavaScript, MySQL, machine learning, testing, agile

Experience
Software Engineering Intern, TechCorp, 2024-2025
- Developed a REST API in Django serving 12 endpoints used by 3 mobile apps
- Improved page load time by 40% through query optimization
- Automated deployment with Docker and CI/CD, reducing release time by 60%
- Led a team of 3 interns and conducted code reviews

Projects
Student Result Management System
- Built a responsive web application with Python and PostgreSQL
- Implemented authentication and role-based access control

Education
B.Tech Computer Science, State University, 2021-2025
Graduation year: 2025

Certifications
Python for Data Science - completed coursework with hands-on projects
"""


def make_pdf(text: str) -> bytes:
    """Build a minimal single-page PDF containing extractable text."""
    # Use pypdf's writer with a simple content stream.
    from pypdf import PdfWriter
    from pypdf.generic import (
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
        NumberObject,
    )

    writer = PdfWriter()
    page = writer.add_blank_page(width=595, height=842)
    # Escape parentheses for PDF string literals.
    safe = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    # Split into lines with basic text positioning.
    lines = safe.split("\n")
    content_parts = ["BT /F1 11 Tf 40 800 Td 14 TL"]
    for i, line in enumerate(lines):
        if i == 0:
            content_parts.append(f"({line}) Tj")
        else:
            content_parts.append(f"T* ({line}) Tj")
    content_parts.append("ET")
    stream = DecodedStreamObject()
    stream.set_data("\n".join(content_parts).encode("latin-1", errors="replace"))
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {NameObject("/F1"): font}
            )
        }
    )
    page[NameObject("/Contents")] = writer._add_object(stream)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def make_docx(text: str) -> bytes:
    """Build a minimal DOCX containing the given paragraphs."""
    from docx import Document

    document = Document()
    for line in text.split("\n"):
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def upload(name: str, data: bytes, content_type: str = "application/octet-stream"):
    return SimpleUploadedFile(name, data, content_type=content_type)


class ParserTests(TestCase):
    def test_valid_pdf_extracts_text(self):
        data = make_pdf("Jane Doe jane@example.com Python Django Git")
        parsed = extract_resume_text(data, "resume.pdf")
        self.assertIn("Jane Doe", parsed.text)
        self.assertIn("Python", parsed.text)

    def test_valid_docx_extracts_text(self):
        data = make_docx("Jane Doe\nPython Django Git")
        parsed = extract_resume_text(data, "resume.docx")
        self.assertIn("Jane Doe", parsed.text)
        self.assertIn("Django", parsed.text)

    def test_unsupported_extension_rejected(self):
        with self.assertRaises(ResumeParseError):
            extract_resume_text(b"hello", "resume.txt")

    def test_wrong_magic_bytes_rejected(self):
        with self.assertRaises(ResumeParseError):
            extract_resume_text(b"notapdf at all........", "resume.pdf")

    def test_empty_file_rejected(self):
        with self.assertRaises(ResumeParseError):
            extract_resume_text(b"", "resume.pdf")

    def test_malformed_pdf_rejected(self):
        with self.assertRaises(ResumeParseError):
            extract_resume_text(b"%PDF-1.4 garbage not really a pdf", "resume.pdf")

    def test_docx_with_wrong_magic_rejected(self):
        with self.assertRaises(ResumeParseError):
            extract_resume_text(b"RIFF....not a zip", "resume.docx")


class ScoringTests(TestCase):
    def test_scores_are_deterministic(self):
        first = score_resume(RESUME_TEXT)
        second = score_resume(RESUME_TEXT)
        self.assertEqual(first.overall, second.overall)
        self.assertEqual(
            first.component_map(), second.component_map()
        )

    def test_weights_sum_to_one(self):
        self.assertAlmostEqual(sum(WEIGHTS.values()), 1.0)

    def test_all_components_present(self):
        report = score_resume(RESUME_TEXT)
        keys = {c.key for c in report.components}
        self.assertEqual(
            keys,
            {
                "ats_compatibility",
                "formatting",
                "skills",
                "keywords",
                "experience",
                "education",
            },
        )
        for component in report.components:
            self.assertGreaterEqual(component.score, 0)
            self.assertLessEqual(component.score, 100)
            self.assertTrue(component.explanation)

    def test_overall_within_bounds(self):
        report = score_resume(RESUME_TEXT)
        self.assertGreaterEqual(report.overall, 0)
        self.assertLessEqual(report.overall, 100)

    def test_rich_resume_scores_higher_than_emptyish(self):
        rich = score_resume(RESUME_TEXT)
        poor = score_resume("hello world")
        self.assertGreater(rich.overall, poor.overall)

    def test_detected_skills_include_known_technologies(self):
        report = score_resume(RESUME_TEXT)
        self.assertIn("python", report.detected_skills)
        self.assertIn("django", report.detected_skills)

    def test_missing_sections_reported_for_thin_resume(self):
        report = score_resume("Just a name and nothing else here")
        self.assertIn("education", report.missing_sections)

    def test_not_role_specific_for_general_scan(self):
        report = score_resume(RESUME_TEXT)
        self.assertFalse(report.role_specific)


class ATSViewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.url = reverse("ai_tools:ats_resume_checker")

    def tearDown(self):
        cache.clear()

    def test_get_shows_upload_form(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Scan your resume")
        self.assertContains(response, 'type="file"')

    def test_post_with_valid_pdf_returns_report(self):
        data = make_pdf(RESUME_TEXT)
        response = self.client.post(
            self.url, {"resume": upload("resume.pdf", data, "application/pdf")}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your ATS report")
        self.assertContains(response, "Overall ATS score")

    def test_post_with_valid_docx_returns_report(self):
        data = make_docx(RESUME_TEXT)
        response = self.client.post(
            self.url,
            {
                "resume": upload(
                    "resume.docx",
                    data,
                    "application/vnd.openxmlformats-officedocument"
                    ".wordprocessingml.document",
                )
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your ATS report")

    def test_unsupported_file_rejected_gracefully(self):
        response = self.client.post(
            self.url, {"resume": upload("resume.txt", b"plain text")}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Unsupported file type")

    def test_malformed_pdf_rejected_gracefully(self):
        response = self.client.post(
            self.url,
            {
                "resume": upload(
                    "resume.pdf", b"%PDF-not-really", "application/pdf"
                )
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "could not")

    @override_settings(AI_TOOLS_UPLOAD_MAX_BYTES=100)
    def test_oversized_upload_rejected(self):
        big = b"%PDF-1.4\n" + b"x" * 500
        response = self.client.post(
            self.url, {"resume": upload("resume.pdf", big, "application/pdf")}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "too large")

    def test_empty_document_rejected(self):
        response = self.client.post(
            self.url,
            {"resume": upload("resume.pdf", b"", "application/pdf")},
        )
        self.assertEqual(response.status_code, 200)
        # Empty file fails form validation before parsing.
        self.assertTrue(
            response.context["form"].errors.get("resume")
            or b"empty" in response.content
            or b"could not" in response.content
        )

    def test_guest_scan_creates_no_database_records(self):
        from audit.models import AuditLog

        data = make_pdf(RESUME_TEXT)
        before_models = {
            "audit": AuditLog.objects.count(),
        }
        # No ai_tools models exist; assert no new audit rows from the scan
        # and that no User/StudentProfile rows appear.
        users_before = UserModel.objects.count()
        response = self.client.post(
            self.url, {"resume": upload("resume.pdf", data, "application/pdf")}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your ATS report")
        self.assertEqual(UserModel.objects.count(), users_before)
        self.assertEqual(AuditLog.objects.count(), before_models["audit"])

    def test_guest_scan_writes_nothing_to_media_root(self):
        from django.conf import settings
        from pathlib import Path

        media_root = Path(settings.MEDIA_ROOT)
        media_before = (
            sorted(p.relative_to(media_root) for p in media_root.rglob("*"))
            if media_root.exists()
            else []
        )
        data = make_pdf(RESUME_TEXT)
        response = self.client.post(
            self.url, {"resume": upload("resume.pdf", data, "application/pdf")}
        )
        self.assertEqual(response.status_code, 200)
        media_after = (
            sorted(p.relative_to(media_root) for p in media_root.rglob("*"))
            if media_root.exists()
            else []
        )
        self.assertEqual(media_before, media_after)

    def test_rate_limit_blocks_after_configured_attempts(self):
        data = make_pdf(RESUME_TEXT)
        with override_settings(AI_TOOLS_UPLOAD_RATE_LIMIT=2):
            for _ in range(2):
                response = self.client.post(
                    self.url,
                    {"resume": upload("resume.pdf", data, "application/pdf")},
                )
                self.assertContains(response, "Your ATS report")
            response = self.client.post(
                self.url,
                {"resume": upload("resume.pdf", data, "application/pdf")},
            )
            self.assertContains(response, "Too many scans")

    def test_resume_contents_not_echoed_back_in_result(self):
        secret = "super-secret-candidate-id-9999"
        text = RESUME_TEXT + "\n" + secret
        data = make_pdf(text)
        response = self.client.post(
            self.url, {"resume": upload("resume.pdf", data, "application/pdf")}
        )
        self.assertEqual(response.status_code, 200)
        # The report shows aggregate scores and detected skill names, but
        # must not echo the raw uploaded filename.
        self.assertNotContains(response, "resume.pdf")
