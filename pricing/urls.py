"""Pricing URLs: batch prices and offers."""
from django.urls import path

from . import views

app_name = "pricing"

urlpatterns = [
    path(
        "batches/<int:pk>/price/",
        views.BatchPriceView.as_view(),
        name="batch_price",
    ),
    path("offers/", views.OfferListView.as_view(), name="offer_list"),
    path("offers/add/", views.OfferCreateView.as_view(), name="offer_create"),
    path("offers/<int:pk>/edit/", views.OfferUpdateView.as_view(), name="offer_update"),
    path("offers/<int:pk>/toggle/", views.OfferToggleView.as_view(), name="offer_toggle"),
]
