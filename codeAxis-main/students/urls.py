"""Students URLs: registration, own profile, administrator review."""
from django.urls import path

from . import views

app_name = "students"

urlpatterns = [
    path("students/register/", views.StudentRegisterView.as_view(), name="register"),
    path("student-profile/", views.MyProfileView.as_view(), name="my_profile"),
    path("students/", views.StudentAdminListView.as_view(), name="admin_list"),
    path("students/<int:pk>/", views.StudentAdminDetailView.as_view(), name="admin_detail"),
    path(
        "students/<int:pk>/activate/",
        views.StudentActivateView.as_view(),
        name="admin_activate",
    ),
    path(
        "students/<int:pk>/reject/",
        views.StudentRejectView.as_view(),
        name="admin_reject",
    ),
    path(
        "students/<int:pk>/suspend/",
        views.StudentSuspendView.as_view(),
        name="admin_suspend",
    ),
    path(
        "students/<int:pk>/reinstate/",
        views.StudentReinstateView.as_view(),
        name="admin_reinstate",
    ),
]
