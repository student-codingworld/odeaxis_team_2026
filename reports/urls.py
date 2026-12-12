"""Reporting portal URL routes."""
from django.urls import path

from reports import analytics_views, views

app_name = "reports"

urlpatterns = [
    # Analytics & Live Dashboard — registered before the <str:key> catch-all
    # so "analytics" is never treated as a report key.
    path("", views.report_menu, name="menu"),
    path("analytics/", analytics_views.analytics_page, name="analytics"),
    path("analytics/data/", analytics_views.analytics_data, name="analytics_data"),
    path(
        "analytics/csv/state/",
        analytics_views.analytics_csv_state,
        name="analytics_csv_state",
    ),
    path(
        "analytics/csv/upload/",
        analytics_views.analytics_csv_upload,
        name="analytics_csv_upload",
    ),
    path(
        "analytics/csv/chart/",
        analytics_views.analytics_csv_chart,
        name="analytics_csv_chart",
    ),
    path(
        "analytics/csv/clear/",
        analytics_views.analytics_csv_clear,
        name="analytics_csv_clear",
    ),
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
