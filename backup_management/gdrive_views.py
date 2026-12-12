"""Super Administrator views for the optional Google Drive destination.

Every view enforces ``super_administrator_required`` server-side. The
only view that ever contacts Google during an explicit admin action is
the Test Connection endpoint and the folder picker (opened by an
explicit click); dashboard rendering never calls Google.
"""
from __future__ import annotations

from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from audit.services import log_audit

from .models import BackupDestination
from .permissions import super_administrator_required
from .services import gdrive_service
from .services.gdrive_client import GDriveError
from .services.gdrive_service import GDriveServiceError


def _destination() -> BackupDestination:
    return gdrive_service.ensure_destination()


@super_administrator_required
@require_http_methods(["POST"])
def gdrive_toggle(request):
    """Enable/disable checkbox with the Scenario A-D safeguards."""
    destination = _destination()
    action = request.POST.get("action", "")
    confirm = request.POST.get("confirm") == "1"

    if action == "enable":
        result = gdrive_service.enable_destination(
            destination, request=request, user=request.user,
        )
        if result["ok"]:
            messages.success(
                request,
                "Google Drive backup enabled. Newly completed backups are "
                "uploaded in the background; existing SFTP copies continue "
                "independently.",
            )
        else:
            messages.warning(request, result["message"])
        return redirect("backup_management:destination_list")

    result = gdrive_service.disable_destination(
        destination, request=request, user=request.user, confirm=confirm,
    )
    if result["ok"]:
        pending = result.get("pending", 0)
        if pending:
            messages.warning(
                request,
                f"Google Drive backup disabled with {pending} pending "
                "upload(s) paused. Files already in Google Drive were not "
                "deleted; other destinations are unaffected.",
            )
        else:
            messages.success(
                request,
                "Google Drive backup disabled. Files already in Google "
                "Drive were not deleted; the Google connection is kept and "
                "other destinations are unaffected.",
            )
    else:
        messages.warning(request, result["warning"])
    return redirect("backup_management:destination_list")


@super_administrator_required
@require_GET
def gdrive_connect(request):
    """Redirect to Google's official OAuth authorization page."""
    try:
        url = gdrive_service.start_connection(request)
    except GDriveServiceError as exc:
        messages.error(request, str(exc))
        return redirect("backup_management:destination_list")
    return redirect(url)


@super_administrator_required
@require_GET
def gdrive_callback(request):
    """OAuth redirect target: validate state, exchange code, store tokens."""
    error = request.GET.get("error", "")
    if error:
        request.session.pop(gdrive_service.OAUTH_SESSION_KEY, None)
        log_audit(
            action="GDRIVE_CONNECT_FAILED",
            request=request,
            description="Google Drive OAuth authorization was not completed.",
            new_value={"error": error[:200]},
            result_status="FAILURE",
        )
        messages.error(
            request,
            "Google Drive connection was not completed: "
            f"{error}. No changes were made.",
        )
        return redirect("backup_management:destination_list")

    try:
        connection = gdrive_service.finish_connection(
            request,
            code=request.GET.get("code", ""),
            state=request.GET.get("state", ""),
        )
    except GDriveServiceError as exc:
        messages.error(request, str(exc))
        return redirect("backup_management:destination_list")

    account = f" ({connection.account_email})" if connection.account_email else ""
    folder = f" Folder '{connection.folder_name}' is ready." if connection.folder_name else ""
    messages.success(
        request,
        f"Google Drive connected{account}.{folder} Enable the checkbox "
        "above to start scheduling cloud uploads.",
    )
    return redirect("backup_management:destination_list")


@super_administrator_required
@require_http_methods(["POST"])
def gdrive_disconnect(request):
    destination = _destination()
    try:
        gdrive_service.disconnect(
            destination, request=request, user=request.user,
        )
    except GDriveServiceError as exc:
        messages.error(request, str(exc))
        return redirect("backup_management:destination_list")
    messages.success(
        request,
        "Google Drive disconnected. Tokens were revoked and new cloud "
        "uploads are paused; backup files already in Google Drive were "
        "NOT deleted, and SFTP copies are unaffected.",
    )
    return redirect("backup_management:destination_list")


@super_administrator_required
@require_http_methods(["POST"])
def gdrive_test(request):
    """The explicit 'Test Connection' action - never runs during rendering."""
    destination = _destination()
    try:
        result = gdrive_service.test_connection(
            destination, request=request, user=request.user,
        )
    except GDriveServiceError as exc:
        messages.error(request, f"Connection test failed: {exc}")
        return redirect("backup_management:destination_list")
    messages.success(request, f"Google Drive connection OK - {result['detail']}")
    return redirect("backup_management:destination_list")


@super_administrator_required
@require_GET
def gdrive_folder(request):
    """Folder picker (opened by an explicit admin click; fetches the list)."""
    destination = _destination()
    connection = gdrive_service.ensure_connection(destination)
    if not connection.is_connected:
        messages.info(request, "Connect a Google account before choosing a folder.")
        return redirect("backup_management:destination_list")
    try:
        folders = gdrive_service.list_app_folders(connection)
    except (GDriveError, GDriveServiceError) as exc:
        messages.error(request, f"Could not list Google Drive folders: {exc}")
        return redirect("backup_management:destination_list")
    return render(request, "backup_management/gdrive_folder.html", {
        "connection": connection,
        "folders": folders,
        "default_folder_name": gdrive_service.DEFAULT_FOLDER_NAME,
        "gdrive": gdrive_service.drive_stats(destination),
    })


@super_administrator_required
@require_http_methods(["POST"])
def gdrive_folder_save(request):
    destination = _destination()
    action = request.POST.get("action", "default")
    try:
        if action == "pick":
            connection = gdrive_service.change_folder(
                destination,
                folder_id=request.POST.get("folder_id", ""),
                request=request,
                user=request.user,
            )
        else:
            connection = gdrive_service.change_folder(
                destination,
                create_default=True,
                request=request,
                user=request.user,
            )
    except (GDriveServiceError, GDriveError) as exc:
        messages.error(request, str(exc))
        return redirect("backup_management:destination_list")
    messages.success(
        request,
        f"Destination folder is now '{connection.folder_name}'. Existing "
        "uploaded backups were not moved or deleted; new uploads use the "
        "new folder.",
    )
    return redirect("backup_management:destination_list")
