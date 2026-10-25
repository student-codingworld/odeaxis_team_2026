"""Accounts URLs: authentication, dashboards, team management."""
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    # Authentication
    path("accounts/login/", views.RoleLoginView.as_view(), name="login"),
    path(
        "accounts/verify-email/",
        views.TeamEmailVerificationView.as_view(),
        name="verify_team_email",
    ),
    path("accounts/logout/", views.RoleLogoutView.as_view(), name="logout"),
    path(
        "accounts/password-change/",
        views.RolePasswordChangeView.as_view(),
        name="change_password",
    ),
    path(
        "accounts/password-reset/",
        views.RolePasswordResetView.as_view(),
        name="password_reset",
    ),
    path(
        "accounts/password-reset/done/",
        views.RolePasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "accounts/password-reset/<uidb64>/<token>/",
        views.RolePasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "accounts/password-reset/complete/",
        views.RolePasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    # Role dashboards
    path(
        "super-admin-dashboard/",
        views.SuperAdministratorDashboardView.as_view(),
        name="super_admin_dashboard",
    ),
    path(
        "admin-dashboard/",
        views.AdministratorDashboardView.as_view(),
        name="admin_dashboard",
    ),
    path(
        "internship_manager/",
        views.InternshipManagerDashboardView.as_view(),
        name="internship_manager_dashboard",
    ),
    path(
        "content-manager/",
        views.ContentManagerDashboardView.as_view(),
        name="content_manager_dashboard",
    ),
    path(
        "reports-dashboard/",
        views.ReportsDashboardView.as_view(),
        name="reports_dashboard",
    ),
    path(
        "student-dashboard/",
        views.StudentDashboardView.as_view(),
        name="student_dashboard",
    ),
    # Team account management (Super Administrator only)
    path("accounts/team/", views.TeamAccountListView.as_view(), name="team_list"),
    path(
        "accounts/team/add/", views.TeamAccountCreateView.as_view(), name="team_create"
    ),
    path(
        "accounts/team/<int:pk>/",
        views.TeamAccountDetailView.as_view(),
        name="team_detail",
    ),
    path(
        "accounts/team/<int:pk>/update/",
        views.TeamAccountUpdateView.as_view(),
        name="team_update",
    ),
    path(
        "accounts/team/<int:pk>/status/",
        views.TeamAccountStatusView.as_view(),
        name="team_status",
    ),
    path(
        "accounts/team/<int:pk>/reset-password/",
        views.TeamAccountPasswordResetView.as_view(),
        name="team_reset_password",
    ),
    path(
        "accounts/team/<int:pk>/revoke-sessions/",
        views.TeamAccountRevokeSessionsView.as_view(),
        name="team_revoke_sessions",
    ),
]
