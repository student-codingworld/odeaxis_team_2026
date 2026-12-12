"""Ambassador Program URL configuration."""
from django.urls import path

from . import views

app_name = "ambassadors"

urlpatterns = [
    # Public
    path("ambassadors/", views.program_info, name="program_info"),
    path("ambassadors/register/", views.AmbassadorRegisterView.as_view(), name="register"),
    path(
        "verify-ambassador-certificate/",
        views.verify_ambassador_certificate,
        name="verify_certificate",
    ),
    # Ambassador dashboard
    path("ambassador-dashboard/", views.AmbassadorDashboardView.as_view(), name="dashboard"),
    path("ambassador/referrals/", views.AmbassadorReferralListView.as_view(), name="referral_list"),
    path("ambassador/ledger/", views.AmbassadorLedgerView.as_view(), name="ledger"),
    path(
        "ambassador/withdrawals/",
        views.AmbassadorWithdrawalClaimView.as_view(),
        name="withdrawal_claims",
    ),
    path(
        "ambassador/certificates/<int:pk>/download/",
        views.AmbassadorCertificateDownloadView.as_view(),
        name="certificate_download",
    ),
    # Manager portal
    path(
        "ambassador-manager/",
        views.ManagerDashboardView.as_view(),
        name="manager_dashboard",
    ),
    path(
        "ambassador-manager/student/",
        views.ManagerStudentListView.as_view(),
        name="manager_student_list",
    ),
    path(
        "ambassador-manager/other/",
        views.ManagerOtherListView.as_view(),
        name="manager_other_list",
    ),
    path(
        "ambassador-manager/pending/",
        views.ManagerPendingListView.as_view(),
        name="manager_pending_list",
    ),
    path(
        "ambassador-manager/<int:pk>/",
        views.ManagerAmbassadorDetailView.as_view(),
        name="manager_detail",
    ),
    path(
        "ambassador-manager/<int:pk>/action/",
        views.ManagerAmbassadorActionView.as_view(),
        name="manager_action",
    ),
    path(
        "ambassador-manager/program-status/",
        views.ManagerProgramStatusView.as_view(),
        name="manager_program_status",
    ),
    path(
        "ambassador-manager/adjustments/",
        views.ManagerAdjustmentView.as_view(),
        name="manager_adjustment",
    ),
    path(
        "ambassador-manager/claims/",
        views.ManagerClaimListView.as_view(),
        name="manager_claims",
    ),
    path(
        "ambassador-manager/claims/<int:pk>/action/",
        views.ManagerClaimActionView.as_view(),
        name="manager_claim_action",
    ),
    path(
        "ambassador-manager/certificates/",
        views.ManagerCertificateListView.as_view(),
        name="manager_certificates",
    ),
]
