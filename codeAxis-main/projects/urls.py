"""Project content, allocation and student project URLs."""
from django.urls import path

from . import views

app_name = "projects"

urlpatterns = [
    path("content/projects/", views.ProjectListView.as_view(), name="list"),
    path(
        "content/projects/categories/",
        views.ProjectCategoryListView.as_view(),
        name="category_list",
    ),
    path(
        "content/projects/categories/add/",
        views.ProjectCategoryCreateView.as_view(),
        name="category_create",
    ),
    path(
        "content/projects/categories/<int:pk>/edit/",
        views.ProjectCategoryUpdateView.as_view(),
        name="category_update",
    ),
    path(
        "content/projects/add/",
        views.ProjectCreateView.as_view(),
        name="create",
    ),
    path(
        "content/projects/<int:pk>/",
        views.ProjectDetailView.as_view(),
        name="detail",
    ),
    path(
        "content/projects/<int:pk>/edit/",
        views.ProjectUpdateView.as_view(),
        name="update",
    ),
    path(
        "content/projects/<int:pk>/supporting/",
        views.SupportingFileView.as_view(),
        name="supporting_file",
    ),
    path(
        "content/projects/<int:pk>/<str:action>/",
        views.ProjectActionView.as_view(),
        name="action",
    ),
    # Administrator allocation + submission review.
    path(
        "projects/allocations/",
        views.ProjectAllocationListView.as_view(),
        name="allocation_list",
    ),
    path(
        "projects/allocations/add/",
        views.ProjectAllocationCreateView.as_view(),
        name="allocation_create",
    ),
    path(
        "projects/allocations/<int:pk>/",
        views.ProjectAllocationDetailView.as_view(),
        name="allocation_detail",
    ),
    path(
        "projects/submissions/<int:pk>/review/",
        views.SubmissionReviewActionView.as_view(),
        name="submission_review",
    ),
    path(
        "projects/submissions/<int:pk>/approve/",
        views.SubmissionApproveView.as_view(),
        name="submission_approve",
    ),
    path(
        "projects/submissions/<int:pk>/revise/",
        views.SubmissionRevisionView.as_view(),
        name="submission_revise",
    ),
    path(
        "projects/submissions/<int:pk>/reject/",
        views.SubmissionRejectView.as_view(),
        name="submission_reject",
    ),
    path(
        "projects/submissions/<int:pk>/file/",
        views.SubmissionFileView.as_view(),
        name="submission_file",
    ),
    # Student project pages.
    path("my-project/", views.MyProjectListView.as_view(), name="my_projects"),
    path(
        "my-project/<int:pk>/",
        views.MyProjectDetailView.as_view(),
        name="my_project_detail",
    ),
    path(
        "my-project/<int:pk>/submit/",
        views.MyProjectSubmitView.as_view(),
        name="my_project_submit",
    ),
]
