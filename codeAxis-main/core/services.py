"""Reusable public-site services (live platform figures, no hard-coded data)."""
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

logger = logging.getLogger(__name__)


def open_campaigns_qs(now=None):
    """Campaigns that are publicly visible right now."""
    from campaigns.models import InternshipCampaign

    now = now or timezone.now()
    return InternshipCampaign.objects.filter(
        is_published=True,
        is_cancelled=False,
        display_start__lte=now,
        display_end__gte=now,
    )


def home_stats() -> dict:
    """Real, database-derived figures for the public landing page.

    Every number is counted from live data at render time - nothing is
    hard-coded and nothing is estimated.
    """
    from certificates.models import Certificate
    from programs.models import Program

    return {
        "published_programs": Program.objects.filter(is_active=True).count(),
        "open_campaigns": open_campaigns_qs().count(),
        "issued_certificates": Certificate.objects.count(),
    }


def home_context() -> dict:
    """Full context for the landing page: live figures + featured content.

    Counts are grouped under ``stats`` so the campaign list can use the
    ``open_campaigns`` key for its rows.
    """
    from programs.models import Program

    return {
        "stats": home_stats(),
        "featured_programs": Program.objects.filter(is_active=True).select_related(
            "branch"
        )[:6],
        "open_campaigns": list(
            open_campaigns_qs().order_by("-display_start")[:3]
        ),
    }


def send_contact_reply(query, reply: str) -> bool:
    """Deliver an administrator's response using the configured Django backend."""
    subject = query.subject.replace("\r", " ").replace("\n", " ").strip()
    if not subject:
        subject = "your CodeAxis query"
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"

    body = (
        f"Hello {query.name},\n\n"
        f"{reply.strip()}\n\n"
        "Regards,\n"
        "CodeAxis"
    )
    try:
        sent_count = send_mail(
            subject=subject,
            message=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[query.email],
            fail_silently=False,
        )
    except Exception:
        logger.exception("Reply delivery failed for contact query id=%s.", query.pk)
        return False

    if sent_count != 1:
        logger.error(
            "Email backend did not confirm reply delivery for contact query id=%s.",
            query.pk,
        )
        return False
    return True
