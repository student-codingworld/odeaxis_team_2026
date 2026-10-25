"""Campaign URLs: public browsing + manager operations.

The public slug detail pattern must come last so ``campaigns/manage/...``
is never swallowed by the slug matcher.
"""
from django.urls import path

from . import views

app_name = "campaigns"

urlpatterns = [
    path("campaigns/", views.PublicCampaignListView.as_view(), name="public_list"),
    path(
        "campaigns/manage/",
        views.ManagerCampaignListView.as_view(),
        name="manager_list",
    ),
    path(
        "campaigns/manage/add/",
        views.ManagerCampaignCreateView.as_view(),
        name="manager_create",
    ),
    path(
        "campaigns/manage/<int:pk>/",
        views.ManagerCampaignDetailView.as_view(),
        name="manager_detail",
    ),
    path(
        "campaigns/manage/<int:pk>/edit/",
        views.ManagerCampaignUpdateView.as_view(),
        name="manager_update",
    ),
    path(
        "campaigns/manage/<int:pk>/publish/",
        views.CampaignPublishView.as_view(),
        name="publish",
    ),
    path(
        "campaigns/manage/<int:pk>/unpublish/",
        views.CampaignUnpublishView.as_view(),
        name="unpublish",
    ),
    path(
        "campaigns/manage/<int:pk>/pause/",
        views.CampaignPauseRegistrationView.as_view(),
        name="pause_registration",
    ),
    path(
        "campaigns/manage/<int:pk>/resume/",
        views.CampaignResumeRegistrationView.as_view(),
        name="resume_registration",
    ),
    path(
        "campaigns/manage/<int:pk>/duplicate/",
        views.CampaignDuplicateView.as_view(),
        name="duplicate",
    ),
    path(
        "campaigns/manage/<int:pk>/batches/add/",
        views.BatchCreateView.as_view(),
        name="batch_create",
    ),
    path(
        "campaigns/manage/batches/<int:pk>/edit/",
        views.BatchUpdateView.as_view(),
        name="batch_update",
    ),
    path(
        "campaigns/<int:pk>/banner/",
        views.BannerImageView.as_view(),
        name="banner",
    ),
    # Public detail last: slug matcher would otherwise eat "manage".
    path(
        "campaigns/<slug:slug>/",
        views.PublicCampaignDetailView.as_view(),
        name="public_detail",
    ),
]
