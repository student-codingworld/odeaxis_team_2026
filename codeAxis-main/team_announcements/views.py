"""Super Administrator management views for team announcements.

Server-side authorization: only SUPER_ADMINISTRATOR may create, edit,
schedule, publish or delete announcements (RoleRequiredMixin).
The recipient dashboard feed is available to any authenticated user and
only returns announcements they are resolved to receive.
"""
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from audit.services import log_audit

from .forms import TeamAnnouncementForm
from .models import TeamAnnouncement


class SuperAdminAnnouncementMixin(RoleRequiredMixin):
    allowed_roles = (User.Role.SUPER_ADMINISTRATOR,)


class AnnouncementListView(SuperAdminAnnouncementMixin, ListView):
    model = TeamAnnouncement
    template_name = "team_announcements/announcement_list.html"
    context_object_name = "announcements"
    paginate_by = 20

    def get_queryset(self):
        from .services import refresh_all_announcement_statuses

        # On-read lifecycle: scheduled → active → expired without a cron job.
        refresh_all_announcement_statuses()
        queryset = TeamAnnouncement.objects.all().order_by(
            "-priority", "-start_at", "-created_at"
        )
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(title__icontains=query)
                | Q(occasion__icontains=query)
                | Q(message__icontains=query)
            )
        status = self.request.GET.get("status", "").strip()
        if status in TeamAnnouncement.Status.values:
            queryset = queryset.filter(status=status)
        style = self.request.GET.get("style", "").strip()
        if style in TeamAnnouncement.DisplayStyle.values:
            queryset = queryset.filter(display_style=style)
        return queryset

    def get_context_data(self, **kwargs):
        from .services import refresh_all_announcement_statuses

        context = super().get_context_data(**kwargs)
        now = timezone.now()
        refresh_all_announcement_statuses(at=now)
        all_qs = TeamAnnouncement.objects.all()
        context["stats"] = {
            "total": all_qs.count(),
            "draft": all_qs.filter(status=TeamAnnouncement.Status.DRAFT).count(),
            "scheduled": all_qs.filter(
                status=TeamAnnouncement.Status.SCHEDULED
            ).count(),
            "active": all_qs.filter(status=TeamAnnouncement.Status.ACTIVE).count(),
            "expired": all_qs.filter(status=TeamAnnouncement.Status.EXPIRED).count(),
        }
        context["status_choices"] = TeamAnnouncement.Status.choices
        context["style_choices"] = TeamAnnouncement.DisplayStyle.choices
        context["current_filters"] = {
            "q": self.request.GET.get("q", ""),
            "status": self.request.GET.get("status", ""),
            "style": self.request.GET.get("style", ""),
        }
        context["now"] = now
        return context


class AnnouncementCreateView(SuperAdminAnnouncementMixin, CreateView):
    model = TeamAnnouncement
    form_class = TeamAnnouncementForm
    template_name = "team_announcements/announcement_form.html"

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        # New announcements always start as drafts; publish/schedule later.
        form.instance.status = TeamAnnouncement.Status.DRAFT
        response = super().form_valid(form)
        log_audit(
            action="ANNOUNCEMENT_CREATED",
            request=self.request,
            entity=self.object,
            description=(
                f"Team announcement '{self.object.title}' created "
                f"({self.object.occasion})."
            ),
            new_value={
                "title": self.object.title,
                "occasion": self.object.occasion,
                "status": self.object.status,
                "display_style": self.object.display_style,
                "targeting_mode": self.object.targeting_mode,
            },
        )
        messages.success(
            self.request,
            f"Announcement '{self.object.title}' created as a draft.",
        )
        return response

    def get_success_url(self):
        return reverse("team_announcements:detail", kwargs={"pk": self.object.pk})


class AnnouncementUpdateView(SuperAdminAnnouncementMixin, UpdateView):
    model = TeamAnnouncement
    form_class = TeamAnnouncementForm
    template_name = "team_announcements/announcement_form.html"

    def get_form(self, form_class=None):
        # Snapshot before is_valid() mutates form.instance (== self.object).
        if self.object is not None and self.object.pk:
            obj = self.object
            self._audit_previous = {
                "title": obj.title,
                "occasion": obj.occasion,
                "status": obj.status,
                "display_style": obj.display_style,
                "targeting_mode": obj.targeting_mode,
                "start_at": obj.start_at.isoformat() if obj.start_at else None,
                "expires_at": obj.expires_at.isoformat()
                if obj.expires_at
                else None,
            }
        return super().get_form(form_class)

    def form_valid(self, form):
        from .services import refresh_announcement_status

        previous = getattr(self, "_audit_previous", None) or {}
        response = super().form_valid(form)
        # Re-derive SCHEDULED/ACTIVE/EXPIRED after date edits (drafts stay).
        refresh_announcement_status(self.object)
        log_audit(
            action="ANNOUNCEMENT_UPDATED",
            request=self.request,
            entity=self.object,
            description=f"Team announcement '{self.object.title}' updated.",
            old_value=previous,
            new_value={
                "title": self.object.title,
                "occasion": self.object.occasion,
                "status": self.object.status,
                "display_style": self.object.display_style,
                "targeting_mode": self.object.targeting_mode,
                "start_at": self.object.start_at.isoformat()
                if self.object.start_at
                else None,
                "expires_at": self.object.expires_at.isoformat()
                if self.object.expires_at
                else None,
            },
        )
        messages.success(self.request, "Announcement updated.")
        return response

    def get_success_url(self):
        return reverse("team_announcements:detail", kwargs={"pk": self.object.pk})


class AnnouncementDetailView(SuperAdminAnnouncementMixin, DetailView):
    model = TeamAnnouncement
    template_name = "team_announcements/announcement_detail.html"
    context_object_name = "announcement"

    def get_context_data(self, **kwargs):
        from audit.models import AuditLog

        from .services import (
            recipient_count,
            refresh_announcement_status,
            resolve_recipients,
        )

        context = super().get_context_data(**kwargs)
        announcement = self.object
        refresh_announcement_status(announcement)
        context["target_role_labels"] = announcement.target_role_labels
        # Live resolution — reflects the current authority roster.
        resolved = resolve_recipients(announcement)
        context["target_users"] = resolved.order_by("username")[
            :50
        ]  # preview sample only
        context["resolved_recipient_count"] = recipient_count(announcement)
        context["recipient_count"] = announcement.target_users.count()
        context["audit_entries"] = (
            AuditLog.objects.filter(
                entity_type=TeamAnnouncement._meta.label,
                entity_id=str(announcement.pk),
            )
            .order_by("-timestamp")[:20]
        )
        context["is_draft"] = announcement.is_draft
        return context


class AnnouncementPublishView(SuperAdminAnnouncementMixin, View):
    """Publish (activate) or unschedule back to draft from the detail page."""

    def post(self, request, pk):
        announcement = get_object_or_404(TeamAnnouncement, pk=pk)
        action = request.POST.get("action", "").strip().lower()
        action = action.replace("-", "_").replace(" ", "_")
        action = {
            "publish_now": "publish",
            "return_to_draft": "unpublish",
        }.get(action, action)
        if not action and announcement.status == TeamAnnouncement.Status.DRAFT:
            action = "publish"
        elif not action and announcement.status in (
            TeamAnnouncement.Status.SCHEDULED,
            TeamAnnouncement.Status.ACTIVE,
        ):
            action = "unpublish"
        now = timezone.now()

        if action == "publish":
            previous_status = announcement.status
            # Publish immediately: pull start into the past if needed.
            if announcement.start_at > now:
                announcement.start_at = now
            # Leave DRAFT so future reads derive SCHEDULED/ACTIVE/EXPIRED.
            announcement.status = (
                TeamAnnouncement.Status.ACTIVE
                if announcement.expires_at > now
                else TeamAnnouncement.Status.EXPIRED
            )
            announcement.save(
                update_fields=["status", "start_at", "updated_at"]
            )
            log_audit(
                action="ANNOUNCEMENT_PUBLISHED",
                request=request,
                entity=announcement,
                description=(
                    f"Team announcement '{announcement.title}' published."
                ),
                old_value={"status": previous_status},
                new_value={"status": announcement.status},
            )
            messages.success(request, "Announcement published.")
        elif action == "schedule":
            previous_status = announcement.status
            if announcement.start_at <= now:
                messages.error(
                    request,
                    "Set a future start time before scheduling.",
                )
                return redirect(
                    "team_announcements:detail", pk=announcement.pk
                )
            announcement.status = TeamAnnouncement.Status.SCHEDULED
            announcement.save(update_fields=["status", "updated_at"])
            log_audit(
                action="ANNOUNCEMENT_SCHEDULED",
                request=request,
                entity=announcement,
                description=(
                    f"Team announcement '{announcement.title}' scheduled."
                ),
                old_value={"status": previous_status},
                new_value={
                    "status": announcement.status,
                    "start_at": announcement.start_at.isoformat(),
                },
            )
            messages.success(request, "Announcement scheduled.")
        elif action == "unpublish":
            previous_status = announcement.status
            announcement.status = TeamAnnouncement.Status.DRAFT
            announcement.save(update_fields=["status", "updated_at"])
            log_audit(
                action="ANNOUNCEMENT_UNPUBLISHED",
                request=request,
                entity=announcement,
                description=(
                    f"Team announcement '{announcement.title}' returned to draft."
                ),
                old_value={"status": previous_status},
                new_value={"status": announcement.status},
            )
            messages.success(request, "Announcement returned to draft.")
        else:
            messages.error(
                request,
                "No valid lifecycle action was submitted. "
                "Please use one of the available buttons.",
            )
        return redirect("team_announcements:detail", pk=announcement.pk)


class AnnouncementDeleteView(SuperAdminAnnouncementMixin, View):
    def post(self, request, pk):
        announcement = get_object_or_404(TeamAnnouncement, pk=pk)
        title = announcement.title
        with transaction.atomic():
            log_audit(
                action="ANNOUNCEMENT_DELETED",
                request=request,
                entity=announcement,
                description=(
                    f"Team announcement '{title}' deleted from "
                    "Team Greetings & Announcements."
                ),
                old_value={
                    "title": announcement.title,
                    "occasion": announcement.occasion,
                    "status": announcement.status,
                },
            )
            # AuditLog stores plain string entity fields, so history survives.
            announcement.delete()
        messages.success(request, f"Announcement '{title}' deleted.")
        return redirect("team_announcements:list")

    def get(self, request, pk):
        raise Http404("Delete requires POST.")


def announcement_image(request, pk):
    """Stream an announcement banner to authorized viewers only.

    Drafts are visible only to SUPER_ADMINISTRATOR; active announcements
    are visible to logged-in users who are resolved as recipients.
    """
    from core.files import protected_file_response

    from .services import (
        AnnouncementImageError,
        calculate_announcement_status,
        dashboard_image_preview,
        user_is_recipient,
    )

    announcement = get_object_or_404(TeamAnnouncement, pk=pk)
    user = request.user
    if not user.is_authenticated:
        raise Http404("File is not available.")
    is_super = user.role == User.Role.SUPER_ADMINISTRATOR
    if not announcement.image:
        raise Http404("File is not available.")
    if not is_super:
        if (
            calculate_announcement_status(announcement)
            != TeamAnnouncement.Status.ACTIVE
            or not user_is_recipient(user, announcement)
        ):
            raise Http404("File is not available.")
    if request.GET.get("variant") == "dashboard":
        try:
            response = HttpResponse(
                dashboard_image_preview(announcement),
                content_type="image/webp",
            )
        except AnnouncementImageError as exc:
            raise Http404("File is not available.") from exc
        response["Content-Disposition"] = (
            f'inline; filename="announcement-{announcement.pk}-preview.webp"'
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response
    return protected_file_response(announcement.image, public=False)


@require_GET
@ensure_csrf_cookie
def dashboard_feed(request):
    """Async JSON feed of dashboard announcements for the signed-in user.

    The dashboard shell renders first; the browser fetches this endpoint
    afterwards so announcement queries never block the page. Only ACTIVE,
    in-window, recipient-matching, non-dismissed items are returned
    (lifecycle refresh runs inside ``visible_announcements_for``).
    """
    from .services import dashboard_feed_payload, mark_announcements_seen

    user = request.user
    if not user.is_authenticated:
        return JsonResponse({"popups": [], "cards": [], "banners": []}, status=200)

    payload = dashboard_feed_payload(user, include_dismissed=False)
    style_templates = {
        "POPUP": "team_announcements/feed_popup.html",
        "CARD": "team_announcements/feed_card.html",
        "BANNER": "team_announcements/feed_banner.html",
    }
    keys = {
        "POPUP": "popups",
        "CARD": "cards",
        "BANNER": "banners",
    }
    response = {}
    for style, template_name in style_templates.items():
        announcements = payload.get(style, [])
        mark_announcements_seen(user, announcements, request=request)
        response[keys[style]] = [
            render_to_string(
                template_name,
                {"announcement": announcement},
                request=request,
            )
            for announcement in announcements
        ]
    return JsonResponse(response)


@require_POST
def announcement_dismiss(request, pk):
    """POST-only dismissal for one recipient; never deletes the announcement."""
    from .services import AnnouncementDismissError, dismiss_announcement

    if not request.user.is_authenticated:
        return JsonResponse(
            {"detail": "Authentication required."}, status=403
        )
    announcement = get_object_or_404(TeamAnnouncement, pk=pk)
    try:
        state = dismiss_announcement(
            request.user, announcement, request=request
        )
    except AnnouncementDismissError as exc:
        message = exc.messages[0] if exc.messages else "Unable to dismiss."
        # Non-recipients get the same 404-shaped answer as missing rows.
        if "not found" in message.lower():
            raise Http404("Announcement not found.")
        return JsonResponse({"detail": message}, status=400)
    return JsonResponse(
        {
            "detail": "Dismissed.",
            "announcement_id": announcement.pk,
            "dismissed_at": state.dismissed_at.isoformat()
            if state.dismissed_at
            else None,
        }
    )
