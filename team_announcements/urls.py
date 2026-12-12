"""Team announcements URLs — Super Administrator management surface."""
from django.urls import path

from . import views

app_name = "team_announcements"

urlpatterns = [
    path(
        "super-administrator/team-announcements/",
        views.AnnouncementListView.as_view(),
        name="list",
    ),
    path(
        "super-administrator/team-announcements/create/",
        views.AnnouncementCreateView.as_view(),
        name="create",
    ),
    path(
        "super-administrator/team-announcements/<int:pk>/",
        views.AnnouncementDetailView.as_view(),
        name="detail",
    ),
    path(
        "super-administrator/team-announcements/<int:pk>/edit/",
        views.AnnouncementUpdateView.as_view(),
        name="update",
    ),
    path(
        "super-administrator/team-announcements/<int:pk>/publish/",
        views.AnnouncementPublishView.as_view(),
        name="publish",
    ),
    path(
        "super-administrator/team-announcements/<int:pk>/delete/",
        views.AnnouncementDeleteView.as_view(),
        name="delete",
    ),
    path(
        "announcements/image/<int:pk>/",
        views.announcement_image,
        name="image",
    ),
    path(
        "announcements/dashboard/",
        views.dashboard_feed,
        name="dashboard_feed",
    ),
    path(
        "announcements/<int:pk>/dismiss/",
        views.announcement_dismiss,
        name="dismiss",
    ),
]
