"""Certificate rendering: one PIL layout produces the JPG (and the QR
PNG), and ReportLab embeds that JPG into a one-page PDF so both formats
match exactly. No external document converters are required."""
import io
import os
import re

import qrcode
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")

FONT_CANDIDATES_REGULAR = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
)
FONT_CANDIDATES_BOLD = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)

# ~150 DPI A4.
LANDSCAPE_SIZE = (1754, 1240)
PORTRAIT_SIZE = (1240, 1754)


def resolve_placeholders(text: str, context: dict) -> str:
    """Replace {{token}} occurrences; unknown tokens become empty strings
    so a bad template can never break rendering of an issued certificate."""

    def _sub(match):
        return str(context.get(match.group(1), ""))

    return PLACEHOLDER_RE.sub(_sub, text or "")


def _font(size: int, bold: bool = False):
    candidates = FONT_CANDIDATES_BOLD if bold else FONT_CANDIDATES_REGULAR
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def _hex_color(value: str, fallback: str = "#000000") -> str:
    value = (value or "").strip()
    if re.fullmatch(r"#?[0-9A-Fa-f]{6}", value):
        return value if value.startswith("#") else f"#{value}"
    return fallback


def _open_image(filefield):
    if not filefield:
        return None
    try:
        filefield.open("rb")
        image = Image.open(filefield).convert("RGBA")
        return image
    except Exception:
        return None
    finally:
        try:
            filefield.close()
        except Exception:
            pass


def _cover(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Resize-and-crop to exactly cover ``size``."""
    target_w, target_h = size
    ratio = max(target_w / image.width, target_h / image.height)
    resized = image.resize(
        (round(image.width * ratio), round(image.height * ratio)),
        Image.LANCZOS,
    )
    left = (resized.width - target_w) // 2
    top = (resized.height - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def _wrap(draw, text: str, font, max_width: int) -> list[str]:
    words = (text or "").split()
    if not words:
        return []
    lines, current = [], words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if draw.textlength(candidate, font=font) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _draw_centered(draw, text: str, font, y: int, fill: str, width: int) -> int:
    if not text:
        return y
    draw.text((width / 2, y), text, font=font, fill=fill, anchor="ma")
    return y + font.size + 10


def _fit_font(draw, text: str, max_width: int, size: int, *, bold: bool = False):
    while size > 20:
        font = _font(size, bold=bold)
        if draw.textlength(text, font=font) <= max_width:
            return font
        size -= 2
    return _font(size, bold=bold)


def make_qr_png_bytes(url: str) -> bytes:
    image = qrcode.make(url or "https://example.com/verify-certificate/")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def render_certificate_image(
    *,
    template,
    context: dict,
    logo=None,
    background=None,
    signature=None,
    qr_png_bytes: bytes | None = None,
) -> Image.Image:
    """Render the certificate layout onto a PIL image."""
    if template.page_orientation == template.Orientation.PORTRAIT:
        width, height = PORTRAIT_SIZE
    else:
        width, height = LANDSCAPE_SIZE

    background_image = _open_image(background or template.background_image)
    if background_image is not None:
        base = _cover(background_image, (width, height)).convert("RGB")
    else:
        base = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(base)

    primary = _hex_color(template.primary_color, "#0B2545")
    secondary = _hex_color(template.secondary_color, "#1B4F91")
    text_color = _hex_color(template.text_color, "#1A1A2E")

    gold = "#B58A3A"
    margin = max(90, width // 17)
    content_width = width - 2 * margin
    footer_top = height - 330

    draw.rectangle([24, 24, width - 24, height - 24], outline=primary, width=6)
    draw.rectangle([42, 42, width - 42, height - 42], outline=gold, width=2)
    for x1, x2 in ((58, 112), (width - 112, width - 58)):
        draw.line((x1, 58, x2, 58), fill=gold, width=4)
        draw.line((x1, height - 58, x2, height - 58), fill=gold, width=4)
    draw.line((margin, footer_top, width - margin, footer_top), fill=gold, width=2)

    y = 78
    organization = resolve_placeholders(template.organization_name, context).strip()
    y = _draw_centered(
        draw, organization.upper(), _fit_font(draw, organization.upper(), content_width, 30, bold=True),
        y, primary, width
    )

    logo_image = _open_image(logo or template.logo)
    if logo_image is not None:
        max_logo_h = 68
        ratio = max_logo_h / logo_image.height
        logo_image = logo_image.resize(
            (round(logo_image.width * ratio), max_logo_h), Image.LANCZOS
        )
        base.paste(
            logo_image,
            ((width - logo_image.width) // 2, y),
            logo_image if logo_image.mode == "RGBA" else None,
        )
        y += max_logo_h + 8

    title = resolve_placeholders(template.title, context).strip()
    title_font = _fit_font(draw, title, content_width, 64, bold=True)
    y = _draw_centered(draw, title, title_font, y + 8, primary, width)
    draw.line((width * 0.38, y - 1, width * 0.62, y - 1), fill=gold, width=3)

    subtitle = resolve_placeholders(template.subtitle, context).strip()
    y = _draw_centered(draw, subtitle, _font(30), y + 3, secondary, width)
    y = _draw_centered(
        draw, "This is to certify that", _font(24), y + 2, text_color, width
    )

    student_name = resolve_placeholders(context.get("student_name", ""), context).strip()
    student_font = _fit_font(draw, student_name, content_width, 54, bold=True)
    y = _draw_centered(draw, student_name, student_font, y, primary, width)

    body = resolve_placeholders(template.body_text, context).strip()
    body_has_college = "{{college_name}}" in (template.body_text or "")
    if context.get("college_name") and not body_has_college:
        y = _draw_centered(
            draw,
            f"a student of {context['college_name']},",
            _fit_font(draw, f"a student of {context['college_name']},", content_width, 22),
            y,
            secondary,
            width,
        )

    if body:
        body_font = _font(23)
        body_lines = _wrap(draw, body, body_font, content_width)
        line_height = body_font.size + 7
        if y + len(body_lines) * line_height > footer_top - 28:
            body_font = _font(20)
            body_lines = _wrap(draw, body, body_font, content_width)
            line_height = body_font.size + 6
        if y + len(body_lines) * line_height > footer_top - 20:
            raise ValueError("Certificate text does not fit in the available page area.")
        for line in body_lines:
            draw.text((width / 2, y), line, font=body_font, fill=text_color, anchor="ma")
            y += line_height
        y += 8

    detail_font = _font(21)
    details = (
        (template.show_program, "program_name", context.get("program_name", "")),
        (template.show_campaign, "campaign_name", context.get("campaign_name", "")),
        (template.show_batch, "batch_name", context.get("batch_name", "")),
        (
            template.show_duration,
            "duration",
            f"Duration: {context.get('duration', '')}" if context.get("duration") else "",
        ),
        (
            template.show_score,
            "score",
            f"Score: {context.get('score', '')}%" if context.get("score") else "",
        ),
    )
    body_tokens = set(PLACEHOLDER_RE.findall(template.body_text or ""))
    for enabled, token, text in details:
        if enabled and text and token not in body_tokens and y + detail_font.size < footer_top - 12:
            y = _draw_centered(draw, text, detail_font, y, secondary, width)

    small = _font(19)
    info_x = width / 2
    info_y = footer_top + 28
    if template.show_issue_date and context.get("issue_date"):
        issue_text = f"Date of Issue: {context['issue_date']}"
        draw.text((info_x, info_y), issue_text, font=small, fill=text_color, anchor="ma")
        info_y += 29
    if template.show_certificate_id and context.get("certificate_number"):
        number_text = f"Certificate ID: {context['certificate_number']}"
        draw.text((info_x, info_y), number_text, font=_font(20, bold=True), fill=primary, anchor="ma")

    # Keep the verification code on the right, separate from the signatory.
    if template.show_qr and qr_png_bytes:
        qr_image = Image.open(io.BytesIO(qr_png_bytes)).convert("RGBA")
        qr_size = min(142, max(96, height // 10))
        qr_image = qr_image.resize((qr_size, qr_size), Image.LANCZOS)
        qr_x = width - margin - qr_size
        qr_y = footer_top + 34
        base.paste(qr_image, (qr_x, qr_y), qr_image)
        draw.text(
            (qr_x + qr_size / 2, qr_y + qr_size + 5),
            "Verify certificate",
            font=_font(16),
            fill=text_color,
            anchor="ma",
        )

    # Signatory details are kept on the left of the footer.
    left_x = margin
    sig_image = _open_image(signature or template.signature_image)
    sig_y = footer_top + 43
    if sig_image is not None:
        max_sig_h = 70
        ratio = max_sig_h / sig_image.height
        sig_image = sig_image.resize(
            (round(sig_image.width * ratio), max_sig_h), Image.LANCZOS
        )
        base.paste(
            sig_image,
            (left_x, sig_y),
            sig_image if sig_image.mode == "RGBA" else None,
        )
        sig_y += max_sig_h + 3
    else:
        sig_y += 28
    if template.signatory_name:
        draw.text(
            (left_x, sig_y),
            template.signatory_name,
            font=_fit_font(draw, template.signatory_name, width // 3, 22, bold=True),
            fill=text_color,
        )
        sig_y += 27
    if template.signatory_designation:
        draw.text(
            (left_x, sig_y),
            template.signatory_designation,
            font=_fit_font(draw, template.signatory_designation, width // 3, 19),
            fill=text_color,
        )
        sig_y += 24
    draw.text((left_x, sig_y), organization, font=_font(18, bold=True), fill=primary)

    footer = resolve_placeholders(template.footer_text, context).strip()
    if footer:
        draw.text(
            (width / 2, height - 76),
            footer,
            font=_fit_font(draw, footer, content_width, 18),
            fill=text_color,
            anchor="ma",
        )

    return base


def render_certificate_files(
    *, template, context: dict
) -> tuple[bytes, bytes, bytes]:
    """Render the certificate. Returns (pdf_bytes, jpg_bytes, qr_png_bytes)."""
    verification_url = context.get("verification_url", "")
    qr_png_bytes = make_qr_png_bytes(verification_url)
    image = render_certificate_image(
        template=template, context=context, qr_png_bytes=qr_png_bytes
    )

    jpg_buffer = io.BytesIO()
    image.convert("RGB").save(jpg_buffer, format="JPEG", quality=90)
    jpg_bytes = jpg_buffer.getvalue()

    page_size = (
        landscape(A4)
        if template.page_orientation == template.Orientation.LANDSCAPE
        else A4
    )
    pdf_buffer = io.BytesIO()
    pdf_canvas = canvas.Canvas(pdf_buffer, pagesize=page_size)
    pdf_canvas.drawImage(
        ImageReader(io.BytesIO(jpg_bytes)),
        0,
        0,
        width=page_size[0],
        height=page_size[1],
    )
    pdf_canvas.showPage()
    pdf_canvas.save()
    pdf_bytes = pdf_buffer.getvalue()

    return pdf_bytes, jpg_bytes, qr_png_bytes
