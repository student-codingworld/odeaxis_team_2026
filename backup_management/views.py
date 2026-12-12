"""Super Administrator views for Backup & Recovery Management.

Every view enforces server-side authorization via
``super_administrator_required`` / ``SuperAdminOnlyMixin`` - hidden
navigation is never relied upon. Long-running work (backup execution)
is queued and spawned detached; HTTP handlers stay thin and delegate
to services.
"""
from __future__ import annotations

import shutil
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods

from audit.services import log_audit

from .forms import (
    DestinationForm,
    ProtectBackupForm,
    RetentionForm,
    RestoreConfirmForm,
    RestoreRequestForm,
)
from .models import (
    BackupAlert,
    BackupDestination,
    BackupRecord,
    BackupRetentionPolicy,
    BackupRestoreJob,
    BackupTransfer,
)
from .permissions import super_administrator_required
from .services import (
    backup_encryption,
    backup_service,
    backup_verification,
    destination_service,
    gdrive_service,
    restoration_service,
    retention_service,
    transfer_service,
)
from .services.backup_scheduler import next_scheduled_run


# --- overview dashboard -----------------------------------------------------


@super_administrator_required
@require_GET
def dashboard(request):
    now = timezone.now()
    records = BackupRecord.objects.all()
    transfers = BackupTransfer.objects.all()

    completed = records.filter(creation_status=BackupRecord.CreationStatus.COMPLETED)
    failed = records.filter(creation_status=BackupRecord.CreationStatus.FAILED)
    last_success = completed.order_by("-completed_at").first()
    last_transfer = transfers.filter(
        status=BackupTransfer.TransferStatus.VERIFIED,
        verified_at__isnull=False,
    ).select_related("destination").order_by("-verified_at").first()

    pending_transfers = transfers.filter(
        status=BackupTransfer.TransferStatus.PENDING,
        backup__creation_status=BackupRecord.CreationStatus.COMPLETED,
    ).count()
    failed_transfers = transfers.filter(
        status=BackupTransfer.TransferStatus.FAILED,
    ).count()
    verified_copies = transfers.filter(
        status=BackupTransfer.TransferStatus.VERIFIED,
    ).count()
    fleet = destination_service.fleet_health()
    protected = records.filter(is_protected=True).count()
    open_alerts = BackupAlert.objects.filter(is_resolved=False)

    storage = _storage_stats()

    # Overall health: green when a recent success + no failed jobs in the
    # last 24h + no critical open alerts; amber when something needs
    # attention; red on recent failures.
    recent_failures = failed.filter(
        completed_at__gte=now - timedelta(hours=24)
    ).count()
    critical_alerts = open_alerts.filter(severity=BackupAlert.Severity.CRITICAL).count()
    if critical_alerts or recent_failures:
        health = "critical"
    elif not last_success or failed_transfers or open_alerts.exists():
        health = "warning"
    else:
        health = "healthy"

    context = {
        "health": health,
        "last_success": last_success,
        "last_transfer": last_transfer,
        "pending_transfers": pending_transfers,
        "failed_transfers": failed_transfers,
        "verified_copies": verified_copies,
        "fleet": fleet,
        "protected_count": protected,
        "failed_jobs": failed.count(),
        "total_backups": records.count(),
        "completed_count": completed.count(),
        "storage": storage,
        "open_alerts": open_alerts[:10],
        "open_alert_count": open_alerts.count(),
        "next_run": next_scheduled_run(),
        "encryption": backup_encryption.describe(),
        "recent_backups": records.select_related("created_by")[:8],
        "retention": retention_service.retention_stats(),
        "backup_enabled": settings.CODEAXIS_BACKUP_ENABLED,
        # Local metadata only - never contacts Google during rendering.
        "gdrive": gdrive_service.dashboard_summary(),
    }
    return render(request, "backup_management/dashboard.html", context)


def _storage_stats() -> dict:
    root = Path(settings.CODEAXIS_BACKUP_STORAGE_PATH)
    root.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(root)
    stored_bytes = (
        BackupRecord.objects.filter(
            creation_status=BackupRecord.CreationStatus.COMPLETED,
        ).aggregate(total=Sum("final_size"))["total"]
        or 0
    )
    protected_bytes = (
        BackupRecord.objects.filter(
            is_protected=True,
            creation_status=BackupRecord.CreationStatus.COMPLETED,
        ).aggregate(total=Sum("final_size"))["total"]
        or 0
    )
    db_bytes = (
        BackupRecord.objects.filter(
            content_kind=BackupRecord.ContentKind.DATABASE,
            creation_status=BackupRecord.CreationStatus.COMPLETED,
        ).aggregate(total=Sum("final_size"))["total"]
        or 0
    )
    media_bytes = (
        BackupRecord.objects.filter(
            content_kind=BackupRecord.ContentKind.MEDIA,
            creation_status=BackupRecord.CreationStatus.COMPLETED,
        ).aggregate(total=Sum("final_size"))["total"]
        or 0
    )
    oldest = BackupRecord.objects.filter(
        creation_status=BackupRecord.CreationStatus.COMPLETED,
    ).order_by("created_at").first()
    used_pct = round((usage.used / usage.total) * 100, 1) if usage.total else 0
    return {
        "total": usage.total,
        "used": usage.used,
        "free": usage.free,
        "used_percent": used_pct,
        "backup_bytes": stored_bytes,
        "protected_bytes": protected_bytes,
        "db_bytes": db_bytes,
        "media_bytes": media_bytes,
        "oldest": oldest,
        "low_threshold": settings.CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD,
        "low": used_pct >= (100 - settings.CODEAXIS_BACKUP_LOW_STORAGE_THRESHOLD),
    }


# --- backup actions ---------------------------------------------------------


@super_administrator_required
@require_http_methods(["POST"])
def backup_now(request):
    """Queue a manual backup and spawn detached execution (no long work here)."""
    if not settings.CODEAXIS_BACKUP_ENABLED:
        messages.error(request, "Backup management is disabled by configuration.")
        return redirect("backup_management:dashboard")
    kind = request.POST.get("kind", BackupRecord.ContentKind.DATABASE)
    if kind not in BackupRecord.ContentKind.values:
        kind = BackupRecord.ContentKind.DATABASE
    try:
        record = backup_service.queue_backup(
            BackupRecord.BackupType.MANUAL,
            kind,
            created_by=request.user,
            request=request,
        )
    except backup_service.BackupEngineError as exc:
        messages.error(request, str(exc))
        return redirect("backup_management:dashboard")

    spawned = backup_service.spawn_detached_job(record)
    if spawned:
        messages.success(
            request,
            f"Backup {record.backup_id} queued and started. "
            "Refresh to watch its status.",
        )
    else:
        messages.warning(
            request,
            f"Backup {record.backup_id} queued; the scheduler will start it shortly.",
        )
    return redirect("backup_management:backup_details", pk=record.pk)


@super_administrator_required
@require_GET
def backup_history(request):
    qs = BackupRecord.objects.select_related("created_by").order_by("-created_at")

    q = request.GET.get("q", "").strip()
    btype = request.GET.get("type", "")
    kind = request.GET.get("kind", "")
    status = request.GET.get("status", "")
    protection = request.GET.get("protection", "")

    if q:
        qs = qs.filter(
            Q(backup_id__icontains=q)
            | Q(filename__icontains=q)
            | Q(database_name__icontains=q)
        )
    if btype in BackupRecord.BackupType.values:
        qs = qs.filter(backup_type=btype)
    if kind in BackupRecord.ContentKind.values:
        qs = qs.filter(content_kind=kind)
    if status in BackupRecord.CreationStatus.values:
        qs = qs.filter(creation_status=status)
    if protection == "protected":
        qs = qs.filter(is_protected=True)
    elif protection == "unprotected":
        qs = qs.filter(is_protected=False)

    paginator = Paginator(qs, 20)
    page = paginator.get_page(request.GET.get("page"))
    return render(request, "backup_management/backup_history.html", {
        "page": page,
        "raw": request.GET,
        "types": BackupRecord.BackupType.choices,
        "kinds": BackupRecord.ContentKind.choices,
        "statuses": BackupRecord.CreationStatus.choices,
        "filter_q": q,
        "filter_type": btype,
        "filter_kind": kind,
        "filter_status": status,
        "filter_protection": protection,
    })


@super_administrator_required
@require_GET
def backup_details(request, pk):
    record = get_object_or_404(
        BackupRecord.objects.select_related("created_by", "protected_by"), pk=pk,
    )
    transfers = record.transfers.select_related("destination")
    summary = transfer_service.transfer_summary(record)
    problems = (
        backup_verification.verify_record(record)
        if record.creation_status == BackupRecord.CreationStatus.COMPLETED
        else []
    )
    metadata = backup_verification.recovery_metadata(record)
    return render(request, "backup_management/backup_details.html", {
        "record": record,
        "transfers": transfers,
        "summary": summary,
        "problems": problems,
        "metadata": metadata,
        "restore_jobs": record.restore_jobs.select_related("initiated_by")[:5],
    })


@super_administrator_required
@require_http_methods(["POST"])
def protect_backup(request, pk):
    record = get_object_or_404(BackupRecord, pk=pk)
    form = ProtectBackupForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Protection reason is required.")
        return redirect("backup_management:backup_details", pk=pk)
    if record.is_protected:
        messages.info(request, "This backup is already protected.")
        return redirect("backup_management:backup_details", pk=pk)
    retention_service.protect_backup(
        record, reason=form.cleaned_data["reason"],
        user=request.user, request=request,
    )
    messages.success(
        request,
        f"Backup {record.backup_id} protected - it will never auto-expire.",
    )
    return redirect("backup_management:backup_details", pk=pk)


@super_administrator_required
@require_http_methods(["POST"])
def unprotect_backup(request, pk):
    record = get_object_or_404(BackupRecord, pk=pk)
    if not record.is_protected:
        messages.info(request, "This backup is not protected.")
        return redirect("backup_management:backup_details", pk=pk)
    retention_service.unprotect_backup(
        record, user=request.user, request=request,
    )
    messages.success(
        request,
        f"Backup {record.backup_id} unprotected. It is only eligible for "
        "future retention evaluation - nothing was deleted.",
    )
    return redirect("backup_management:backup_details", pk=pk)


@super_administrator_required
@require_http_methods(["POST"])
def retry_transfer(request, pk):
    transfer = get_object_or_404(
        BackupTransfer.objects.select_related("backup", "destination"), pk=pk,
    )
    try:
        transfer_service.retry_transfer(transfer, request=request)
        messages.success(
            request,
            f"Retry queued for {transfer.backup.backup_id} -> "
            f"{transfer.destination.name}.",
        )
    except transfer_service.TransferError as exc:
        messages.error(request, str(exc))
    return redirect("backup_management:backup_details", pk=transfer.backup_id)


@super_administrator_required
@require_GET
def download_metadata(request, pk):
    """Download the recovery manifest (JSON, no secrets)."""
    import io
    import json as json_lib

    record = get_object_or_404(BackupRecord, pk=pk)
    if record.creation_status != BackupRecord.CreationStatus.COMPLETED:
        raise Http404("Manifest not available for incomplete backups.")
    metadata = backup_verification.recovery_metadata(record)
    payload = json_lib.dumps(metadata, indent=2).encode("utf-8")
    log_audit(
        action="BACKUP_METADATA_DOWNLOADED",
        request=request,
        entity=record,
        description=f"Recovery manifest downloaded for {record.backup_id}.",
    )
    response = FileResponse(
        io.BytesIO(payload),
        content_type="application/json",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="{record.backup_id}-manifest.json"'
    )
    return response


# --- destinations -----------------------------------------------------------


@super_administrator_required
@require_GET
def destination_list(request):
    # The Google Drive destination has its own dedicated section with its
    # own connection workflow; the table below lists agent/local devices.
    destinations = BackupDestination.objects.exclude(
        destination_type=BackupDestination.DestinationType.GOOGLE_DRIVE,
    )
    rows = []
    for destination in destinations:
        rows.append({
            "destination": destination,
            "health": destination_service.device_health(destination),
            "credential": destination.device_credential
            if hasattr(destination, "device_credential") else None,
        })
    return render(request, "backup_management/destination_list.html", {
        "rows": rows,
        "sftp_enabled": settings.CODEAXIS_BACKUP_SFTP_ENABLED,
        "gdrive": gdrive_service.dashboard_summary(),
    })


@super_administrator_required
@require_http_methods(["GET", "POST"])
def destination_create(request):
    form = DestinationForm(request.POST or None)
    token = None
    if request.method == "POST" and form.is_valid():
        try:
            destination, token = destination_service.register_destination(
                name=form.cleaned_data["name"],
                destination_type=form.cleaned_data["destination_type"],
                config=form.cleaned_data["config"],
                created_by=request.user,
                request=request,
            )
        except destination_service.DestinationError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(
                request,
                f"Destination '{destination.name}' registered. Copy the "
                "device token now - it is shown only once.",
            )
            return render(
                request,
                "backup_management/destination_form.html",
                {"form": None, "created": destination, "token": token},
            )
    return render(
        request, "backup_management/destination_form.html", {"form": form},
    )


@super_administrator_required
@require_http_methods(["GET", "POST"])
def destination_update(request, pk):
    destination = get_object_or_404(BackupDestination, pk=pk)
    if destination.destination_type == BackupDestination.DestinationType.GOOGLE_DRIVE:
        messages.info(
            request,
            "Google Drive is configured from its own section - use the "
            "Google Drive Backup panel on this page.",
        )
        return redirect("backup_management:destination_list")
    form = DestinationForm(request.POST or None, instance=destination)
    if request.method == "POST" and form.is_valid():
        form.save()
        log_audit(
            action="BACKUP_DESTINATION_MODIFIED",
            request=request,
            entity=destination,
            description=f"Destination '{destination.name}' updated.",
        )
        messages.success(request, f"Destination '{destination.name}' updated.")
        return redirect("backup_management:destination_list")
    return render(request, "backup_management/destination_form.html", {
        "form": form, "destination": destination,
    })


@super_administrator_required
@require_http_methods(["POST"])
def destination_toggle(request, pk):
    destination = get_object_or_404(BackupDestination, pk=pk)
    if destination.destination_type == BackupDestination.DestinationType.GOOGLE_DRIVE:
        messages.info(
            request,
            "Google Drive is enabled or disabled from its own section - "
            "use the Google Drive Backup panel on this page.",
        )
        return redirect("backup_management:destination_list")
    enable = request.POST.get("action") == "enable"
    result = destination_service.set_destination_enabled(
        destination, enable, request=request, user=request.user,
    )
    if not result["ok"]:
        # Pending transfers: require explicit confirmation.
        if request.POST.get("confirm") == "1":
            destination.is_enabled = False
            destination.save(update_fields=["is_enabled", "updated_at"])
            log_audit(
                action="BACKUP_DESTINATION_DISABLED",
                request=request,
                entity=destination,
                description=(
                    f"Destination '{destination.name}' disabled with "
                    f"{result['pending']} pending transfer(s) confirmed by admin."
                ),
            )
            messages.warning(
                request,
                f"'{destination.name}' disabled with {result['pending']} "
                "pending transfer(s) paused. Existing files were not deleted.",
            )
        else:
            messages.warning(request, result["warning"])
        return redirect("backup_management:destination_list")
    messages.success(
        request,
        f"Destination '{destination.name}' "
        f"{'enabled' if enable else 'disabled'}.",
    )
    return redirect("backup_management:destination_list")


@super_administrator_required
@require_http_methods(["POST"])
def destination_revoke(request, pk):
    destination = get_object_or_404(BackupDestination, pk=pk)
    try:
        destination_service.revoke_credential(destination, request=request)
        messages.success(
            request,
            f"Device credential for '{destination.name}' revoked. New "
            "authenticated transfers are blocked; existing backup files "
            "were not deleted.",
        )
    except destination_service.DestinationError as exc:
        messages.error(request, str(exc))
    return redirect("backup_management:destination_list")


@super_administrator_required
@require_http_methods(["POST"])
def destination_rotate(request, pk):
    destination = get_object_or_404(BackupDestination, pk=pk)
    try:
        token = destination_service.rotate_token(destination, request=request)
    except destination_service.DestinationError as exc:
        messages.error(request, str(exc))
        return redirect("backup_management:destination_list")
    return render(request, "backup_management/destination_form.html", {
        "rotated": destination, "token": token, "form": None,
    })


# --- retention --------------------------------------------------------------


@super_administrator_required
@require_http_methods(["GET", "POST"])
def retention_settings(request):
    policy = BackupRetentionPolicy.get_solo()
    stats = retention_service.retention_stats()
    if request.method == "POST":
        if request.POST.get("action") == "run_retention":
            summary = retention_service.run_retention(user=request.user)
            if summary.get("skipped"):
                messages.info(request, summary.get("reason", "Skipped."))
            else:
                messages.success(
                    request,
                    f"Retention run complete: {len(summary['deleted'])} deleted, "
                    f"{len(summary['retained'])} retained, "
                    f"{len(summary['failed'])} failed.",
                )
            return redirect("backup_management:retention_settings")
        form = RetentionForm(request.POST, instance=policy)
        if form.is_valid():
            if request.POST.get("confirm") != "1":
                messages.warning(
                    request,
                    "Confirm the retention change by ticking the confirmation "
                    "box - shorter retention can affect future deletion "
                    "eligibility (all safety checks still apply).",
                )
            else:
                policy = form.save(commit=False)
                policy.updated_by = request.user
                policy.save()
                log_audit(
                    action="RETENTION_POLICY_CHANGED",
                    request=request,
                    user=request.user,
                    entity=policy,
                    description="Backup retention policy updated.",
                    old_value={
                        "daily": stats["policy"].daily_retention_days,
                        "weekly": stats["policy"].weekly_retention_weeks,
                        "monthly": stats["policy"].monthly_retention_months,
                    },
                    new_value={
                        "daily": policy.daily_retention_days,
                        "weekly": policy.weekly_retention_weeks,
                        "monthly": policy.monthly_retention_months,
                        "enabled": policy.is_enabled,
                    },
                )
                messages.success(
                    request,
                    "Retention policy saved. Deletion still requires every "
                    "safety check (verified external copy, no protection, ...).",
                )
                return redirect("backup_management:retention_settings")
    else:
        form = RetentionForm(instance=policy)
    return render(request, "backup_management/retention_settings.html", {
        "form": form, "policy": policy, "stats": stats,
        "next_run": next_scheduled_run(),
    })


@super_administrator_required
@require_GET
def protected_backups(request):
    records = BackupRecord.objects.filter(
        is_protected=True,
    ).select_related("protected_by", "created_by").order_by("-protected_at")
    paginator = Paginator(records, 20)
    page = paginator.get_page(request.GET.get("page"))
    return render(request, "backup_management/protected_backups.html", {
        "page": page,
    })


# --- alerts -----------------------------------------------------------------


@super_administrator_required
@require_GET
def alerts_list(request):
    qs = BackupAlert.objects.select_related("backup", "destination", "resolved_by")
    state = request.GET.get("state", "open")
    if state == "resolved":
        qs = qs.filter(is_resolved=True)
    else:
        qs = qs.filter(is_resolved=False)
        state = "open"
    severity = request.GET.get("severity", "")
    if severity in BackupAlert.Severity.values:
        qs = qs.filter(severity=severity)
    paginator = Paginator(qs, 20)
    page = paginator.get_page(request.GET.get("page"))
    return render(request, "backup_management/alerts.html", {
        "page": page, "state": state, "severity": severity,
        "severities": BackupAlert.Severity.choices,
        "open_count": BackupAlert.objects.filter(is_resolved=False).count(),
    })


@super_administrator_required
@require_http_methods(["POST"])
def alert_resolve(request, pk):
    alert = get_object_or_404(BackupAlert, pk=pk)
    from .services.alert_service import resolve_alert

    resolve_alert(alert, user=request.user)
    log_audit(
        action="BACKUP_ALERT_RESOLVED",
        request=request,
        entity=alert,
        description=f"Alert {alert.alert_type} resolved by administrator.",
    )
    messages.success(request, "Alert resolved.")
    return redirect("backup_management:alerts_list")


# --- recovery center / restoration ------------------------------------------


@super_administrator_required
@require_GET
def recovery_center(request):
    candidates = BackupRecord.objects.filter(
        creation_status=BackupRecord.CreationStatus.COMPLETED,
    ).select_related("created_by").order_by("-created_at")
    rows = []
    for record in candidates:
        eligibility = restoration_service.evaluate_recovery_eligibility(record)
        rows.append({
            "record": record,
            "eligibility": eligibility,
            "verified_external": record.transfers.filter(
                status=BackupTransfer.TransferStatus.VERIFIED,
            ).count(),
            "overall_transfer": transfer_service.transfer_summary(record)["overall"],
        })
    active_jobs = BackupRestoreJob.objects.filter(
        status__in=[
            BackupRestoreJob.Status.INITIATED,
            BackupRestoreJob.Status.PRE_BACKUP,
            BackupRestoreJob.Status.RESTORING,
        ],
    ).select_related("backup", "initiated_by")
    recent_jobs = BackupRestoreJob.objects.exclude(
        status__in=[
            BackupRestoreJob.Status.INITIATED,
            BackupRestoreJob.Status.PRE_BACKUP,
            BackupRestoreJob.Status.RESTORING,
        ],
    ).select_related("backup", "initiated_by")[:10]
    return render(request, "backup_management/recovery_center.html", {
        "rows": rows,
        "active_jobs": active_jobs,
        "recent_jobs": recent_jobs,
        "production_db": settings.DATABASES["default"].get("NAME", ""),
    })


@super_administrator_required
@require_http_methods(["GET", "POST"])
def restore_request(request, pk):
    """Step 1: choose target mode; shows warnings + backup details."""
    record = get_object_or_404(BackupRecord, pk=pk)
    eligibility = restoration_service.evaluate_recovery_eligibility(record)
    if not eligibility["eligible"]:
        messages.error(
            request,
            "This backup is not eligible for restoration - resolve the "
            "failed checks first.",
        )
        return redirect("backup_management:recovery_center")

    form = RestoreRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        target_mode = form.cleaned_data["target_mode"]
        target_database = (form.cleaned_data.get("target_database") or "").strip()
        if target_mode == "PRODUCTION":
            production_db = settings.DATABASES["default"].get("NAME", "")
            if target_database and target_database != production_db:
                form.add_error(
                    "target_database",
                    f"Production confirmation must match '{production_db}'.",
                )
            else:
                target_database = production_db
        elif not target_database:
            target_database = (
                f"codeaxis_recovery_{timezone.localtime().strftime('%Y%m%d_%H%M%S')}"
            )
        job = restoration_service.initiate_restore(
            record,
            target_mode=target_mode,
            target_database=target_database,
            initiated_by=request.user,
            request=request,
        )
        return redirect("backup_management:restore_confirmation", pk=job.pk)

    return render(request, "backup_management/restore_confirmation.html", {
        "stage": "request",
        "record": record,
        "eligibility": eligibility,
        "form": form,
    })


@super_administrator_required
@require_http_methods(["GET", "POST"])
def restore_confirmation(request, pk):
    """Step 2: password re-auth + typed confirmation, then execute."""
    job = get_object_or_404(
        BackupRestoreJob.objects.select_related("backup", "initiated_by"), pk=pk,
    )
    if job.initiated_by_id != request.user.id:
        # Only the initiating Super Administrator may confirm.
        raise PermissionDenied("Only the administrator who initiated this "
                               "restore may confirm it.")
    if job.status not in (
        BackupRestoreJob.Status.INITIATED,
        BackupRestoreJob.Status.PRE_BACKUP,
    ):
        messages.info(request, f"This restore job is {job.status.lower()}.")
        return redirect("backup_management:recovery_center")

    record = job.backup
    if request.method == "POST":
        action = request.POST.get("action", "run")
        if action == "cancel":
            try:
                restoration_service.cancel_restore(
                    job, user=request.user, request=request,
                )
                messages.success(request, "Restore cancelled before execution.")
            except restoration_service.RestoreError as exc:
                messages.error(request, str(exc))
            return redirect("backup_management:recovery_center")

        form = RestoreConfirmForm(
            request.POST, expected_backup_id=record.backup_id,
        )
        if form.is_valid():
            if not request.user.check_password(form.cleaned_data["password"]):
                log_audit(
                    action="RESTORE_REAUTH_FAILED",
                    request=request,
                    entity=job,
                    description="Password re-authentication failed for restore.",
                    result_status="FAILURE",
                )
                form.add_error("password", "Password is incorrect.")
            else:
                try:
                    # 1) Pre-restoration backup (created + verified first).
                    restoration_service.create_pre_restore_backup(job)
                    # 2) Execute the restore.
                    job = restoration_service.execute_restore(
                        job,
                        production_confirmation=(
                            settings.DATABASES["default"].get("NAME", "")
                            if job.target_mode == BackupRestoreJob.TargetMode.PRODUCTION
                            else None
                        ),
                    )
                    messages.success(
                        request,
                        f"Restore completed into '{job.target_database}'.",
                    )
                    return redirect("backup_management:recovery_center")
                except (
                    restoration_service.RestoreError,
                    backup_service.BackupEngineError,
                ) as exc:
                    messages.error(request, str(exc))
                    return redirect("backup_management:recovery_center")
        return render(request, "backup_management/restore_confirmation.html", {
            "stage": "confirm",
            "job": job,
            "record": record,
            "form": form,
        })

    form = RestoreConfirmForm(expected_backup_id=record.backup_id)
    return render(request, "backup_management/restore_confirmation.html", {
        "stage": "confirm",
        "job": job,
        "record": record,
        "form": form,
    })
