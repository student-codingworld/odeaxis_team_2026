"""Public AI Tools views.

Views stay thin: tool-specific logic lives in ``ai_tools.services``.
Guest resume scans are processed entirely in memory - no uploaded file,
extracted text or report is written to the database or media storage.
"""
from __future__ import annotations

import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from accounts.permissions import role_required
from accounts.models import User
from .forms import (
    ATSResumeUploadForm,
    CareerRoadmapForm,
    CgpaToPercentageForm,
    OverallCgpaForm,
    PercentageToCgpaForm,
    ResumeAnalyzerForm,
    SemesterGpaForm,
    TargetCgpaForm,
)
from .models import SavedRoadmap
from .services.ats_scoring import score_resume
from .services.cgpa_calculator import (
    CGPAError,
    cgpa_to_percentage,
    get_conversion_preset,
    overall_cgpa,
    percentage_to_cgpa,
    semester_gpa,
    target_cgpa,
)
from .services.program_matching import FREE_NEXT_STEPS, recommend_programs
from .services.rate_limits import allow_upload
from .services.readiness_scoring import compute_readiness, improvement_opportunities
from .services.resume_analysis import analyze_resume_for_role
from .services.resume_parser import ResumeParseError, extract_resume_text
from .services.role_profiles import get_profile
from .services.roadmap_generator import generate_roadmap, roadmap_to_dict
from .tools import get_tool, get_tools


def landing(request):
    """Public landing page listing every available AI tool."""
    return render(
        request,
        "ai_tools/landing.html",
        {
            "tools": get_tools(),
            "meta_description": (
                "Explore free CodeAxis AI tools for students: ATS resume "
                "checker, resume analyzer, career roadmap generator, "
                "internship readiness score and CGPA calculator."
            ),
        },
    )


def _render_tool(request, key, template_name, extra_context=None):
    tool = get_tool(key)
    context = {"tool": tool, "meta_description": tool["meta_description"]}
    if extra_context:
        context.update(extra_context)
    return render(request, template_name, context)


@require_http_methods(["GET", "POST"])
def ats_resume_checker(request):
    """ATS resume checker: guest PDF/DOCX scan with in-memory processing."""
    form = ATSResumeUploadForm(request.POST or None, request.FILES or None)
    report = None
    error = None

    if request.method == "POST":
        if not allow_upload(request, bucket="ats_upload"):
            error = (
                "Too many scans from your network. Please wait a while "
                "and try again."
            )
        elif form.is_valid():
            upload = form.cleaned_data["resume"]
            try:
                # Read once into memory; Django's uploaded file is a
                # TemporaryUploadedFile or InMemoryUploadedFile - we never
                # move it to media storage and never persist its bytes.
                data = upload.read()
                parsed = extract_resume_text(data, upload.name)
                report = score_resume(parsed.text, parsed.warnings)
            except ResumeParseError as exc:
                error = str(exc)
            except Exception:  # noqa: BLE001 - never leak internals to guests
                error = (
                    "We could not process that document. Please try a "
                    "different PDF or DOCX file."
                )
            finally:
                upload.close()

    return _render_tool(
        request,
        "ats_resume_checker",
        "ai_tools/ats_resume_checker.html",
        {"form": form, "report": report, "error": error},
    )


def resume_analyzer(request):
    """AI resume analyzer: role-specific, rules-based recommendations."""
    form = ResumeAnalyzerForm(request.POST or None, request.FILES or None)
    report = None
    ats_report = None
    error = None

    if request.method == "POST":
        if not allow_upload(request, bucket="analyzer_upload"):
            error = (
                "Too many analyses from your network. Please wait a while "
                "and try again."
            )
        elif form.is_valid():
            upload = form.cleaned_data["resume"]
            role_key = form.cleaned_data["target_role"]
            job_description = form.cleaned_data.get("job_description", "")
            experience_level = (
                form.cleaned_data.get("experience_level") or "entry"
            )
            try:
                data = upload.read()
                parsed = extract_resume_text(data, upload.name)
                ats_report = score_resume(parsed.text, parsed.warnings)
                profile = get_profile(role_key)
                report = analyze_resume_for_role(
                    parsed.text,
                    role_key,
                    job_description=job_description,
                    experience_level=experience_level,
                    base_report=ats_report,
                    program_recommendations=[],
                )
                # Second pass: match programs using actual missing skills.
                report.program_recommendations = recommend_programs(
                    profile,
                    missing_skills=(
                        report.missing_required + report.missing_preferred[:5]
                    ),
                )
                report.parsing_warnings = list(parsed.warnings)
            except ResumeParseError as exc:
                error = str(exc)
            except ValueError:
                error = "Please choose a valid target role."
            except Exception:  # noqa: BLE001
                error = (
                    "We could not analyse that document. Please try a "
                    "different PDF or DOCX file."
                )
            finally:
                upload.close()

    return _render_tool(
        request,
        "resume_analyzer",
        "ai_tools/resume_analyzer.html",
        {
            "form": form,
            "report": report,
            "ats_report": ats_report,
            "error": error,
            "free_next_steps": FREE_NEXT_STEPS,
        },
    )


def career_roadmap(request):
    """Career roadmap generator: guest preview, optional authenticated save."""
    form = CareerRoadmapForm(request.POST or None)
    roadmap = None
    error = None

    if request.method == "POST" and form.is_valid():
        try:
            roadmap = generate_roadmap(
                form.cleaned_data["target_role"],
                level=form.cleaned_data["level"],
                minutes_per_day=form.cleaned_data["minutes_per_day"],
                current_skills=form.cleaned_data.get("current_skills") or [],
                target_completion_weeks=form.cleaned_data.get(
                    "target_completion_weeks"
                ),
            )
        except ValueError:
            error = "Please choose a valid role and level."
    elif request.method == "POST":
        error = "Please correct the errors below."

    return _render_tool(
        request,
        "career_roadmap",
        "ai_tools/career_roadmap.html",
        {
            "form": form,
            "roadmap": roadmap,
            "error": error,
            "roadmap_payload_json": (
                json.dumps(roadmap_to_dict(roadmap)) if roadmap else ""
            ),
        },
    )


@login_required
@require_POST
def save_roadmap(request):
    """Persist a generated roadmap for the signed-in user only."""
    form = CareerRoadmapForm(request.POST or None)
    payload_raw = request.POST.get("roadmap_payload", "")
    if not form.is_valid() or not payload_raw:
        messages.error(request, "The roadmap could not be saved. Please regenerate it.")
        return redirect("ai_tools:career_roadmap")
    try:
        payload = json.loads(payload_raw)
    except (TypeError, ValueError):
        messages.error(request, "The roadmap could not be saved. Please regenerate it.")
        return redirect("ai_tools:career_roadmap")

    role_key = form.cleaned_data["target_role"]
    level = form.cleaned_data["level"]
    # Re-generate server-side so the stored plan always matches the form
    # inputs; the posted payload is only a client-side convenience.
    roadmap = generate_roadmap(
        role_key,
        level=level,
        minutes_per_day=form.cleaned_data["minutes_per_day"],
        current_skills=form.cleaned_data.get("current_skills") or [],
        target_completion_weeks=form.cleaned_data.get("target_completion_weeks"),
    )
    saved = SavedRoadmap.objects.create(
        user=request.user,
        role_key=roadmap.role_key,
        role_label=roadmap.role_label,
        level=roadmap.level,
        minutes_per_day=roadmap.minutes_per_day,
        total_weeks=roadmap.total_weeks,
        total_hours=roadmap.total_hours,
        payload=roadmap_to_dict(roadmap),
        completed_stage_indexes=[],
    )
    messages.success(request, "Roadmap saved to your account.")
    return redirect("ai_tools:roadmap_detail", pk=saved.pk)


@login_required
def roadmap_list(request):
    """List the signed-in user's saved roadmaps."""
    roadmaps = SavedRoadmap.objects.filter(user=request.user)
    return render(
        request,
        "ai_tools/roadmap_list.html",
        {
            "roadmaps": roadmaps,
            "meta_description": "Your saved career roadmaps on CodeAxis.",
        },
    )


@login_required
def roadmap_detail(request, pk):
    """Owner-only detail view for a saved roadmap."""
    roadmap = get_object_or_404(SavedRoadmap, pk=pk, user=request.user)
    return render(
        request,
        "ai_tools/roadmap_detail.html",
        {
            "saved": roadmap,
            "payload": roadmap.payload,
            "meta_description": "Saved career roadmap on CodeAxis.",
        },
    )


@login_required
@require_POST
def roadmap_delete(request, pk):
    """Owner-only deletion of a saved roadmap."""
    roadmap = get_object_or_404(SavedRoadmap, pk=pk, user=request.user)
    roadmap.delete()
    messages.success(request, "Roadmap deleted.")
    return redirect("ai_tools:roadmap_list")


@login_required
@require_POST
def roadmap_toggle_stage(request, pk):
    """Mark or unmark a stage as completed on a saved roadmap."""
    roadmap = get_object_or_404(SavedRoadmap, pk=pk, user=request.user)
    try:
        stage_index = int(request.POST.get("stage_index", ""))
    except (TypeError, ValueError):
        messages.error(request, "Invalid stage.")
        return redirect("ai_tools:roadmap_detail", pk=pk)
    completed = list(roadmap.completed_stage_indexes or [])
    if stage_index in completed:
        completed.remove(stage_index)
    else:
        max_index = len((roadmap.payload or {}).get("stages") or [])
        if not 0 <= stage_index < max_index:
            raise Http404("Unknown stage.")
        completed.append(stage_index)
    roadmap.completed_stage_indexes = sorted(completed)
    roadmap.save(update_fields=["completed_stage_indexes", "updated_at"])
    return redirect("ai_tools:roadmap_detail", pk=pk)


@role_required(User.Role.STUDENT)
def internship_readiness(request):
    """Internship readiness score for the signed-in student only."""
    report = compute_readiness(request.user)
    steps = improvement_opportunities(report)
    return _render_tool(
        request,
        "internship_readiness",
        "ai_tools/internship_readiness.html",
        {
            "readiness": report,
            "improvement_steps": steps,
            "meta_description": (
                "Your internship readiness score from verified CodeAxis "
                "data."
            ),
        },
    )


def cgpa_calculator(request):
    """Hub page linking to every CGPA / percentage calculator."""
    return _render_tool(
        request,
        "cgpa_calculator",
        "ai_tools/cgpa_calculator.html",
    )


def cgpa_to_percentage_view(request):
    """Public CGPA to percentage converter (no login required)."""
    form = CgpaToPercentageForm(request.POST or None)
    result = None
    error = None
    formula_explanation = ""

    if request.method == "POST" and form.is_valid():
        rule = form.cleaned_data["conversion_rule"]
        if rule == "custom":
            multiplier = form.cleaned_data["custom_multiplier"]
        else:
            preset = get_conversion_preset(
                "multiplier_9_5" if rule == "multiplier_9_5" else "multiplier_10"
            )
            multiplier = preset["cgpa_to_percentage_multiplier"]
            formula_explanation = preset["explanation"]
        try:
            result = cgpa_to_percentage(
                form.cleaned_data["cgpa"], multiplier=multiplier
            )
            if not formula_explanation:
                formula_explanation = result.explanation
        except CGPAError as exc:
            error = str(exc)

    return render(
        request,
        "ai_tools/cgpa_to_percentage.html",
        {
            "form": form,
            "result": result,
            "error": error,
            "formula_explanation": formula_explanation,
            "page_title": "CGPA to Percentage Calculator",
            "page_intro": (
                "Convert CGPA to percentage using your institution's "
                "published formula. The result explains the exact "
                "calculation used - no universal multiplier is assumed."
            ),
            "meta_description": (
                "Free CGPA to percentage calculator. Choose your "
                "institution's conversion formula and get an explained "
                "result instantly."
            ),
        },
    )


def percentage_to_cgpa_view(request):
    """Public percentage to CGPA converter (no login required)."""
    form = PercentageToCgpaForm(request.POST or None)
    result = None
    error = None
    formula_explanation = ""

    if request.method == "POST" and form.is_valid():
        rule = form.cleaned_data["conversion_rule"]
        if rule == "custom":
            divisor = form.cleaned_data["custom_divisor"]
        else:
            preset = get_conversion_preset(
                "multiplier_9_5" if rule == "divisor_9_5" else "multiplier_10"
            )
            divisor = preset["percentage_to_cgpa_divisor"]
            formula_explanation = preset["explanation"]
        try:
            result = percentage_to_cgpa(
                form.cleaned_data["percentage"], divisor=divisor
            )
            if not formula_explanation:
                formula_explanation = result.explanation
        except CGPAError as exc:
            error = str(exc)

    return render(
        request,
        "ai_tools/percentage_to_cgpa.html",
        {
            "form": form,
            "result": result,
            "error": error,
            "formula_explanation": formula_explanation,
            "page_title": "Percentage to CGPA Calculator",
            "page_intro": (
                "Convert a percentage into CGPA using the inverse of your "
                "institution's conversion rule. Supports custom divisors."
            ),
            "meta_description": (
                "Free percentage to CGPA calculator with institution-"
                "specific conversion rules and explained formulas."
            ),
        },
    )


def semester_gpa_view(request):
    """Public credit-weighted semester GPA calculator (no login)."""
    form = SemesterGpaForm(request.POST or None)
    result = None
    error = None

    if request.method == "POST" and form.is_valid():
        try:
            result = semester_gpa(form.cleaned_data["subjects"])
        except CGPAError as exc:
            error = str(exc)

    return render(
        request,
        "ai_tools/semester_gpa.html",
        {
            "form": form,
            "result": result,
            "error": error,
            "page_title": "Semester GPA (SGPA) Calculator",
            "page_intro": (
                "Calculate credit-weighted semester GPA. SGPA is specific "
                "to one semester - use the Overall CGPA calculator for "
                "cumulative results across semesters."
            ),
            "meta_description": (
                "Free semester GPA (SGPA) calculator with credit weighting "
                "and explained formulas."
            ),
        },
    )


def overall_cgpa_view(request):
    """Public cumulative CGPA calculator across semesters (no login)."""
    form = OverallCgpaForm(request.POST or None)
    result = None
    error = None

    if request.method == "POST" and form.is_valid():
        try:
            result = overall_cgpa(form.cleaned_data["semesters"])
        except CGPAError as exc:
            error = str(exc)

    return render(
        request,
        "ai_tools/overall_cgpa.html",
        {
            "form": form,
            "result": result,
            "error": error,
            "page_title": "Overall CGPA Calculator",
            "page_intro": (
                "Compute cumulative CGPA across semesters using each "
                "semester's SGPA and total credits. This is distinct from "
                "a single-semester SGPA."
            ),
            "meta_description": (
                "Free overall CGPA calculator across semesters using "
                "credit-weighted SGPA values."
            ),
        },
    )


def target_cgpa_view(request):
    """Public target CGPA planner (no login)."""
    form = TargetCgpaForm(request.POST or None)
    result = None
    error = None

    if request.method == "POST" and form.is_valid():
        try:
            result = target_cgpa(
                current_cgpa=form.cleaned_data["current_cgpa"],
                credits_completed=form.cleaned_data["credits_completed"],
                target_cgpa_value=form.cleaned_data["target_cgpa_value"],
                credits_remaining=form.cleaned_data["credits_remaining"],
            )
        except CGPAError as exc:
            error = str(exc)

    return render(
        request,
        "ai_tools/target_cgpa.html",
        {
            "form": form,
            "result": result,
            "error": error,
            "page_title": "Target CGPA Calculator",
            "page_intro": (
                "Find the average SGPA you need in your remaining credits "
                "to reach a target cumulative CGPA. Unreachable targets "
                "are reported honestly."
            ),
            "meta_description": (
                "Free target CGPA calculator. Find the semester GPA you "
                "need in remaining credits to reach your goal."
            ),
        },
    )
