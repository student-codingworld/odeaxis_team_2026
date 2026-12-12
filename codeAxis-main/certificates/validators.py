"""Validation helpers for uploaded PDF certificate backgrounds."""
from pathlib import Path

from django.core.exceptions import ValidationError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

MAX_CERTIFICATE_TEMPLATE_PDF_BYTES = 10 * 1024 * 1024
ALLOWED_PDF_CONTENT_TYPES = {"application/pdf", "application/x-pdf"}
MAX_PDF_PAGE_DIMENSION_POINTS = 1440


def validate_certificate_template_pdf(uploaded_file):
    """Accept only small, readable, single-page PDF certificate artwork."""
    if not uploaded_file:
        return

    if Path(uploaded_file.name).suffix.lower() != ".pdf":
        raise ValidationError("Upload a PDF file with a .pdf extension.")
    content_type = getattr(uploaded_file, "content_type", None)
    if content_type and content_type not in ALLOWED_PDF_CONTENT_TYPES:
        raise ValidationError("The uploaded file must have PDF MIME type.")
    if uploaded_file.size > MAX_CERTIFICATE_TEMPLATE_PDF_BYTES:
        raise ValidationError("PDF template files must be 10 MB or smaller.")

    try:
        uploaded_file.seek(0)
        if uploaded_file.read(5) != b"%PDF-":
            raise ValidationError("The uploaded file is not a valid PDF.")
        uploaded_file.seek(0)
        reader = PdfReader(uploaded_file, strict=True)
        if reader.is_encrypted:
            raise ValidationError("Encrypted PDF templates are not supported.")
        if len(reader.pages) != 1:
            raise ValidationError("PDF templates must contain exactly one page.")

        page = reader.pages[0]
        width = float(page.mediabox.width)
        height = float(page.mediabox.height)
        if (
            width <= 0
            or height <= 0
            or width > MAX_PDF_PAGE_DIMENSION_POINTS
            or height > MAX_PDF_PAGE_DIMENSION_POINTS
        ):
            raise ValidationError(
                "PDF template page dimensions must be positive and no larger "
                "than 20 inches."
            )
    except ValidationError:
        raise
    except (PdfReadError, ValueError, OSError, KeyError, TypeError) as exc:
        raise ValidationError("The uploaded PDF could not be safely read.") from exc
    finally:
        try:
            uploaded_file.seek(0)
        except (AttributeError, OSError, ValueError):
            pass
