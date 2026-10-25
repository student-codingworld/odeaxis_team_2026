"""Administrator delivery panel and student notification pages (Phase 11)."""
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from accounts.permissions import RoleRequiredMixin

from .models import EmailDeliveryLog, Notification
from .services import mark_all_read, mark_notification_read, notifications_for, retry_email_delivery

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
