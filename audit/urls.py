"""Audit log viewer URL routes."""
from django.urls import path

from audit import views

app_name = "audit"

urlpatterns = [
    path("", views.log_list, name="log_list"),
    path("export/", views.log_export, name="log_export"),
    path("<int:pk>/", views.log_detail, name="log_detail"),
]
