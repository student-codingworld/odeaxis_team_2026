"""Program and branch management views (Super Admin + Offer Manager)."""
from django.contrib import messages
from django.db.models import Q
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView

from accounts.permissions import RoleRequiredMixin

from .forms import BranchForm, ProgramForm
from .models import Branch, Program

PROGRAM_MANAGERS = (
    "SUPER_ADMINISTRATOR",
    "INTERNSHIP_OFFER_MANAGER",
)


class BranchListView(RoleRequiredMixin, ListView):
    allowed_roles = PROGRAM_MANAGERS
    model = Branch
    template_name = "programs/branch_list.html"
    context_object_name = "branches"
    paginate_by = 20

    def get_queryset(self):
        queryset = Branch.objects.all().order_by("name")
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(name__icontains=query) | Q(code__icontains=query)
            )
        return queryset


class BranchCreateView(RoleRequiredMixin, CreateView):
    allowed_roles = PROGRAM_MANAGERS
    model = Branch
    form_class = BranchForm
    template_name = "programs/branch_form.html"

    def form_valid(self, form):
        messages.success(self.request, f"Branch '{form.cleaned_data['code']}' created.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("programs:branch_list")


class BranchUpdateView(RoleRequiredMixin, UpdateView):
    allowed_roles = PROGRAM_MANAGERS
    model = Branch
    form_class = BranchForm
    template_name = "programs/branch_form.html"

    def form_valid(self, form):
        messages.success(self.request, f"Branch '{form.cleaned_data['code']}' updated.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("programs:branch_list")


class ProgramListView(RoleRequiredMixin, ListView):
    allowed_roles = PROGRAM_MANAGERS
    model = Program
    template_name = "programs/program_list.html"
    context_object_name = "programs"
    paginate_by = 20

    def get_queryset(self):
        queryset = Program.objects.select_related("branch").order_by("name")
        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(name__icontains=query)
                | Q(program_code__icontains=query)
                | Q(branch__name__icontains=query)
            )
        branch = self.request.GET.get("branch", "")
        if branch.isdigit():
            queryset = queryset.filter(branch_id=branch)
        status = self.request.GET.get("status", "")
        if status == "active":
            queryset = queryset.filter(is_active=True)
        elif status == "inactive":
            queryset = queryset.filter(is_active=False)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["branch_choices"] = Branch.objects.all().order_by("name")
        context["current_filters"] = {
            "q": self.request.GET.get("q", ""),
            "branch": self.request.GET.get("branch", ""),
            "status": self.request.GET.get("status", ""),
        }
        return context


class ProgramCreateView(RoleRequiredMixin, CreateView):
    allowed_roles = PROGRAM_MANAGERS
    model = Program
    form_class = ProgramForm
    template_name = "programs/program_form.html"

    def form_valid(self, form):
        messages.success(self.request, f"Program '{form.cleaned_data['name']}' created.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("programs:program_list")


class ProgramUpdateView(RoleRequiredMixin, UpdateView):
    allowed_roles = PROGRAM_MANAGERS
    model = Program
    form_class = ProgramForm
    template_name = "programs/program_form.html"

    def form_valid(self, form):
        messages.success(self.request, f"Program '{form.cleaned_data['name']}' updated.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("programs:program_list")
