"""Public website and super-administrator contact-query views."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from accounts.permissions import super_administrator_required
from audit.services import log_audit
from programs.models import Program

from .backups import status_report
from .forms import ContactForm, ContactReplyForm
from .models import ContactMessage
from .services import home_context, send_contact_reply


def home(request):
    """Public landing page with live platform figures and real content."""
    return render(request, "home.html", home_context())


def about(request):
    """About CodeAxis."""
    return render(request, "core/about.html")


def how_it_works(request):
    """Step-by-step description of the internship-to-certificate workflow."""
    return render(request, "core/how_it_works.html")


def program_list(request):
    """Public catalogue of active programs."""
    programs = Program.objects.filter(is_active=True).select_related("branch")
    return render(request, "core/programs.html", {"programs": programs})


def program_detail(request, slug):
    """Public detail page for one active program."""
    program = get_object_or_404(Program, slug=slug, is_active=True)
    return render(request, "core/program_detail.html", {"program": program})


def contact(request):
    """Public contact form; submissions are stored for administrators."""
    if request.method == "POST":
        form = ContactForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                "Thank you - your message has been received. "
                "Our team will reply by email.",
            )
            return redirect("core:contact")
    else:
        form = ContactForm()
    return render(request, "core/contact.html", {"form": form})


@super_administrator_required
@require_GET
def query_management(request):
    """Search and filter public contact submissions for super administrators."""
    queryset = ContactMessage.objects.all()
    search = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")

    if search:
        queryset = queryset.filter(
            Q(name__icontains=search)
            | Q(email__icontains=search)
            | Q(subject__icontains=search)
            | Q(message__icontains=search)
        )
    if status == "open":
        queryset = queryset.filter(handled=False)
    elif status == "handled":
        queryset = queryset.filter(handled=True)

    page_obj = Paginator(queryset, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "core/query_management.html",
        {
            "page_obj": page_obj,
            "queries": page_obj.object_list,
            "current_filters": {"q": search, "status": status},
        },
    )


@super_administrator_required
@require_GET
def query_detail(request, pk):
    """Inspect one submitted contact query and prepare a reply form."""
    query = get_object_or_404(ContactMessage, pk=pk)
    return render(
        request,
        "core/query_detail.html",
        {"query": query, "form": ContactReplyForm()},
    )


@super_administrator_required
@require_POST
def query_reply(request, pk):
    """Send a response to the saved contact email."""
    query = get_object_or_404(ContactMessage, pk=pk)
    form = ContactReplyForm(request.POST)
    if not form.is_valid():
        return render(
            request,
            "core/query_detail.html",
            {"query": query, "form": form},
            status=400,
        )

    try:
        validate_email(query.email)
    except ValidationError:
        form.add_error(None, "The saved recipient email address is invalid.")
        return render(
            request, "core/query_detail.html", {"query": query, "form": form}
        )

    if not send_contact_reply(query, form.cleaned_data["reply"]):
        form.add_error(
            None,
            "The reply could not be sent. Check email delivery configuration and try again.",
        )
        return render(
            request, "core/query_detail.html", {"query": query, "form": form}
        )

    with transaction.atomic():
        query.handled = True
        query.save(update_fields=["handled"])
        log_audit(
            action="CONTACT_QUERY_REPLIED",
            request=request,
            entity=query,
            description="Reply sent to a contact query.",
            new_value={"handled": True},
        )
    messages.success(request, f"Reply sent to {query.email}.")
    return redirect("core:query_detail", pk=query.pk)


@super_administrator_required
@require_POST
def query_delete(request, pk):
    """Delete a contact query after the dashboard's explicit confirmation."""
    query = get_object_or_404(ContactMessage, pk=pk)
    with transaction.atomic():
        log_audit(
            action="CONTACT_QUERY_DELETED",
            request=request,
            entity=query,
            description="Contact query deleted from Query Management.",
        )
        query.delete()
    messages.success(request, "The query was deleted.")
    return redirect("core:query_management")


def privacy(request):
    """Privacy policy page."""
    return render(request, "core/legal_privacy.html")


def terms(request):
    """Terms and conditions page."""
    return render(request, "core/legal_terms.html")


def certificate_policy(request):
    """Certificate policy page."""
    return render(request, "core/legal_certificate_policy.html")


def refunds(request):
    """Refund policy placeholder page."""
    return render(request, "core/legal_refunds.html")


def program_thumbnail(request, pk):
    """Public thumbnail for an active program (media stays unexposed)."""
    from core.files import protected_file_response

    program = get_object_or_404(Program, pk=pk, is_active=True)
    return protected_file_response(program.thumbnail, public=True)


@super_administrator_required
def backup_status_endpoint(request):
    """Protected backup health endpoint (super administrator only).

    Reports last success/failure, filename, timestamp and size per kind.
    Credentials and tokens are never included.
    """
    return JsonResponse(status_report())
