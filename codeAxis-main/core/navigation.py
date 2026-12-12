"""Automatic breadcrumb generation for the authenticated dashboard shell."""
from django.urls import reverse

# Known first/inner path segments -> display labels (not humanised guesses).
SEGMENT_LABELS = {
    # Applications
    "accounts": "Account",
    "students": "Students",
    "programs": "Programs",
    "branches": "Branches",
    "campaigns": "Campaigns",
    "batches": "Batches",
    "pricing": "Pricing",
    "offers": "Offers",
    "price": "Price",
    "enrollments": "Enrollments",
    "applications": "Applications",
    "projects": "Projects",
    "allocations": "Allocations",
    "submissions": "Submissions",
    "categories": "Categories",
    "examinations": "Examinations",
    "questions": "Questions",
    "templates": "Templates",
    "coverage": "Coverage",
    "assignments": "Assignments",
    "payments": "Payments",
    "certificates": "Certificates",
    "notifications": "Notifications",
    "reports": "Reports",
    "audit": "Audit",
    "admin": "Admin",
    # Accounts
    "team": "Team accounts",
    "team-announcements": "Team greetings & announcements",
    "super-administrator": "Super administrator",
    "login": "Sign in",
    "logout": "Signed out",
    "password-change": "Change password",
    "password-reset": "Password reset",
    "done": "Complete",
    "complete": "Complete",
    "super-admin-dashboard": "Super Administrator Dashboard",
    "admin-dashboard": "Administrator Dashboard",
    "internship_manager": "Internship Offer Manager Dashboard",
    "content-manager": "Academic Content Manager Dashboard",
    "reports-dashboard": "Reports & Audit Dashboard",
    "student-dashboard": "Student Dashboard",
    # Reports / audit
    "export": "Export",
    "print": "Print view",
    "saved-filters": "Saved filters",
    "exports": "Export history",
    # Misc
    "manage": "Manage",
    "add": "New",
    "edit": "Edit",
    "update": "Edit",
    "reset-password": "Reset password",
    "revoke-sessions": "Revoke sessions",
    "status": "Status",
    "verify-certificate": "Certificate verification",
    "deliveries": "Email deliveries",
    "certification-payments": "Certification payment notifications",
    "detail": "Details",
    # Backup & recovery management
    "system": "System",
    "backups": "Backup & Recovery",
    # System Health Center
    "health": "System Health Center",
    "database": "Database",
    "email": "Email",
    "storage": "Storage",
    "performance": "Performance",
    "security": "Security",
    "diagnostics": "Diagnostics",
    "scheduled-jobs": "Scheduled jobs",
    "background-tasks": "Background tasks",
    "history": "Backup history",
    "destinations": "Destinations",
    "retention": "Retention policy",
    "protected": "Protected backups",
    "recovery": "Recovery Center",
    "alerts": "Alerts",
    "confirm": "Confirmation",
    "request": "Request",
    # Ambassadors
    "ambassadors": "Ambassadors",
    "ambassador": "Ambassador",
    "manager": "Manager",
    "program": "Program",
    "claims": "Withdrawal claims",
    "adjust": "Adjustment",
    "referrals": "Referrals",
    "ledger": "Ledger",
    "withdrawals": "Withdrawals",
}


def _humanise(segment: str) -> str:
    return segment.replace("-", " ").replace("_", " ").strip().title() or segment


def _is_identifier(segment: str) -> bool:
    """Numeric primary keys and opaque tokens are never breadcrumb labels."""
    return segment.isdigit() or len(segment) >= 32


def auto_breadcrumbs(request) -> list:
    """Build ``[{"label", "url"}, ...]`` from the current path.

    The final crumb has ``url: None`` (current page). Views may override the
    result by setting ``breadcrumbs`` in the template context.
    """
    path = getattr(request, "path", "/") or "/"
    if path == "/":
        return []
    segments = [s for s in path.strip("/").split("/") if s]
    crumbs = [{"label": "Home", "url": reverse("core:home")}]
    base = ""
    labelled = []
    trailing_identifier = False
    for segment in segments:
        base += "/" + segment
        if _is_identifier(segment):
            trailing_identifier = True
            continue
        label = SEGMENT_LABELS.get(segment) or _humanise(segment)
        labelled.append({"label": label, "url": base + "/"})
        trailing_identifier = False
    if labelled:
        if not trailing_identifier:
            labelled[-1]["url"] = None
        crumbs.extend(labelled)
    if trailing_identifier:
        crumbs.append({"label": "Details", "url": None})
    return crumbs
