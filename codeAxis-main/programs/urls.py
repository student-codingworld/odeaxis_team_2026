"""Programs URLs - management UI (public catalog arrives in Phase 13)."""
from django.urls import path

from . import views

app_name = "programs"

urlpatterns = [
    path("programs/manage/", views.ProgramListView.as_view(), name="program_list"),
    path("programs/manage/add/", views.ProgramCreateView.as_view(), name="program_create"),
    path(
        "programs/manage/<int:pk>/edit/",
        views.ProgramUpdateView.as_view(),
        name="program_update",
    ),
    path("programs/branches/", views.BranchListView.as_view(), name="branch_list"),
    path("programs/branches/add/", views.BranchCreateView.as_view(), name="branch_create"),
    path(
        "programs/branches/<int:pk>/edit/",
        views.BranchUpdateView.as_view(),
        name="branch_update",
    ),
]
