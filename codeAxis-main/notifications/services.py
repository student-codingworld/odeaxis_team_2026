"""Central email/notification service (Phase 11, spec section 17).

`emit_workflow_event` is the single entry point used by every workflow
service. It renders an active ``EmailTemplate`` when one exists (falling
back to the caller-supplied plain-text subject/message), wraps HTML in the
CodeAxis layout, attaches files (certificates, QR codes), writes an
``EmailDeliveryLog`` row and creates an in-app ``Notification``. Failures
are logged and NEVER raised so they cannot corrupt workflow state.
Administrators can retry failed deliveries from the delivery panel.
"""
import logging
import re

from django.conf import settings
from django.core.mail import EmailMessage, EmailMultiAlternatives
from django.urls import reverse
from django.utils.html import escape
from django.utils import timezone

from audit.services import log_audit

from .models import EmailDeliveryLog, EmailTemplate, Notification

logger = logging.getLogger(__name__)


class WorkflowEvent:
    """Well-known workflow email events (spec section 17)."""

    REGISTRATION_RECEIVED = "REGISTRATION_RECEIVED"
    STUDENT_ACTIVATED = "STUDENT_ACTIVATED"
    REGISTRATION_REJECTED = "REGISTRATION_REJECTED"
    ENROLLMENT_CONFIRMED = "ENROLLMENT_CONFIRMED"
    PROJECT_ALLOCATED = "PROJECT_ALLOCATED"
    PROJECT_DEADLINE_CHANGED = "PROJECT_DEADLINE_CHANGED"
    PROJECT_SUBMISSION_RECEIVED = "PROJECT_SUBMISSION_RECEIVED"
    RESUBMISSION_RECEIVED = "RESUBMISSION_RECEIVED"
    REVISION_REQUESTED = "REVISION_REQUESTED"
    PROJECT_APPROVED = "PROJECT_APPROVED"
    PROJECT_REJECTED = "PROJECT_REJECTED"
    EXAMINATION_ASSIGNED = "EXAMINATION_ASSIGNED"
    EXAMINATION_RESULT = "EXAMINATION_RESULT"
    PAYMENT_INSTRUCTIONS = "PAYMENT_INSTRUCTIONS"
    PAYMENT_PROOF_RECEIVED = "PAYMENT_PROOF_RECEIVED"
    PAYMENT_VERIFIED = "PAYMENT_VERIFIED"
    PAYMENT_REJECTED = "PAYMENT_REJECTED"
    CERTIFICATION_PAYMENT = "CERTIFICATION_PAYMENT"
    CERTIFICATE_ISSUED = "CERTIFICATE_ISSUED"
    CERTIFICATE_REVOKED = "CERTIFICATE_REVOKED"
    CERTIFICATE_REISSUED = "CERTIFICATE_REISSUED"
    TEAM_ACCOUNT_CREATED = "TEAM_ACCOUNT_CREATED"
    TEAM_ACCOUNT_OTP = "TEAM_ACCOUNT_OTP"
    PASSWORD_RESET = "PASSWORD_RESET"
    AMBASSADOR_APPLICATION_RECEIVED = "AMBASSADOR_APPLICATION_RECEIVED"
    AMBASSADOR_APPLICATION_ACTIVATED = "AMBASSADOR_APPLICATION_ACTIVATED"
    AMBASSADOR_APPLICATION_REJECTED = "AMBASSADOR_APPLICATION_REJECTED"
    AMBASSADOR_STATUS_CHANGED = "AMBASSADOR_STATUS_CHANGED"
    AMBASSADOR_REFERRAL_RECORDED = "AMBASSADOR_REFERRAL_RECORDED"
    AMBASSADOR_REWARD_CREDITED = "AMBASSADOR_REWARD_CREDITED"
    AMBASSADOR_MILESTONE_BONUS_CREDITED = "AMBASSADOR_MILESTONE_BONUS_CREDITED"
    AMBASSADOR_CERTIFICATE_ELIGIBLE = "AMBASSADOR_CERTIFICATE_ELIGIBLE"
    AMBASSADOR_CERTIFICATE_ISSUED = "AMBASSADOR_CERTIFICATE_ISSUED"
    AMBASSADOR_TIER_UPGRADED = "AMBASSADOR_TIER_UPGRADED"
    AMBASSADOR_MANUAL_ADJUSTMENT = "AMBASSADOR_MANUAL_ADJUSTMENT"
    AMBASSADOR_WITHDRAWAL_REQUESTED = "AMBASSADOR_WITHDRAWAL_REQUESTED"
    AMBASSADOR_WITHDRAWAL_STATUS_CHANGED = "AMBASSADOR_WITHDRAWAL_STATUS_CHANGED"
    AMBASSADOR_WITHDRAWAL_PAID = "AMBASSADOR_WITHDRAWAL_PAID"
    AMBASSADOR_PROGRAM_PAUSED = "AMBASSADOR_PROGRAM_PAUSED"
    AMBASSADOR_PROGRAM_ACTIVATED = "AMBASSADOR_PROGRAM_ACTIVATED"


_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")


def render_placeholders(text: str, context: dict) -> str:
    """Replace ``{{token}}`` placeholders; unknown tokens become empty."""

    def _sub(match):
        return str(context.get(match.group(1), ""))

    return _PLACEHOLDER_RE.sub(_sub, text or "")


def _wrap_html(body_html: str, subject: str) -> str:
    """Wrap a rendered HTML body in the branded email layout."""
    from django.template.loader import render_to_string

    return render_to_string(
        "notifications/email_base.html",
        {"subject": subject, "body_html": body_html},
    )


def _get_active_template(event: str) -> EmailTemplate | None:
    return EmailTemplate.objects.filter(event=event, is_active=True).first()


def _create_notification(
    event: str,
    title: str,
    message: str,
    *,
    recipient=None,
    recipient_role: str = "",
    link: str = "",
) -> Notification:
    if not recipient and not recipient_role:
        return None
    return Notification.objects.create(
        recipient=recipient,
        recipient_role=recipient_role or "",
        event=event,
        title=title,
        message=message,
        link=link,
    )


def emit_workflow_event(
    event: str,
    *,
    recipient: str,
    subject: str,
    message: str,
    context: dict | None = None,
    attachments: list | None = None,
    notification_recipient=None,
    notification_message: str | None = None,
    notification_role: str = "",
    notification_link: str = "",
    enrollment=None,
    sending_method: str = EmailDeliveryLog.SendingMethod.AUTOMATIC,
    initiated_by=None,
    request=None,
) -> bool:
    """Send a workflow email. Failures are logged and never raised so they
    cannot corrupt the workflow that triggered them.

    ``attachments`` is a list of ``(filename, content_bytes, mimetype)``
    tuples. ``context`` powers ``{{placeholder}}`` rendering in templates
    and is also used for the in-app notification message when a template
    exists. ``enrollment``/``sending_method``/``initiated_by`` are stored on
    the delivery log so notification history (e.g. certification payment
    emails) can be tracked per enrollment and per initiating administrator.
    """
    if not recipient:
        return False

    context = context or {}
    template = _get_active_template(event)

    if template:
        email_subject = render_placeholders(template.subject, context) or subject
        rendered_html_body = render_placeholders(template.html_body, context)
        text_body = (
            render_placeholders(template.text_body, context)
            if template.text_body
            else message
        )
        if not text_body.strip():
            # Derive a rough plain-text fallback from the HTML.
            text_body = _PLACEHOLDER_RE.sub(
                lambda m: str(context.get(m.group(1), "")), message
            )
        if event == WorkflowEvent.TEAM_ACCOUNT_CREATED:
            temporary_password = context.get("temporary_password")
            if temporary_password and temporary_password not in text_body:
                text_body = f"{text_body.rstrip()}\n\n{message}"
            if temporary_password and temporary_password not in rendered_html_body:
                escaped_message = "<br>".join(
                    str(escape(line)) for line in message.splitlines()
                )
                rendered_html_body = f"{rendered_html_body}<hr>{escaped_message}"
        html_body = _wrap_html(rendered_html_body, email_subject)
    else:
        email_subject = f"[CodeAxis] {subject}"
        html_body = None
        text_body = message

    notification = _create_notification(
        event,
        email_subject,
        notification_message if notification_message is not None else text_body,
        recipient=notification_recipient,
        recipient_role=notification_role,
        link=notification_link,
    )

    log = EmailDeliveryLog.objects.create(
        event=event,
        recipient=recipient,
        subject=email_subject[:255],
        status=EmailDeliveryLog.Status.PENDING,
        email_template=template,
        notification=notification,
        attachment_names=", ".join(a[0] for a in (attachments or []))[:500],
        enrollment=enrollment,
        sending_method=sending_method,
        initiated_by=initiated_by,
    )

    return _deliver(log, html_body, text_body, attachments, request=request)


def _deliver(
    log: EmailDeliveryLog,
    html_body: str | None,
    text_body: str,
    attachments: list | None,
    *,
    request=None,
) -> bool:
    """Attempt delivery for a log row. Updates the row to SENT or FAILED."""
    log.attempts += 1
    log.save(update_fields=["attempts", "updated_at"])
    try:
        if html_body:
            email = EmailMultiAlternatives(
                log.subject,
                text_body,
                settings.DEFAULT_FROM_EMAIL,
                [log.recipient],
            )
            email.attach_alternative(html_body, "text/html")
        else:
            email = EmailMessage(
                log.subject,
                text_body,
                settings.DEFAULT_FROM_EMAIL,
                [log.recipient],
            )
        for filename, content, mimetype in attachments or []:
            email.attach(filename, content, mimetype)
        email.send(fail_silently=False)
    except Exception as exc:
        log.status = EmailDeliveryLog.Status.FAILED
        log.last_error = str(exc)[:2000]
        log.save(update_fields=["status", "last_error", "updated_at"])
        logger.exception(
            "Workflow email '%s' to %s failed.", log.event, log.recipient
        )
        return False
    log.status = EmailDeliveryLog.Status.SENT
    log.sent_at = timezone.now()
    log.last_error = ""
    log.save(update_fields=["status", "sent_at", "last_error", "updated_at"])
    return True


def retry_email_delivery(
    log: EmailDeliveryLog, *, actor=None, request=None
) -> bool:
    """Retry a failed or previously-sent delivery from the admin panel.

    The original subject and attachment names are preserved. The body is
    re-rendered from the active template (if still active) or a short
    system notice is sent so no stale content is replayed blindly.
    """
    if log.event == WorkflowEvent.TEAM_ACCOUNT_OTP:
        return False

    if log.event == WorkflowEvent.CERTIFICATION_PAYMENT:
        # A certification payment email must always carry the real QR image
        # and the full payment context, so the generic empty-context
        # re-send below would produce a broken email. Re-run the complete
        # send flow instead: a new delivery row records the retry while
        # this row keeps the original failure as history.
        enrollment = log.enrollment
        if enrollment is None:
            return False
        from payments.services import (  # local import: payments imports this module
            send_certification_payment_email,
        )

        try:
            success = send_certification_payment_email(
                enrollment,
                sending_method=EmailDeliveryLog.SendingMethod.MANUAL,
                actor=actor,
                request=request,
                allow_duplicate=True,
            )
        except ValueError as exc:
            log.status = EmailDeliveryLog.Status.FAILED
            log.last_error = str(exc)[:2000]
            log.save(update_fields=["status", "last_error", "updated_at"])
            success = False
        return success

    if log.status == EmailDeliveryLog.Status.SENT and log.attempts > 0:
        # Allow manual retry of a SENT row only if explicitly requested;
        # treat as a fresh re-send with a notice body.
        pass

    log.status = EmailDeliveryLog.Status.RETRYING
    log.save(update_fields=["status", "updated_at"])

    template = _get_active_template(log.event)
    if template:
        # Re-render with empty context - placeholders become blank; the
        # recipient still receives the branded notice with the original subject.
        html_body = _wrap_html(
            render_placeholders(template.html_body, {}), log.subject
        )
        text_body = template.text_body or (
            f"This is a re-send of a previously failed CodeAxis email "
            f"({log.event}). Please contact support if you need details."
        )
    else:
        html_body = None
        text_body = (
            f"This is a re-send of a previously failed CodeAxis email "
            f"({log.event}). Please contact support if you need details."
        )

    # Attachments are not replayed (binary content is not stored); only the
    # original names are kept for audit. A fresh workflow action should be
    # used to regenerate files.
    success = _deliver(log, html_body, text_body, [], request=request)

    log_audit(
        action="EMAIL_DELIVERY_RETRIED",
        request=request,
        user=actor,
        entity=log,
        description=(
            f"Email delivery retried for event '{log.event}' to "
            f"{log.recipient}: {'sent' if success else 'failed again'}."
        ),
        old_value={"status": EmailDeliveryLog.Status.RETRYING},
        new_value={
            "status": log.status,
            "attempts": log.attempts,
            "success": success,
        },
    )
    return success


def notifications_for(user) -> "models.QuerySet":
    """Unread+read notifications visible to a user (personal + their role)."""
    from django.db.models import Q

    role = getattr(user, "role", "") or ""
    return Notification.objects.filter(
        Q(recipient=user) | (Q(recipient_role=role) & Q(recipient__isnull=True))
    )


def unread_count(user) -> int:
    return notifications_for(user).filter(is_read=False).count()


def mark_notification_read(notification: Notification, *, user) -> None:
    """Mark a notification read. Ownership is enforced server-side."""
    if notification.recipient_id and notification.recipient_id != user.pk:
        raise ValueError("You can only mark your own notifications as read.")
    if not notification.recipient_id and notification.recipient_role:
        if notification.recipient_role != getattr(user, "role", ""):
            raise ValueError("You can only mark your own notifications as read.")
    notification.is_read = True
    notification.save(update_fields=["is_read"])


def mark_all_read(user) -> int:
    updated = notifications_for(user).filter(is_read=False).update(is_read=True)
    return updated


def student_notification_link(enrollment=None, certificate=None) -> str:
    """Best-effort deep link for a student-facing notification."""
    try:
        if certificate is not None:
            return reverse("certificates:my_certificates")
        if enrollment is not None:
            return reverse("enrollments:my_enrollments")
    except Exception:
        pass
    return reverse("accounts:student_dashboard")


__all__ = [
    "WorkflowEvent",
    "emit_workflow_event",
    "retry_email_delivery",
    "notifications_for",
    "unread_count",
    "mark_notification_read",
    "mark_all_read",
    "student_notification_link",
    "EmailDeliveryLog",
    "EmailTemplate",
    "Notification",
]
