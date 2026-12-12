"""Question bank, examination template and coverage URLs."""
from django.urls import path

from . import views

app_name = "examinations"

urlpatterns = [
    path("content/questions/", views.QuestionListView.as_view(), name="list"),
    path(
        "content/questions/categories/",
        views.QuestionCategoryListView.as_view(),
        name="category_list",
    ),
    path(
        "content/questions/categories/add/",
        views.QuestionCategoryCreateView.as_view(),
        name="category_create",
    ),
    path(
        "content/questions/categories/<int:pk>/edit/",
        views.QuestionCategoryUpdateView.as_view(),
        name="category_update",
    ),
    path(
        "content/questions/import/",
        views.QuestionImportView.as_view(),
        name="import",
    ),
    path(
        "content/questions/add/",
        views.QuestionCreateView.as_view(),
        name="create",
    ),
    path(
        "content/questions/<int:pk>/",
        views.QuestionDetailView.as_view(),
        name="detail",
    ),
    path(
        "content/questions/<int:pk>/edit/",
        views.QuestionUpdateView.as_view(),
        name="update",
    ),
    path(
        "content/questions/<int:pk>/<str:action>/",
        views.QuestionActionView.as_view(),
        name="action",
    ),
    path(
        "content/examinations/",
        views.ExaminationTemplateListView.as_view(),
        name="template_list",
    ),
    path(
        "content/examinations/add/",
        views.ExaminationTemplateCreateView.as_view(),
        name="template_create",
    ),
    path(
        "content/examinations/<int:pk>/edit/",
        views.ExaminationTemplateUpdateView.as_view(),
        name="template_update",
    ),
    path(
        "content/coverage/",
        views.ContentCoverageView.as_view(),
        name="coverage",
    ),
    # Administrator assignment + monitoring.
    path(
        "exams/assignments/",
        views.AssignmentListView.as_view(),
        name="assignment_list",
    ),
    path(
        "exams/assignments/add/",
        views.AssignmentCreateView.as_view(),
        name="assignment_create",
    ),
    path(
        "exams/assignments/<int:pk>/",
        views.AssignmentDetailView.as_view(),
        name="assignment_detail",
    ),
    # Student examination flow.
    path("my-exams/", views.MyExamsView.as_view(), name="my_exams"),
    path(
        "my-exams/<int:pk>/",
        views.MyExamDetailView.as_view(),
        name="my_exam_detail",
    ),
    path(
        "my-exams/attempt/<int:pk>/",
        views.ExamAttemptView.as_view(),
        name="attempt",
    ),
    path(
        "my-exams/attempt/<int:pk>/result/",
        views.ExamAttemptResultView.as_view(),
        name="attempt_result",
    ),
]
