"""Backup & Recovery Management URLs.

Dashboard routes are super-administrator-only (enforced server-side in
every view). Agent API routes authenticate with device bearer tokens.
Mounted at ``/system/backups/`` in the project URLconf.
"""
from django.urls import path

from . import agent_views, gdrive_views, views

app_name = "backup_management"

urlpatterns = [
    # Overview dashboard
    path("", views.dashboard, name="dashboard"),
    path("dashboard/", views.dashboard, name="dashboard_alias"),

    # Backup history & actions
    path("history/", views.backup_history, name="backup_history"),
    path("backups/<uuid:pk>/", views.backup_details, name="backup_details"),
    path("backups/<uuid:pk>/protect/", views.protect_backup, name="protect_backup"),
    path("backups/<uuid:pk>/unprotect/", views.unprotect_backup, name="unprotect_backup"),
    path("backups/<uuid:pk>/metadata/", views.download_metadata, name="download_metadata"),
    path("backups/now/", views.backup_now, name="backup_now"),
    path("transfers/<int:pk>/retry/", views.retry_transfer, name="retry_transfer"),

    # Destinations
    path("destinations/", views.destination_list, name="destination_list"),
    path("destinations/add/", views.destination_create, name="destination_create"),
    path("destinations/<uuid:pk>/edit/", views.destination_update, name="destination_update"),
    path("destinations/<uuid:pk>/toggle/", views.destination_toggle, name="destination_toggle"),
    path("destinations/<uuid:pk>/revoke/", views.destination_revoke, name="destination_revoke"),
    path("destinations/<uuid:pk>/rotate/", views.destination_rotate, name="destination_rotate"),

    # Google Drive destination (optional second destination; super-admin only)
    path("gdrive/toggle/", gdrive_views.gdrive_toggle, name="gdrive_toggle"),
    path("gdrive/connect/", gdrive_views.gdrive_connect, name="gdrive_connect"),
    path("gdrive/callback/", gdrive_views.gdrive_callback, name="gdrive_callback"),
    path("gdrive/disconnect/", gdrive_views.gdrive_disconnect, name="gdrive_disconnect"),
    path("gdrive/test/", gdrive_views.gdrive_test, name="gdrive_test"),
    path("gdrive/folder/", gdrive_views.gdrive_folder, name="gdrive_folder"),
    path("gdrive/folder/save/", gdrive_views.gdrive_folder_save, name="gdrive_folder_save"),

    # Retention & protection
    path("retention/", views.retention_settings, name="retention_settings"),
    path("protected/", views.protected_backups, name="protected_backups"),

    # Alerts
    path("alerts/", views.alerts_list, name="alerts_list"),
    path("alerts/<int:pk>/resolve/", views.alert_resolve, name="alert_resolve"),

    # Recovery center / restoration (manual only)
    path("recovery/", views.recovery_center, name="recovery_center"),
    path("recovery/<uuid:pk>/request/", views.restore_request, name="restore_request"),
    path("recovery/jobs/<int:pk>/confirm/", views.restore_confirmation, name="restore_confirmation"),

    # External device agent API (bearer-token authenticated, CSRF-exempt)
    path("api/agent/enroll/", agent_views.agent_enroll, name="agent_enroll"),
    path("api/agent/heartbeat/", agent_views.agent_heartbeat, name="agent_heartbeat"),
    path("api/agent/backups/pending/", agent_views.agent_pending_backups, name="agent_pending"),
    path(
        "api/agent/transfers/<int:transfer_id>/claim/",
        agent_views.agent_claim_transfer,
        name="agent_claim",
    ),
    path(
        "api/agent/transfers/<int:transfer_id>/receipt/",
        agent_views.agent_submit_receipt,
        name="agent_receipt",
    ),
    path(
        "api/agent/transfers/<int:transfer_id>/failure/",
        agent_views.agent_report_failure,
        name="agent_failure",
    ),
]
