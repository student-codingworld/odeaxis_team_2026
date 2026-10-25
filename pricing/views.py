"""Pricing management views (Super Admin + Internship Offer Manager)."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, ListView, UpdateView

from accounts.permissions import RoleRequiredMixin
from audit.services import log_audit
from campaigns.models import InternshipBatch
from campaigns.views import CAMPAIGN_MANAGERS

from .forms import BatchPriceForm, OfferForm
from .models import InternshipOffer
from .services import get_active_price, set_batch_price


def _render_price(request, batch, form, price):
    return render(
        request,
        "pricing/price_form.html",
        {"form": form, "batch": batch, "current_price": price},
    )


class BatchPriceView(RoleRequiredMixin, View):
    """Create or version-update the price for a single batch."""

    allowed_roles = CAMPAIGN_MANAGERS
    template_name = "pricing/price_form.html"

    def get_batch(self):
        return get_object_or_404(
            InternshipBatch.objects.select_related("campaign"), pk=self.kwargs["pk"]
        )

    def get(self, request, pk):
        batch = self.get_batch()
        price = get_active_price(batch, current_only=True)
        initial = {}
        if price:
            initial = {
                "currency": price.currency,
                "original_price": price.original_price,
                "base_price": price.base_price,
                "is_free": price.is_free,
            }
        form = BatchPriceForm(initial=initial)
        return _render_price(request, batch, form, price)

    def post(self, request, pk):
        batch = self.get_batch()
        form = BatchPriceForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            try:
                set_batch_price(
                    batch,
                    currency=data["currency"],
                    original_price=data["original_price"],
                    base_price=data["base_price"],
                    is_free=data["is_free"],
                    actor=request.user,
                    request=request,
                )
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(
                    request, f"Price saved for batch '{batch.name}'."
                )
                return redirect("campaigns:manager_detail", pk=batch.campaign_id)
        return _render_price(
            request, batch, form, get_active_price(batch, current_only=True)
        )


class OfferListView(RoleRequiredMixin, ListView):
    allowed_roles = CAMPAIGN_MANAGERS
    model = InternshipOffer
    template_name = "pricing/offer_list.html"
    context_object_name = "offers"
    paginate_by = 20

    def get_queryset(self):
        queryset = InternshipOffer.objects.select_related("campaign", "batch")
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(name__icontains=query) | Q(offer_code__icontains=query)
            )
        offer_type = self.request.GET.get("type", "")
        if offer_type in dict(InternshipOffer.OfferType.choices):
            queryset = queryset.filter(offer_type=offer_type)
        status = self.request.GET.get("status", "")
        at = timezone.now()
        if status == "active":
            queryset = queryset.filter(is_active=True, start_datetime__lte=at, end_datetime__gte=at)
        elif status == "scheduled":
            queryset = queryset.filter(is_active=True, start_datetime__gt=at)
        elif status == "expired":
            queryset = queryset.filter(end_datetime__lt=at)
        elif status == "paused":
            queryset = queryset.filter(is_active=False)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["type_choices"] = InternshipOffer.OfferType.choices
        context["current_filters"] = {
            "q": self.request.GET.get("q", ""),
            "type": self.request.GET.get("type", ""),
            "status": self.request.GET.get("status", ""),
        }
        context["now"] = timezone.now()
        return context


class OfferCreateView(RoleRequiredMixin, CreateView):
    allowed_roles = CAMPAIGN_MANAGERS
    model = InternshipOffer
    form_class = OfferForm
    template_name = "pricing/offer_form.html"

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        log_audit(
            action="OFFER_CREATED",
            request=self.request,
            entity=form.instance,
            description=f"Offer '{form.cleaned_data['name']}' created.",
            new_value={"offer_code": form.cleaned_data["offer_code"]},
        )
        messages.success(self.request, "Offer created.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("pricing:offer_list")


class OfferUpdateView(RoleRequiredMixin, UpdateView):
    allowed_roles = CAMPAIGN_MANAGERS
    model = InternshipOffer
    form_class = OfferForm
    template_name = "pricing/offer_form.html"

    def form_valid(self, form):
        log_audit(
            action="OFFER_UPDATED",
            request=self.request,
            entity=self.object,
            description=f"Offer '{self.object.name}' updated.",
        )
        messages.success(self.request, "Offer updated.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("pricing:offer_list")


class OfferToggleView(RoleRequiredMixin, View):
    """Activate or deactivate (pause/close) an offer."""

    allowed_roles = CAMPAIGN_MANAGERS

    def post(self, request, pk):
        offer = get_object_or_404(InternshipOffer, pk=pk)
        offer.is_active = not offer.is_active
        offer.save(update_fields=["is_active", "updated_at"])
        log_audit(
            action="OFFER_STATUS_CHANGED",
            request=request,
            entity=offer,
            description=(
                f"Offer '{offer.name}' "
                f"{'activated' if offer.is_active else 'deactivated'}."
            ),
            new_value={"is_active": offer.is_active},
        )
        messages.success(
            request,
            f"Offer '{offer.name}' "
            f"{'activated' if offer.is_active else 'deactivated'}.",
        )
        return redirect("pricing:offer_list")
