"""Enrollment URLs: student application pages + administrator review."""
from django.urls import path

from . import views

app_name = "enrollments"

urlpatterns = [
    path(
        "internships/apply/<int:pk>/",
        views.ApplyView.as_view(),
        name="apply",
    ),
    path(
        "my-applications/",
        views.MyApplicationsView.as_view(),
        name="my_applications",
    ),
    path(
        "my-applications/<int:pk>/withdraw/",
        views.WithdrawApplicationView.as_view(),
        name="withdraw",
    ),
    path(
        "my-enrollments/",
        views.MyEnrollmentsView.as_view(),
        name="my_enrollments",
    ),
    path(
        "applications/",
        views.ApplicationListView.as_view(),
        name="admin_list",
    ),
    path(
        "applications/<int:pk>/",
        views.ApplicationDetailView.as_view(),
        name="admin_detail",
    ),
    path(
        "applications/<int:pk>/document/",
        views.ApplicationDocumentView.as_view(),
        name="application_document",
    ),
    path(
        "applications/<int:pk>/review/",
        views.ApplicationReviewActionView.as_view(),
        name="review",
    ),
    path(
        "applications/<int:pk>/approve/",
        views.ApplicationApproveView.as_view(),
        name="approve",
    ),
    path(
        "applications/<int:pk>/reject/",
        views.ApplicationRejectActionView.as_view(),
        name="reject",
    ),
    path(
        "applications/<int:pk>/waitlist/",
        views.ApplicationWaitlistActionView.as_view(),
        name="waitlist",
    ),
]
