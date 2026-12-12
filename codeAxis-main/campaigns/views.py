"""Campaign views: manager CRUD/actions (Super Admin + Offer Manager) and
public campaign browsing with manager preview."""
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from audit.services import log_audit
from pricing.services import PriceNotConfigured, calculate_price, get_active_price

from .forms import BatchForm, CampaignForm
from .models import InternshipBatch, InternshipCampaign
from .services import (
    batch_enrollment_eligibility,
    duplicate_campaign,
    refresh_all_campaign_statuses,
    remaining_capacity,
    set_campaign_published,
    set_registration_paused,
)

CAMPAIGN_MANAGERS = (
    User.Role.SUPER_ADMINISTRATOR,
    User.Role.INTERNSHIP_OFFER_MANAGER,
)


# --- Manager views ----------------------------------------------------------


class ManagerCampaignListView(RoleRequiredMixin, ListView):
    allowed_roles = CAMPAIGN_MANAGERS
    model = InternshipCampaign
    template_name = "campaigns/manager_list.html"
    context_object_name = "campaigns"
    paginate_by = 20

    def get_queryset(self):
        refresh_all_campaign_statuses()
        queryset = InternshipCampaign.objects.all()
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(name__icontains=query)
                | Q(campaign_code__icontains=query)
                | Q(campaign_type__icontains=query)
            )
        status = self.request.GET.get("status", "")
        if status in dict(InternshipCampaign.Status.choices):
            queryset = queryset.filter(status=status)
        campaign_type = self.request.GET.get("type", "")
        if campaign_type in dict(InternshipCampaign.CampaignType.choices):
            queryset = queryset.filter(campaign_type=campaign_type)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_choices"] = InternshipCampaign.Status.choices
        context["type_choices"] = InternshipCampaign.CampaignType.choices
        context["current_filters"] = {
            "q": self.request.GET.get("q", ""),
            "status": self.request.GET.get("status", ""),
            "type": self.request.GET.get("type", ""),
        }
        return context


class ManagerCampaignDetailView(RoleRequiredMixin, DetailView):
    allowed_roles = CAMPAIGN_MANAGERS
    model = InternshipCampaign
    template_name = "campaigns/manager_detail.html"
    context_object_name = "campaign"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        batches = self.object.batches.select_related("program").all()
        batch_rows = []
        for batch in batches:
            price = get_active_price(batch)
            batch_rows.append(
                {
                    "batch": batch,
                    "price": price,
                    "remaining": remaining_capacity(batch),
                }
            )
        context["batch_rows"] = batch_rows
        return context


class ManagerCampaignCreateView(RoleRequiredMixin, CreateView):
    allowed_roles = CAMPAIGN_MANAGERS
    model = InternshipCampaign
    form_class = CampaignForm
    template_name = "campaigns/manager_form.html"

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        messages.success(
            self.request, f"Campaign '{form.cleaned_data['name']}' created as draft."
        )
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("campaigns:manager_detail", args=[self.object.pk])


class ManagerCampaignUpdateView(RoleRequiredMixin, UpdateView):
    allowed_roles = CAMPAIGN_MANAGERS
    model = InternshipCampaign
    form_class = CampaignForm
    template_name = "campaigns/manager_form.html"

    def form_valid(self, form):
        log_audit(
            action="CAMPAIGN_UPDATED",
            request=self.request,
            entity=self.object,
            description=f"Campaign '{self.object.name}' updated.",
        )
        messages.success(self.request, "Campaign updated.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("campaigns:manager_detail", args=[self.object.pk])


class _CampaignActionMixin:
    def get_campaign(self):
        return get_object_or_404(InternshipCampaign, pk=self.kwargs["pk"])


class CampaignPublishView(RoleRequiredMixin, _CampaignActionMixin, View):
    allowed_roles = CAMPAIGN_MANAGERS

    def post(self, request, pk):
        campaign = self.get_campaign()
        try:
            set_campaign_published(campaign, True, actor=request.user, request=request)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Campaign '{campaign.name}' published.")
        return redirect("campaigns:manager_detail", pk=pk)


class CampaignUnpublishView(RoleRequiredMixin, _CampaignActionMixin, View):
    allowed_roles = CAMPAIGN_MANAGERS

    def post(self, request, pk):
        campaign = self.get_campaign()
        try:
            set_campaign_published(campaign, False, actor=request.user, request=request)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Campaign '{campaign.name}' unpublished.")
        return redirect("campaigns:manager_detail", pk=pk)


class CampaignPauseRegistrationView(RoleRequiredMixin, _CampaignActionMixin, View):
    allowed_roles = CAMPAIGN_MANAGERS

    def post(self, request, pk):
        campaign = self.get_campaign()
        try:
            set_registration_paused(campaign, True, actor=request.user, request=request)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Registration paused for '{campaign.name}'.")
        return redirect("campaigns:manager_detail", pk=pk)


class CampaignResumeRegistrationView(RoleRequiredMixin, _CampaignActionMixin, View):
    allowed_roles = CAMPAIGN_MANAGERS

    def post(self, request, pk):
        campaign = self.get_campaign()
        try:
            set_registration_paused(campaign, False, actor=request.user, request=request)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Registration resumed for '{campaign.name}'.")
        return redirect("campaigns:manager_detail", pk=pk)


class CampaignDuplicateView(RoleRequiredMixin, _CampaignActionMixin, View):
    allowed_roles = CAMPAIGN_MANAGERS

    def post(self, request, pk):
        source = self.get_campaign()
        copy = duplicate_campaign(source, actor=request.user, request=request)
        messages.success(
            request, f"Duplicated as '{copy.name}' (unpublished draft)."
        )
        return redirect("campaigns:manager_detail", pk=copy.pk)


class BatchCreateView(RoleRequiredMixin, CreateView):
    allowed_roles = CAMPAIGN_MANAGERS
    model = InternshipBatch
    form_class = BatchForm
    template_name = "campaigns/batch_form.html"

    @property
    def campaign(self):
        return get_object_or_404(InternshipCampaign, pk=self.kwargs["pk"])

    def form_valid(self, form):
        form.instance.campaign = self.campaign
        log_audit(
            action="BATCH_CREATED",
            request=self.request,
            entity=form.instance,
            description=(
                f"Batch '{form.cleaned_data['name']}' created for "
                f"campaign '{self.campaign.name}'."
            ),
        )
        messages.success(self.request, "Batch created.")
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["campaign"] = self.campaign
        return context

    def get_success_url(self):
        return reverse_lazy("campaigns:manager_detail", args=[self.campaign.pk])


class BatchUpdateView(RoleRequiredMixin, UpdateView):
    allowed_roles = CAMPAIGN_MANAGERS
    model = InternshipBatch
    form_class = BatchForm
    template_name = "campaigns/batch_form.html"

    def form_valid(self, form):
        log_audit(
            action="BATCH_UPDATED",
            request=self.request,
            entity=self.object,
            description=f"Batch '{self.object.name}' updated.",
        )
        messages.success(self.request, "Batch updated.")
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["campaign"] = self.object.campaign
        return context

    def get_success_url(self):
        return reverse_lazy("campaigns:manager_detail", args=[self.object.campaign_id])


# --- Public views -----------------------------------------------------------


def _publicly_visible(campaign: InternshipCampaign, at=None) -> bool:
    at = at or timezone.now()
    return (
        campaign.is_published
        and not campaign.is_cancelled
        and campaign.display_start <= at <= campaign.display_end
    )


class PublicCampaignListView(ListView):
    model = InternshipCampaign
    template_name = "campaigns/public_list.html"
    context_object_name = "campaigns"
    paginate_by = 12

    def get_queryset(self):
        at = timezone.now()
        return InternshipCampaign.objects.filter(
            is_published=True,
            is_cancelled=False,
            display_start__lte=at,
            display_end__gte=at,
        ).order_by("-is_featured", "display_start")


class PublicCampaignDetailView(DetailView):
    model = InternshipCampaign
    template_name = "campaigns/public_detail.html"
    context_object_name = "campaign"
    slug_field = "slug"
    slug_url_kwarg = "slug"

    def get_object(self, queryset=None):
        campaign = super().get_object(queryset)
        at = timezone.now()
        if _publicly_visible(campaign, at):
            return campaign
        # Manager preview of non-public campaigns.
        user = self.request.user
        preview = self.request.GET.get("preview") == "1"
        if (
            preview
            and user.is_authenticated
            and user.role in CAMPAIGN_MANAGERS
        ):
            return campaign
        from django.http import Http404

        raise Http404("No campaign matches the given query.")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        at = timezone.now()
        rows = []
        for batch in self.object.batches.select_related("program").filter(
            is_active=True
        ):
            quote = None
            price = get_active_price(batch)
            if price is not None:
                try:
                    quote = calculate_price(batch, at=at)
                except PriceNotConfigured:
                    quote = None
            rows.append(
                {
                    "batch": batch,
                    "price": price,
                    "quote": quote,
                    "eligibility": batch_enrollment_eligibility(batch, at),
                }
            )
        context["batch_rows"] = rows
        context["is_preview"] = not _publicly_visible(self.object, at)
        return context


class BannerImageView(View):
    """Campaign banner delivery for public pages.

    Public campaigns serve their banner to anyone; draft/pending banners
    are only visible to campaign managers so private media stays fully
    unexposed while the public site keeps working.
    """

    def get(self, request, pk):
        from django.http import Http404

        from core.files import protected_file_response

        campaign = get_object_or_404(InternshipCampaign, pk=pk)
        visible = _publicly_visible(campaign)
        if not visible:
            user = request.user
            if not (user.is_authenticated and user.role in CAMPAIGN_MANAGERS):
                raise Http404("Banner image is not available.")
        return protected_file_response(campaign.banner_image, public=True)
