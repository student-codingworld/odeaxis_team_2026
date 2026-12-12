"""Secure in-memory resume text extraction for guest scans.

Guest uploads are never written to disk or the database. The parser
validates the extension, magic bytes and size, then extracts text from a
``BytesIO`` buffer. Encrypted or unreadable documents raise
``ResumeParseError`` with a user-safe message.
"""
from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field

MAX_TEXT_CHARS = 100_000
PDF_MAGIC = b"%PDF"
ZIP_MAGIC = b"PK"


class ResumeParseError(Exception):
    """Raised when an upload cannot be parsed; message is user-facing."""


@dataclass
class ParsedResume:
    text: str
    warnings: list[str] = field(default_factory=list)
    page_or_paragraph_count: int = 0


def _validate_extension(filename: str) -> str:
    lowered = (filename or "").lower()
    if lowered.endswith(".pdf"):
        return "pdf"
    if lowered.endswith(".docx"):
        return "docx"
    raise ResumeParseError(
        "Unsupported file type. Please upload a PDF or DOCX resume."
    )


def _validate_magic(head: bytes, kind: str) -> None:
    if kind == "pdf":
        if not head.startswith(PDF_MAGIC):
            raise ResumeParseError(
                "The file does not look like a valid PDF. "
                "It may be damaged or not a resume document."
            )
    elif kind == "docx":
        if not head.startswith(ZIP_MAGIC):
            raise ResumeParseError(
                "The file does not look like a valid DOCX document. "
                "It may be damaged or not a resume document."
            )


def _extract_pdf(data: bytes) -> ParsedResume:
    from pypdf import PdfReader

    warnings: list[str] = []
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001 - map library errors to safe text
        raise ResumeParseError(
            "The PDF could not be read. It may be password-protected, "
            "encrypted or corrupted."
        ) from exc

    if reader.is_encrypted:
        try:
            if not reader.decrypt(""):
                raise ResumeParseError(
                    "This PDF is password-protected. Please upload an "
                    "unprotected copy."
                )
        except ResumeParseError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ResumeParseError(
                "This PDF is password-protected. Please upload an "
                "unprotected copy."
            ) from exc
        warnings.append("The PDF was encrypted; an empty password was tried.")

    if len(reader.pages) == 0:
        raise ResumeParseError("The PDF contains no pages.")

    if len(reader.pages) > 30:
        warnings.append(
            "The PDF has many pages; only the first 30 pages were scanned."
        )

    parts: list[str] = []
    try:
        for page in reader.pages[:30]:
            parts.append(page.extract_text() or "")
    except Exception as exc:  # noqa: BLE001
        raise ResumeParseError(
            "Text could not be extracted from this PDF. It may be a scan "
            "without a text layer, or the file may be corrupted."
        ) from exc

    text = "\n".join(parts).strip()
    if not text:
        raise ResumeParseError(
            "No readable text was found in the PDF. Scanned image-only "
            "resumes are not supported."
        )
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS]
        warnings.append("Only the first portion of the document was analysed.")
    return ParsedResume(
        text=text,
        warnings=warnings,
        page_or_paragraph_count=len(reader.pages),
    )


def _extract_docx(data: bytes) -> ParsedResume:
    from docx import Document

    warnings: list[str] = []
    # Reject OOXML files that contain macros (never execute, just refuse).
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
            if any(name.lower().endswith("vbaproject.bin") for name in names):
                raise ResumeParseError(
                    "DOCX files with macros are not accepted. Please "
                    "re-save the document without macros."
                )
    except ResumeParseError:
        raise
    except zipfile.BadZipFile as exc:
        raise ResumeParseError(
            "The DOCX file could not be read. It may be damaged."
        ) from exc

    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise ResumeParseError(
            "The DOCX file could not be read. It may be damaged."
        ) from exc

    parts: list[str] = []
    for para in document.paragraphs:
        # Skip hyperlinks' field artefacts; take visible runs only.
        text = "".join(node.text or "" for node in para.runs if node.text)
        if not text:
            text = para.text or ""
        if text.strip():
            parts.append(text.strip())

    # Tables often hold skills or education rows; include them as lines.
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" | ".join(cells))

    if not parts:
        raise ResumeParseError(
            "No readable text was found in the DOCX document."
        )

    text = "\n".join(parts).strip()
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS]
        warnings.append("Only the first portion of the document was analysed.")
    return ParsedResume(
        text=text,
        warnings=warnings,
        page_or_paragraph_count=len(parts),
    )


def extract_resume_text(data: bytes, filename: str) -> ParsedResume:
    """Validate and extract text from an in-memory PDF or DOCX upload."""
    if not data:
        raise ResumeParseError("The uploaded file is empty.")
    kind = _validate_extension(filename)
    _validate_magic(data[:8], kind)
    if kind == "pdf":
        return _extract_pdf(data)
    return _extract_docx(data)
