"""Validated percentage-based layout configuration for PDF certificate designs."""
from collections.abc import Mapping
import math

from django.core.exceptions import ValidationError

FIELD_TOKENS = (
    "student_name",
    "program_name",
    "campaign_name",
    "batch_name",
    "duration",
    "issue_date",
    "certificate_number",
)
IMAGE_NAMES = ("logo", "signature", "qr")
TEXT_ALIGNMENTS = {"left", "center", "right"}


def default_pdf_layout():
    """Return a fresh layout: positions are percentages from top-left."""
    return {
        "fields": {
            "student_name": {
                "x": 50,
                "y": 38,
                "font_size": 34,
                "alignment": "center",
            },
            "program_name": {
                "x": 50,
                "y": 50,
                "font_size": 20,
                "alignment": "center",
            },
            "campaign_name": {
                "x": 50,
                "y": 56,
                "font_size": 16,
                "alignment": "center",
            },
            "batch_name": {
                "x": 50,
                "y": 62,
                "font_size": 16,
                "alignment": "center",
            },
            "duration": {
                "x": 50,
                "y": 68,
                "font_size": 14,
                "alignment": "center",
            },
            "issue_date": {
                "x": 50,
                "y": 78,
                "font_size": 12,
                "alignment": "center",
            },
            "certificate_number": {
                "x": 50,
                "y": 84,
                "font_size": 12,
                "alignment": "center",
            },
        },
        "images": {
            "logo": {"x": 5, "y": 5, "width": 12, "height": 12},
            "signature": {"x": 8, "y": 78, "width": 18, "height": 10},
            "qr": {"x": 82, "y": 76, "width": 12, "height": 12},
        },
    }


def validate_pdf_layout(layout):
    """Reject malformed or out-of-page positions before rendering."""
    if not isinstance(layout, Mapping):
        raise ValidationError("PDF layout must be a JSON object.")

    fields = layout.get("fields")
    images = layout.get("images")
    if not isinstance(fields, Mapping) or not isinstance(images, Mapping):
        raise ValidationError("PDF layout must define fields and images objects.")
    if set(fields) != set(FIELD_TOKENS):
        raise ValidationError("PDF layout must position every dynamic certificate field.")
    if set(images) != set(IMAGE_NAMES):
        raise ValidationError("PDF layout must define logo, signature and QR positions.")

    errors = {}
    for token in FIELD_TOKENS:
        position = fields[token]
        if not isinstance(position, Mapping):
            errors[token] = "Position settings must be an object."
            continue
        _validate_coordinate(position, "x", errors, token)
        _validate_coordinate(position, "y", errors, token)
        _validate_coordinate(
            position, "font_size", errors, token, minimum=6, maximum=96
        )
        if position.get("alignment") not in TEXT_ALIGNMENTS:
            errors[token] = "Alignment must be left, center or right."

    for image_name in IMAGE_NAMES:
        position = images[image_name]
        if not isinstance(position, Mapping):
            errors[image_name] = "Image settings must be an object."
            continue
        for coordinate in ("x", "y", "width", "height"):
            _validate_coordinate(position, coordinate, errors, image_name)
        if not errors.get(image_name):
            if (
                float(position["x"]) + float(position["width"]) > 100
                or float(position["y"]) + float(position["height"]) > 100
            ):
                errors[image_name] = "Image position and size must fit within the page."

    if errors:
        raise ValidationError(errors)


def _validate_coordinate(
    position, key, errors, group, *, minimum=0, maximum=100
):
    value = position.get(key)
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < minimum
        or value > maximum
    ):
        errors[group] = f"{key} must be a number from {minimum} to {maximum}."
