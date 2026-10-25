"""Reporting portal URL routes."""
from django.urls import path

from reports import views

app_name = "reports"

urlpatterns = [
    path("", views.report_menu, name="menu"),
    path("saved-filters/", views.saved_filters, name="saved_filters"),
    path(
        "saved-filters/<int:pk>/delete/",
        views.delete_saved_filter,
        name="saved_filter_delete",
    ),
    path("exports/", views.export_history, name="export_history"),
    path("<str:key>/", views.report_detail, name="report_detail"),
    path("<str:key>/export/", views.report_export, name="report_export"),
    path("<str:key>/print/", views.report_print, name="report_print"),
    path("<str:key>/save-filter/", views.save_filter, name="save_filter"),
]
