"""Ambassador certificate rendering.

Reuses the CodeAxis visual language (navy/gold border, centered layout,
QR verification) from ``certificates.rendering`` without depending on the
intern ``CertificateTemplate`` model.
"""
import io

from django.conf import settings

from certificates.rendering import (
    LANDSCAPE_SIZE,
    _draw_centered,
    _fit_font,
    _font,
    _hex_color,
    _wrap,
    make_qr_png_bytes,
)
from PIL import Image, ImageDraw

GOLD = "#B58A3A"
NAVY = "#0B2545"
ROYAL = "#1B4F91"
TEXT = "#1A1A2E"


def _verification_url(cert) -> str:
    base = (getattr(settings, "SITE_BASE_URL", "") or "http://localhost:8000").rstrip("/")
    return f"{base}/verify-ambassador-certificate/?code={cert.verification_code}"


def render_ambassador_certificate_image(cert) -> Image.Image:
    width, height = LANDSCAPE_SIZE
    base = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(base)

    margin = max(90, width // 17)
    content_width = width - 2 * margin
    footer_top = height - 330

    draw.rectangle([24, 24, width - 24, height - 24], outline=NAVY, width=6)
    draw.rectangle([42, 42, width - 42, height - 42], outline=GOLD, width=2)
    for x1, x2 in ((58, 112), (width - 112, width - 58)):
        draw.line((x1, 58, x2, 58), fill=GOLD, width=4)
        draw.line((x1, height - 58, x2, height - 58), fill=GOLD, width=4)
    draw.line((margin, footer_top, width - margin, footer_top), fill=GOLD, width=2)

    y = 90
    y = _draw_centered(
        draw, "CODEAXIS", _fit_font(draw, "CODEAXIS", content_width, 34, bold=True), y, NAVY, width
    )
    y = _draw_centered(draw, "Learn  Build  Grow", _font(22), y, GOLD, width)

    y = _draw_centered(
        draw,
        "CERTIFICATE OF ACHIEVEMENT",
        _fit_font(draw, "CERTIFICATE OF ACHIEVEMENT", content_width, 52, bold=True),
        y + 24,
        NAVY,
        width,
    )
    y = _draw_centered(draw, "CodeAxis Ambassador Program", _font(28), y + 4, ROYAL, width)
    draw.line((width * 0.38, y - 2, width * 0.62, y - 2), fill=GOLD, width=3)

    y = _draw_centered(draw, "This is to certify that", _font(24), y + 16, TEXT, width)
    name = cert.ambassador_name_snapshot or ""
    y = _draw_centered(
        draw, name, _fit_font(draw, name, content_width, 54, bold=True), y, NAVY, width
    )

    from ambassadors.models import AmbassadorCategory

    category_label = AmbassadorCategory(cert.category_snapshot).label
    body = (
        f"has successfully completed the CodeAxis Ambassador Program milestone "
        f"of {cert.successful_referrals_snapshot} verified student referrals "
        f"as a {category_label}."
    )
    body_font = _font(23)
    body_lines = _wrap(draw, body, body_font, content_width)
    line_height = body_font.size + 8
    for line in body_lines:
        y = _draw_centered(draw, line, body_font, y, TEXT, width)
        y += line_height - body_font.size - 10

    y = _draw_centered(
        draw,
        f"Issued on {cert.issue_date.strftime('%d %B %Y')}",
        _font(22),
        y + 14,
        ROYAL,
        width,
    )
    y = _draw_centered(draw, f"Certificate ID: {cert.certificate_number}", _font(18), y, TEXT, width)

    qr_bytes = make_qr_png_bytes(_verification_url(cert))
    qr_image = Image.open(io.BytesIO(qr_bytes)).convert("RGBA")
    qr_size = 150
    qr_image = qr_image.resize((qr_size, qr_size))
    base.paste(qr_image, (width - margin - qr_size, footer_top + 40), qr_image)

    y_sig = footer_top + 60
    draw.line((margin, y_sig + 70, margin + 280, y_sig + 70), fill=NAVY, width=2)
    draw.text((margin, y_sig + 78), "CodeAxis Team", font=_font(20, bold=True), fill=NAVY)
    draw.text((margin, y_sig + 108), "Authorised Signatory", font=_font(16), fill=TEXT)

    return base


def render_ambassador_certificate_files(cert):
    """Return (pdf_bytes, jpg_bytes, qr_png_bytes)."""
    from reportlab.lib.pagesizes import landscape
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    image = render_ambassador_certificate_image(cert)
    jpg_buffer = io.BytesIO()
    image.save(jpg_buffer, format="JPEG", quality=92)
    jpg_bytes = jpg_buffer.getvalue()

    url = _verification_url(cert)
    qr_bytes = make_qr_png_bytes(url)

    pdf_buffer = io.BytesIO()
    page = landscape((image.width, image.height))
    c = canvas.Canvas(pdf_buffer, pagesize=page)
    c.drawImage(ImageReader(io.BytesIO(jpg_bytes)), 0, 0, width=image.width, height=image.height)
    c.showPage()
    c.save()
    pdf_bytes = pdf_buffer.getvalue()

    return pdf_bytes, jpg_bytes, qr_bytes
