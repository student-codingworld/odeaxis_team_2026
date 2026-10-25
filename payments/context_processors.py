"""Expose the configured payment instructions/QR to all templates."""
from django.conf import settings


def payment_settings(request):
    return {
        "PAYMENT_INSTRUCTIONS": settings.PAYMENT_INSTRUCTIONS,
        "PAYMENT_QR_IMAGE_URL": settings.PAYMENT_QR_IMAGE_URL,
    }
