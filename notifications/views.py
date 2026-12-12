"""Administrator delivery panel and student notification pages (Phase 11).

Also hosts the super administrator Certification Payment Notifications
centre (payment-notification spec sections 8-9): eligibility-aware
listing, manual send/resend/retry of the certification payment email and
per-enrollment notification history.
"""
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db.models import Exists, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from accounts.permissions import RoleRequiredMixin
from certificates.models import LIVE_STATUSES, Certificate
from certificates.services import (
    PAYMENT_DUE_STATUSES,
    certification_payment_eligibility,
)
from enrollments.models import Enrollment
from examinations.models import ExamAttempt
from payments.services import send_certification_payment_email
from programs.models import Program
from projects.models import ProjectAllocation
from students.models import StudentProfile

from .models import EmailDeliveryLog, Notification
from .services import (
    WorkflowEvent,
    mark_all_read,
    mark_notification_read,
    notifications_for,
    retry_email_delivery,
)

User = get_user_model()


class DeliveryListView(RoleRequiredMixin, View):
    """Administrator panel: search, filter and retry workflow email deliveries."""

    allowed_roles = (User.Role.SUPER_ADMINISTRATOR, User.Role.ADMINISTRATOR)

    def get(self, request):
        qs = EmailDeliveryLog.objects.select_related(
            "email_template", "notification"
        )
        query = request.GET.get("q", "").strip()
        status = request.GET.get("status", "").strip()
        event = request.GET.get("event", "").strip()

        if query:
            qs = qs.filter(
                Q(recipient__icontains=query)
                | Q(subject__icontains=query)
                | Q(event__icontains=query)
            )
        if status:
            qs = qs.filter(status=status)
        if event:
            qs = qs.filter(event=event)

        from django.core.paginator import Paginator

        paginator = Paginator(qs, 25)
        page_number = request.GET.get("page")
        page_obj = paginator.get_page(page_number)

        events = (
            EmailDeliveryLog.objects.values_list("event", flat=True)
            .distinct()
            .order_by("event")
        )
        context = {
            "page_obj": page_obj,
            "query": query,
            "status": status,
            "event": event,
            "status_choices": EmailDeliveryLog.Status.choices,
            "events": events,
        }
        return render(request, "notifications/delivery_list.html", context)


class DeliveryRetryView(RoleRequiredMixin, View):
    """POST-only retry for a failed (or previously sent) delivery."""

    allowed_roles = (User.Role.SUPER_ADMINISTRATOR, User.Role.ADMINISTRATOR)

    def post(self, request, pk):
        log = get_object_or_404(EmailDeliveryLog, pk=pk)
        success = retry_email_delivery(log, actor=request.user, request=request)
        if success:
            messages.success(
                request, f"Email to {log.recipient} re-sent successfully."
            )
        else:
            messages.error(
                request,
                f"Retry failed for {log.recipient}. Check the delivery log "
                f"for the error details.",
            )
        return redirect("notifications:delivery_list")


class MyNotificationsView(RoleRequiredMixin, View):
    """Personal + role-wide notifications for the signed-in user."""

    allowed_roles = tuple(User.Role.values)

    def get(self, request):
        qs = notifications_for(request.user)
        unread = qs.filter(is_read=False).count()
        query = request.GET.get("q", "").strip()
        if query:
            qs = qs.filter(Q(title__icontains=query) | Q(message__icontains=query))
        from django.core.paginator import Paginator

        paginator = Paginator(qs, 20)
        page_number = request.GET.get("page")
        page_obj = paginator.get_page(page_number)
        return render(
            request,
            "notifications/my_notifications.html",
            {
                "page_obj": page_obj,
                "unread_count": unread,
                "query": query,
            },
        )


class MarkNotificationReadView(RoleRequiredMixin, View):
    allowed_roles = tuple(User.Role.values)

    def post(self, request, pk):
        notification = get_object_or_404(Notification, pk=pk)
        try:
            mark_notification_read(notification, user=request.user)
            messages.success(request, "Notification marked as read.")
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect("notifications:my_notifications")


class MarkAllNotificationsReadView(RoleRequiredMixin, View):
    allowed_roles = tuple(User.Role.values)

    def post(self, request):
        count = mark_all_read(request.user)
        messages.success(
            request, f"{count} notification(s) marked as read."
        )
        return redirect("notifications:my_notifications")


# --- Certification payment notifications (payment-notification spec) -------


class CertificationPaymentNotificationListView(RoleRequiredMixin, View):
    """Super administrator: students qualified for certification payment
    emails, with search, filters, notification status and per-student
    Send / Resend / Retry actions.

    Eligibility is computed server-side with the same reusable service the
    send action re-checks; only eligible students get an action button.
    """

    allowed_roles = (User.Role.SUPER_ADMINISTRATOR,)

    def get(self, request):
        base_qs = Enrollment.objects.filter(
            student__status=StudentProfile.Status.ACTIVE,
            status__in=(
                Enrollment.Status.ACTIVE,
                Enrollment.Status.COMPLETED,
            ),
        ).select_related("student__user", "batch__program", "batch")

        passed_attempts = ExamAttempt.objects.filter(
            assignment__enrollment=OuterRef("pk"), passed=True
        )
        approved_projects = ProjectAllocation.objects.filter(
            enrollment=OuterRef("pk"),
            status=ProjectAllocation.Status.APPROVED,
        )
        live_certificates = Certificate.objects.filter(
            enrollment=OuterRef("pk"), status__in=LIVE_STATUSES
        )
        event_logs = EmailDeliveryLog.objects.filter(
            event=WorkflowEvent.CERTIFICATION_PAYMENT,
            enrollment=OuterRef("pk"),
        )
        sent_logs = event_logs.filter(status=EmailDeliveryLog.Status.SENT)

        qs = base_qs.annotate(
            has_passed_exam=Exists(passed_attempts),
            has_approved_project=Exists(approved_projects),
            has_live_certificate=Exists(live_certificates),
            has_any_payment_log=Exists(event_logs),
            has_sent_payment_log=Exists(sent_logs),
            has_failed_payment_log=Exists(
                event_logs.filter(status=EmailDeliveryLog.Status.FAILED)
            ),
            payment_last_sent_at=Subquery(
                sent_logs.order_by("-sent_at").values("sent_at")[:1]
            ),
            payment_log_error=Subquery(
                event_logs.order_by("-created_at").values("last_error")[:1]
            ),
        )

        query = request.GET.get("q", "").strip()
        program = request.GET.get("program", "").strip()
        eligibility = request.GET.get("eligibility", "").strip()
        email_status = request.GET.get("email_status", "").strip()

        if query:
            qs = qs.filter(
                Q(student__full_name__icontains=query)
                | Q(student__user__email__icontains=query)
                | Q(enrollment_number__icontains=query)
            )
        if program.isdigit():
            qs = qs.filter(batch__program_id=program)

        # Mirror of certification_payment_eligibility() for DB filtering;
        # the service itself re-verifies on every send.
        eligible_filter = (
            Q(has_passed_exam=True)
            & Q(has_approved_project=True)
            & Q(has_live_certificate=False)
            & Q(payment_status__in=PAYMENT_DUE_STATUSES)
        )
        if eligibility == "eligible":
            qs = qs.filter(eligible_filter)
        elif eligibility == "ineligible":
            qs = qs.exclude(eligible_filter)

        if email_status == "sent":
            qs = qs.filter(has_sent_payment_log=True)
        elif email_status == "failed":
            qs = qs.filter(
                has_sent_payment_log=False, has_failed_payment_log=True
            )
        elif email_status == "not_sent":
            qs = qs.filter(has_any_payment_log=False)

        page_obj = Paginator(qs, 25).get_page(request.GET.get("page"))
        for enrollment in page_obj:
            enrollment.eligibility_result = certification_payment_eligibility(
                enrollment,
                project_approved=enrollment.has_approved_project,
                exam_passed=enrollment.has_passed_exam,
                live_certificate=enrollment.has_live_certificate,
            )

        program_choices = (
            Program.objects.filter(batches__enrollments__in=base_qs)
            .distinct()
            .order_by("name")
        )
        return render(
            request,
            "notifications/certification_payment_list.html",
            {
                "page_obj": page_obj,
                "enrollments": page_obj.object_list,
                "current_filters": {
                    "q": query,
                    "program": program,
                    "eligibility": eligibility,
                    "email_status": email_status,
                },
                "program_choices": program_choices,
                "eligibility_choices": (
                    ("", "All students"),
                    ("eligible", "Eligible"),
                    ("ineligible", "Not eligible"),
                ),
                "email_status_choices": (
                    ("", "Any status"),
                    ("sent", "Sent"),
                    ("failed", "Failed"),
                    ("not_sent", "Not sent"),
                ),
            },
        )


class CertificationPaymentSendView(RoleRequiredMixin, View):
    """POST-only manual send / resend / retry of the certification payment
    email to one student (super administrator only).

    The service re-validates eligibility and the QR image server-side, so
    this endpoint never trusts client-supplied recipient or amount data and
    never creates, verifies or changes a payment.
    """

    allowed_roles = (User.Role.SUPER_ADMINISTRATOR,)

    def post(self, request, pk):
        enrollment = get_object_or_404(
            Enrollment.objects.select_related("student__user", "batch__program"),
            pk=pk,
        )
        try:
            send_certification_payment_email(
                enrollment,
                sending_method=EmailDeliveryLog.SendingMethod.MANUAL,
                actor=request.user,
                request=request,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("notifications:certification_payment_list")
        messages.success(
            request,
            "Certification payment email sent successfully to "
            f"{enrollment.student.user.email}.",
        )
        return redirect("notifications:certification_payment_list")


class CertificationPaymentHistoryView(RoleRequiredMixin, View):
    """Every certification payment notification attempt for one enrollment."""

    allowed_roles = (User.Role.SUPER_ADMINISTRATOR,)

    def get(self, request, pk):
        enrollment = get_object_or_404(
            Enrollment.objects.select_related("student__user", "batch__program"),
            pk=pk,
        )
        logs = enrollment.email_delivery_logs.filter(
            event=WorkflowEvent.CERTIFICATION_PAYMENT
        ).select_related("initiated_by", "email_template")
        return render(
            request,
            "notifications/certification_payment_history.html",
            {"enrollment": enrollment, "logs": logs},
        )
