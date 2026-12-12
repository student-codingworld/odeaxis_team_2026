"""Certificate URLs: template portal, issuance portal, student pages
and public verification."""
from django.urls import path

from . import views

app_name = "certificates"

urlpatterns = [
    # Content managers: templates.
    path(
        "content/certificates/templates/",
        views.TemplateListView.as_view(),
        name="template_list",
    ),
    path(
        "content/certificates/templates/add/",
        views.TemplateCreateView.as_view(),
        name="template_create",
    ),
    path(
        "content/certificates/templates/<int:pk>/",
        views.TemplateDetailView.as_view(),
        name="template_detail",
    ),
    path(
        "content/certificates/templates/<int:pk>/edit/",
        views.TemplateUpdateView.as_view(),
        name="template_update",
    ),
    path(
        "content/certificates/templates/<int:pk>/preview/",
        views.TemplatePreviewView.as_view(),
        name="template_preview",
    ),
    path(
        "content/certificates/templates/<int:pk>/pdf-preview/",
        views.TemplatePdfPreviewView.as_view(),
        name="template_pdf_preview",
    ),
    path(
        "content/certificates/templates/<int:pk>/<str:action>/",
        views.TemplateActionView.as_view(),
        name="template_action",
    ),
    # Administrators: issuance portal.
    path("certificates/", views.CertificateListView.as_view(), name="certificate_list"),
    path(
        "certificates/issue/",
        views.CertificateIssueView.as_view(),
        name="certificate_issue",
    ),
    path(
        "certificates/<int:pk>/",
        views.CertificateDetailView.as_view(),
        name="certificate_detail",
    ),
    path(
        "certificates/<int:pk>/revoke/",
        views.CertificateRevokeView.as_view(),
        name="certificate_revoke",
    ),
    path(
        "certificates/<int:pk>/reissue/",
        views.CertificateReissueView.as_view(),
        name="certificate_reissue",
    ),
    path(
        "certificates/<int:pk>/download/<str:fmt>/",
        views.CertificateDownloadView.as_view(),
        name="certificate_download",
    ),
    # Students.
    path(
        "my-certificates/",
        views.MyCertificatesView.as_view(),
        name="my_certificates",
    ),
    path(
        "my-certificates/<int:pk>/download/<str:fmt>/",
        views.MyCertificateDownloadView.as_view(),
        name="my_certificate_download",
    ),
    path(
        "my-certificates/<int:pk>/preview/",
        views.MyCertificatePreviewView.as_view(),
        name="my_certificate_preview",
    ),
    # Public verification (spec section 16).
    path(
        "verify-certificate/",
        views.verify_view,
        name="verify",
    ),
]
