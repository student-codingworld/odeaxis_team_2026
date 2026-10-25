"""Notification URLs: student notifications and the admin delivery panel."""
from django.urls import path

from . import views

app_name = "notifications"

urlpatterns = [
    # Student / staff notifications.
    path(
        "my-notifications/",
        views.MyNotificationsView.as_view(),
        name="my_notifications",
    ),
    path(
        "my-notifications/mark-all-read/",
        views.MarkAllNotificationsReadView.as_view(),
        name="mark_all_read",
    ),
    path(
        "my-notifications/<int:pk>/read/",
        views.MarkNotificationReadView.as_view(),
        name="mark_read",
    ),
    # Administrator delivery panel.
    path(
        "notifications/deliveries/",
        views.DeliveryListView.as_view(),
        name="delivery_list",
    ),
    path(
        "notifications/deliveries/<int:pk>/retry/",
        views.DeliveryRetryView.as_view(),
        name="delivery_retry",
    ),
]
