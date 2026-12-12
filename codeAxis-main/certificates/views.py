"""Certificate template portal (content managers), the administrator
issuance/revocation portal, student downloads and the public
verification page (spec sections 14-16)."""
from django.contrib import messages
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.views.generic import DetailView, ListView

from accounts.permissions import RoleRequiredMixin
from core.files import protected_file_response

from .forms import (
    CertificateIssueForm,
    CertificateRevokeForm,
    CertificateTemplateForm,
)
from .models import ALLOWED_PLACEHOLDERS, Certificate, CertificateTemplate
from .services import (
    build_placeholder_context,
    certificate_eligibility,
    issue_certificate,
    reissue_certificate,
    render_template_preview,
    render_template_preview_files,
    revoke_certificate,
    transition_template,
)

CONTENT_MANAGERS = ("SUPER_ADMINISTRATOR", "ACADEMIC_CONTENT_MANAGER")
REVIEWER_ROLES = ("SUPER_ADMINISTRATOR", "ADMINISTRATOR")
STUDENT_ROLES = ("STUDENT",)


# --- Certificate templates (content managers) -------------------------------


class TemplateListView(RoleRequiredMixin, ListView):
    allowed_roles = CONTENT_MANAGERS
    template_name = "certificates/template_list.html"
    context_object_name = "templates"

    def get_queryset(self):
        queryset = CertificateTemplate.objects.order_by("name")
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(name__icontains=query)
                | Q(template_code__icontains=query)
                | Q(certificate_type__icontains=query)
            )
        status = self.request.GET.get("status", "")
        if status:
            queryset = queryset.filter(content_status=status)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from projects.models import ContentStatus

        context["status_choices"] = ContentStatus.choices
        context["current_filters"] = {
            "q": self.request.GET.get("q", ""),
            "status": self.request.GET.get("status", ""),
        }
        return context


class TemplateCreateView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS

    def get(self, request):
        return render(
            request,
            "certificates/template_form.html",
            {
                "form": CertificateTemplateForm(),
                "placeholder_list": sorted(ALLOWED_PLACEHOLDERS),
            },
        )

    def post(self, request):
        form = CertificateTemplateForm(request.POST, request.FILES)
        if form.is_valid():
            template = form.save(commit=False)
            template.created_by = request.user
            template.save()
            messages.success(request, f"Template '{template.name}' created as draft.")
            return redirect("certificates:template_detail", pk=template.pk)
        return render(
            request,
            "certificates/template_form.html",
            {"form": form, "placeholder_list": sorted(ALLOWED_PLACEHOLDERS)},
        )


class TemplateUpdateView(RoleRequiredMixin, View):
    allowed_roles = CONTENT_MANAGERS

    def get(self, request, pk):
        template = get_object_or_404(CertificateTemplate, pk=pk)
        return render(
            request,
            "certificates/template_form.html",
            {
                "form": CertificateTemplateForm(instance=template),
                "template": template,
                "placeholder_list": sorted(ALLOWED_PLACEHOLDERS),
            },
        )

    def post(self, request, pk):
        template = get_object_or_404(CertificateTemplate, pk=pk)
        form = CertificateTemplateForm(request.POST, request.FILES, instance=template)
        if form.is_valid():
            form.save()
            messages.success(request, f"Template '{template.name}' updated.")
            return redirect("certificates:template_detail", pk=template.pk)
        return render(
            request,
            "certificates/template_form.html",
            {
                "form": form,
                "template": template,
                "placeholder_list": sorted(ALLOWED_PLACEHOLDERS),
            },
        )


class TemplateDetailView(RoleRequiredMixin, DetailView):
    allowed_roles = CONTENT_MANAGERS
    template_name = "certificates/template_detail.html"
    context_object_name = "template"
    queryset = CertificateTemplate.objects.all()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["transitions"] = [
            ("submit", "Submit for review"),
            ("approve", "Approve"),
            ("reject", "Reject (back to draft)"),
            ("activate", "Activate"),
            ("deactivate", "Deactivate"),
            ("archive", "Archive"),
            ("revert", "Revert to draft"),
        ]
        context["placeholder_list"] = sorted(ALLOWED_PLACEHOLDERS)
        return context


class TemplateActionView(RoleRequiredMixin, View):
    """POST-only lifecycle action for certificate templates."""

    allowed_roles = CONTENT_MANAGERS

    def post(self, request, pk, action):
        template = get_object_or_404(CertificateTemplate, pk=pk)
        try:
            transition_template(
                template, action, actor=request.user, request=request
            )
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Template {action}d successfully.")
        return redirect("certificates:template_detail", pk=pk)


class TemplatePreviewView(RoleRequiredMixin, View):
    """Render a demo JPG for the template (no certificate is created)."""

    allowed_roles = CONTENT_MANAGERS

    def get(self, request, pk):
        template = get_object_or_404(CertificateTemplate, pk=pk)
        jpg_bytes = render_template_preview(template)
        return HttpResponse(jpg_bytes, content_type="image/jpeg")


class TemplatePdfPreviewView(RoleRequiredMixin, View):
    """Render a sample PDF using the template without issuing a certificate."""

    allowed_roles = CONTENT_MANAGERS

    def get(self, request, pk):
        template = get_object_or_404(CertificateTemplate, pk=pk)
        pdf_bytes, _jpg_bytes = render_template_preview_files(template)
        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = (
            f'inline; filename="{template.template_code}-sample.pdf"'
        )
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response


# --- Administrator issuance portal ------------------------------------------


class CertificateListView(RoleRequiredMixin, ListView):
    allowed_roles = REVIEWER_ROLES
    template_name = "certificates/certificate_list.html"
    context_object_name = "certificates"
    paginate_by = 25

    def get_queryset(self):
        queryset = Certificate.objects.select_related(
            "enrollment__student__user",
            "enrollment__batch__program",
            "template",
            "issued_by",
        ).order_by("-issue_date", "-pk")
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(certificate_number__icontains=query)
                | Q(student_name_snapshot__icontains=query)
                | Q(program_name_snapshot__icontains=query)
                | Q(enrollment__enrollment_number__icontains=query)
            )
        status = self.request.GET.get("status", "")
        if status in dict(Certificate.Status.choices):
            queryset = queryset.filter(status=status)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_choices"] = Certificate.Status.choices
        context["current_filters"] = {
            "q": self.request.GET.get("q", ""),
            "status": self.request.GET.get("status", ""),
        }
        return context


class CertificateIssueView(RoleRequiredMixin, View):
    allowed_roles = REVIEWER_ROLES

    def get(self, request):
        return render(
            request,
            "certificates/certificate_issue.html",
            {"form": CertificateIssueForm()},
        )

    def post(self, request):
        form = CertificateIssueForm(request.POST)
        if not form.is_valid():
            return render(
                request, "certificates/certificate_issue.html", {"form": form}
            )
        try:
            certificate = issue_certificate(
                form.cleaned_data["enrollment"],
                template=form.cleaned_data["template"],
                actor=request.user,
                request=request,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
            return render(
                request, "certificates/certificate_issue.html", {"form": form}
            )
        messages.success(
            request, f"Certificate {certificate.certificate_number} issued."
        )
        return redirect("certificates:certificate_detail", pk=certificate.pk)


class CertificateDetailView(RoleRequiredMixin, DetailView):
    allowed_roles = REVIEWER_ROLES
    template_name = "certificates/certificate_detail.html"
    context_object_name = "certificate"

    def get_queryset(self):
        return Certificate.objects.select_related(
            "enrollment__student__user",
            "enrollment__batch__program",
            "enrollment__batch__campaign",
            "template",
            "issued_by",
            "revoked_by",
            "reissued_by_certificate",
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["revoke_form"] = CertificateRevokeForm()
        context["verification_url"] = build_placeholder_context(
            self.object.enrollment, certificate=self.object
        )["verification_url"]
        return context


class CertificateRevokeView(RoleRequiredMixin, View):
    allowed_roles = REVIEWER_ROLES

    def post(self, request, pk):
        certificate = get_object_or_404(Certificate, pk=pk)
        form = CertificateRevokeForm(request.POST)
        if not form.is_valid():
            for error in form.errors.values():
                messages.error(request, " ".join(error))
            return redirect("certificates:certificate_detail", pk=pk)
        try:
            revoke_certificate(
                certificate,
                reason=form.cleaned_data["revocation_reason"],
                actor=request.user,
                request=request,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Certificate revoked.")
        return redirect("certificates:certificate_detail", pk=pk)


class CertificateReissueView(RoleRequiredMixin, View):
    allowed_roles = REVIEWER_ROLES

    def post(self, request, pk):
        certificate = get_object_or_404(Certificate, pk=pk)
        try:
            new_certificate = reissue_certificate(
                certificate, actor=request.user, request=request
            )
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("certificates:certificate_detail", pk=pk)
        messages.success(
            request,
            f"Certificate reissued as {new_certificate.certificate_number}.",
        )
        return redirect("certificates:certificate_detail", pk=new_certificate.pk)


class CertificateDownloadView(RoleRequiredMixin, View):
    """Administrator download of an issued certificate (PDF or JPG)."""

    allowed_roles = REVIEWER_ROLES

    def get(self, request, pk, fmt):
        certificate = get_object_or_404(Certificate, pk=pk)
        return _file_response(certificate, fmt)


# --- Student certificates ---------------------------------------------------


class MyCertificatesView(RoleRequiredMixin, ListView):
    allowed_roles = STUDENT_ROLES
    template_name = "certificates/my_certificates.html"
    context_object_name = "certificates"

    def get_queryset(self):
        student = self.request.user.student_profile
        return (
            Certificate.objects.filter(enrollment__student=student)
            .select_related("template", "enrollment__batch__program")
            .order_by("-issue_date", "-pk")
        )


class MyCertificateDownloadView(RoleRequiredMixin, View):
    """Owner-only certificate download; other students 404."""

    allowed_roles = STUDENT_ROLES

    def get(self, request, pk, fmt):
        certificate = get_object_or_404(
            Certificate,
            pk=pk,
            enrollment__student=request.user.student_profile,
        )
        return _file_response(certificate, fmt)


class MyCertificatePreviewView(RoleRequiredMixin, View):
    """Inline preview of an issued JPG, limited to its certificate owner."""

    allowed_roles = STUDENT_ROLES

    def get(self, request, pk):
        certificate = get_object_or_404(
            Certificate,
            pk=pk,
            enrollment__student=request.user.student_profile,
        )
        return protected_file_response(
            certificate.jpg_file,
            filename=f"{certificate.certificate_number}.jpg",
            inline=True,
        )


def _file_response(certificate: Certificate, fmt: str) -> HttpResponse:
    if fmt == "pdf" and certificate.pdf_file:
        return protected_file_response(
            certificate.pdf_file,
            filename=f"{certificate.certificate_number}.pdf",
        )
    if fmt == "jpg" and certificate.jpg_file:
        return protected_file_response(
            certificate.jpg_file,
            filename=f"{certificate.certificate_number}.jpg",
        )
    from django.http import Http404

    raise Http404("Requested certificate file is not available.")


# --- Public verification ----------------------------------------------------


def verify_view(request):
    """Public certificate verification by number or QR code (spec 16)."""
    certificate = None
    query = (request.GET.get("q") or "").strip()
    code = (request.GET.get("code") or "").strip()
    lookup = query or code
    if lookup:
        certificate = (
            Certificate.objects.filter(
                Q(certificate_number__iexact=lookup)
                | Q(verification_code=lookup)
            )
            .select_related("template")
            .first()
        )
    context = {
        "query": query,
        "code": code,
        "certificate": certificate,
        "found": certificate is not None,
    }
    if certificate is not None:
        template = certificate.template
        context["show_program"] = template.show_program
        context["show_campaign"] = template.show_campaign
        context["show_batch"] = template.show_batch
        context["show_score"] = template.show_score
        context["project_name"] = (
            certificate.project_name_snapshot if template.show_program else ""
        )
        context["issuer"] = template.organization_name
        context["status_display"] = certificate.get_status_display()
    return render(request, "certificates/verify.html", context)
