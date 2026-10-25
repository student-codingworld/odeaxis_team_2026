"""AI Tools suite URLs."""
from django.urls import path

from . import views

app_name = "ai_tools"

urlpatterns = [
    path("", views.landing, name="landing"),
    path(
        "ats-resume-checker/",
        views.ats_resume_checker,
        name="ats_resume_checker",
    ),
    path(
        "resume-analyzer/",
        views.resume_analyzer,
        name="resume_analyzer",
    ),
    path(
        "career-roadmap/",
        views.career_roadmap,
        name="career_roadmap",
    ),
    path(
        "career-roadmap/save/",
        views.save_roadmap,
        name="save_roadmap",
    ),
    path(
        "career-roadmap/mine/",
        views.roadmap_list,
        name="roadmap_list",
    ),
    path(
        "career-roadmap/mine/<int:pk>/",
        views.roadmap_detail,
        name="roadmap_detail",
    ),
    path(
        "career-roadmap/mine/<int:pk>/delete/",
        views.roadmap_delete,
        name="roadmap_delete",
    ),
    path(
        "career-roadmap/mine/<int:pk>/stages/",
        views.roadmap_toggle_stage,
        name="roadmap_toggle_stage",
    ),
    path(
        "internship-readiness/",
        views.internship_readiness,
        name="internship_readiness",
    ),
    path(
        "cgpa-calculator/",
        views.cgpa_calculator,
        name="cgpa_calculator",
    ),
    path(
        "cgpa-calculator/cgpa-to-percentage/",
        views.cgpa_to_percentage_view,
        name="cgpa_to_percentage",
    ),
    path(
        "cgpa-calculator/percentage-to-cgpa/",
        views.percentage_to_cgpa_view,
        name="percentage_to_cgpa",
    ),
    path(
        "cgpa-calculator/semester-gpa/",
        views.semester_gpa_view,
        name="semester_gpa",
    ),
    path(
        "cgpa-calculator/overall-cgpa/",
        views.overall_cgpa_view,
        name="overall_cgpa",
    ),
    path(
        "cgpa-calculator/target-cgpa/",
        views.target_cgpa_view,
        name="target_cgpa",
    ),
]
