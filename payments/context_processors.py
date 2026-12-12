"""Expose the configured payment instructions/QR to all templates."""
from django.conf import settings


def payment_settings(request):
    qr_image_url = settings.PAYMENT_QR_IMAGE_URL.strip()
    if "#" in qr_image_url:
        qr_image_url = qr_image_url.split("#", maxsplit=1)[0].rstrip()

    return {
        "PAYMENT_INSTRUCTIONS": settings.PAYMENT_INSTRUCTIONS,
        "PAYMENT_QR_IMAGE_URL": qr_image_url,
    }
