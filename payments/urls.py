"""Payment URLs: student payment pages + administrator verification."""
from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("my-payments/", views.MyPaymentsView.as_view(), name="my_payments"),
    path(
        "my-payments/<int:pk>/",
        views.MyPaymentDetailView.as_view(),
        name="my_payment_detail",
    ),
    path("payments/", views.PaymentListView.as_view(), name="payment_list"),
    path(
        "payments/<int:pk>/",
        views.PaymentDetailView.as_view(),
        name="payment_detail",
    ),
    path(
        "payments/<int:pk>/review/",
        views.PaymentReviewActionView.as_view(),
        name="payment_review",
    ),
    path(
        "payments/<int:pk>/verify/",
        views.PaymentVerifyView.as_view(),
        name="payment_verify",
    ),
    path(
        "payments/<int:pk>/reject/",
        views.PaymentRejectView.as_view(),
        name="payment_reject",
    ),
    path(
        "payments/<int:pk>/proof/",
        views.PaymentProofFileView.as_view(),
        name="proof_file",
    ),
]
