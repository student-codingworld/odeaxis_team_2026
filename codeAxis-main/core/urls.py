"""Core (public website) URLs."""
from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("about/", views.about, name="about"),
    path("how-it-works/", views.how_it_works, name="how_it_works"),
    path("programs/", views.program_list, name="programs"),
    path(
        "programs/<int:pk>/thumbnail/",
        views.program_thumbnail,
        name="program_thumbnail",
    ),
    path("programs/<slug:slug>/", views.program_detail, name="program_detail"),
    path("contact/", views.contact, name="contact"),
    path(
        "super-admin-dashboard/query-management/",
        views.query_management,
        name="query_management",
    ),
    path(
        "super-admin-dashboard/query-management/<int:pk>/",
        views.query_detail,
        name="query_detail",
    ),
    path(
        "super-admin-dashboard/query-management/<int:pk>/reply/",
        views.query_reply,
        name="query_reply",
    ),
    path(
        "super-admin-dashboard/query-management/<int:pk>/delete/",
        views.query_delete,
        name="query_delete",
    ),
    path("legal/privacy/", views.privacy, name="privacy"),
    path("legal/terms/", views.terms, name="terms"),
    path(
        "legal/certificate-policy/",
        views.certificate_policy,
        name="certificate_policy",
    ),
    path("legal/refunds/", views.refunds, name="refunds"),
    path(
        "system/backups/status/",
        views.backup_status_endpoint,
        name="backup_status",
    ),
]
