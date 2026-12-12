"""System health report export (CSV and PDF).

CSV follows the existing ``reports.services.generate_csv`` convention
(formula-injection safe). PDF uses ReportLab, already a project
dependency for certificates. Both are super-administrator only and are
assembled from stored monitoring data - no live checks run during export.
"""
from __future__ import annotations

from django.utils import timezone

from reports.services import generate_csv

from .constants import SERVICE_LABELS, SERVICE_NAMES, service_label
from ..models import HealthCheckResult, SystemAlert, SystemHealthSnapshot
from .health_aggregator import latest_results


def _fmt(value) -> str:
    if value is None:
        return "Not available"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


def collect_report_data() -> dict:
    """Assemble the full health report payload from stored rows only."""
    now = timezone.now()
    snapshot = SystemHealthSnapshot.objects.first()
    latest = latest_results()

    from .health_aggregator import health_counts

    counts = health_counts()

    open_alerts = list(
        SystemAlert.objects.filter(
            status__in=[
                SystemAlert.Status.DETECTED,
                SystemAlert.Status.ACTIVE,
                SystemAlert.Status.ACKNOWLEDGED,
            ]
        )[:100]
    )
    resolved_alerts = list(
        SystemAlert.objects.filter(status=SystemAlert.Status.RESOLVED).order_by(
            "-resolved_at"
        )[:50]
    )

    services = []
    for name in SERVICE_NAMES:
        result = latest.get(name)
        services.append(
            {
                "service": SERVICE_LABELS.get(name, name),
                "status": result.status if result else "NOT_CHECKED",
                "message": result.message if result else "No check result stored.",
                "checked_at": (
                    timezone.localtime(result.checked_at).strftime("%d %b %Y, %H:%M:%S")
                    if result
                    else "-"
                ),
                "duration_ms": result.duration_ms if result else None,
            }
        )

    db_result = latest.get("database")
    email_result = latest.get("email")
    storage_result = latest.get("storage")
    backup_result = latest.get("backups")

    from backup_management.models import BackupRecord

    recent_backups = list(
        BackupRecord.objects.order_by("-created_at").values(
            "backup_id", "backup_type", "content_kind", "creation_status",
            "final_size", "completed_at", "failure_reason",
        )[:15]
    )

    return {
        "generated_at": now,
        "generated_at_local": timezone.localtime(now).strftime("%d %b %Y, %H:%M:%S %Z"),
        "overall_status": snapshot.overall_status if snapshot else "UNKNOWN",
        "snapshot_at": (
            timezone.localtime(snapshot.created_at).strftime("%d %b %Y, %H:%M:%S")
            if snapshot
            else "-"
        ),
        "counts": counts,
        "services": services,
        "database": (db_result.metrics if db_result else {}),
        "email": (email_result.metrics if email_result else {}),
        "storage": (storage_result.metrics if storage_result else {}),
        "backups": (backup_result.metrics if backup_result else {}),
        "recent_backups": recent_backups,
        "open_alerts": open_alerts,
        "resolved_alerts": resolved_alerts,
    }


def build_csv(data: dict) -> str:
    headers = ("Section", "Item", "Value")
    rows: list[list] = []

    rows.append(["Summary", "Report generated at", data["generated_at_local"]])
    rows.append(["Summary", "Overall health", data["overall_status"]])
    rows.append(["Summary", "Last snapshot", data["snapshot_at"]])
    counts = data["counts"]
    for key, label in (
        ("HEALTHY", "Healthy services"),
        ("WARNING", "Warning services"),
        ("CRITICAL", "Critical services"),
        ("UNAVAILABLE", "Unavailable services"),
        ("UNKNOWN", "Unknown services"),
        ("NOT_CONFIGURED", "Not configured services"),
        ("missing", "Services without a stored check"),
    ):
        rows.append(["Summary", label, counts.get(key, 0)])

    for svc in data["services"]:
        rows.append(
            [
                "Service health",
                svc["service"],
                f"{svc['status']} - checked {svc['checked_at']} - {svc['message']}",
            ]
        )

    for section, payload in (
        ("Database health", data["database"]),
        ("Email health", data["email"]),
        ("Storage utilization", data["storage"]),
        ("Backup status", data["backups"]),
    ):
        for key, value in sorted((payload or {}).items()):
            if isinstance(value, (dict, list)):
                continue
            rows.append([section, key.replace("_", " ").title(), _fmt(value)])

    for backup in data["recent_backups"]:
        rows.append(
            [
                "Backup history",
                backup["backup_id"],
                f"{backup['backup_type']} {backup['content_kind']} "
                f"{backup['creation_status']} "
                f"size={_fmt(backup['final_size'])} "
                f"completed={_fmt(backup['completed_at'])}",
            ]
        )

    for alert in data["open_alerts"]:
        rows.append(
            [
                "Active alerts",
                alert.title,
                f"[{alert.severity}] {alert.status} - service={alert.service_name} "
                f"first={alert.first_detected_at:%d %b %Y %H:%M} "
                f"occurrences={alert.occurrence_count}",
            ]
        )
    for alert in data["resolved_alerts"]:
        rows.append(
            [
                "Resolved incidents",
                alert.title,
                f"[{alert.severity}] resolved={alert.resolved_at or '-'} "
                f"{alert.resolution_details[:160]}",
            ]
        )

    if not data["open_alerts"]:
        rows.append(["Active alerts", "-", "No active alerts."])
    if not data["resolved_alerts"]:
        rows.append(["Resolved incidents", "-", "No resolved incidents recorded."])

    return generate_csv(headers, rows)


def build_pdf(data: dict) -> bytes:
    from io import BytesIO

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title="CodeAxis System Health Report",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "HealthTitle", parent=styles["Title"], alignment=TA_LEFT, fontSize=16,
        textColor=colors.HexColor("#0a1a33"),
    )
    heading_style = ParagraphStyle(
        "HealthHeading", parent=styles["Heading2"], fontSize=11,
        textColor=colors.HexColor("#1d4ed8"), spaceBefore=8, spaceAfter=4,
    )
    cell_style = ParagraphStyle(
        "HealthCell", parent=styles["Normal"], fontSize=7.5, leading=9,
    )
    small_style = ParagraphStyle(
        "HealthSmall", parent=styles["Normal"], fontSize=8, leading=10,
    )

    story = [
        Paragraph("CodeAxis System Health Report", title_style),
        Paragraph(
            f"Generated: {data['generated_at_local']} &nbsp;|&nbsp; "
            f"Overall: <b>{data['overall_status']}</b> &nbsp;|&nbsp; "
            f"Last snapshot: {data['snapshot_at']}",
            small_style,
        ),
        Spacer(1, 6),
        Paragraph("Service health summary", heading_style),
    ]

    service_rows = [
        [
            Paragraph("<b>Service</b>", cell_style),
            Paragraph("<b>Status</b>", cell_style),
            Paragraph("<b>Last checked</b>", cell_style),
            Paragraph("<b>Message</b>", cell_style),
        ]
    ]
    for svc in data["services"]:
        service_rows.append(
            [
                Paragraph(svc["service"], cell_style),
                Paragraph(svc["status"], cell_style),
                Paragraph(svc["checked_at"], cell_style),
                Paragraph(svc["message"][:220], cell_style),
            ]
        )
    table = Table(service_rows, colWidths=[42 * mm, 26 * mm, 34 * mm, 78 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#12294a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#60a5fa")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1),
                 [colors.white, colors.HexColor("#f2f6fc")]),
            ]
        )
    )
    story.append(table)

    def metric_section(title: str, payload: dict, skip: tuple = ()):
        story.append(Paragraph(title, heading_style))
        rows = [[Paragraph("<b>Metric</b>", cell_style), Paragraph("<b>Value</b>", cell_style)]]
        for key, value in sorted((payload or {}).items()):
            if key in skip or isinstance(value, (dict, list)):
                continue
            rows.append(
                [
                    Paragraph(key.replace("_", " ").title(), cell_style),
                    Paragraph(_fmt(value)[:300], cell_style),
                ]
            )
        if len(rows) == 1:
            rows.append([Paragraph("-", cell_style), Paragraph("Not available", cell_style)])
        t = Table(rows, colWidths=[60 * mm, 120 * mm])
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#12294a")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#60a5fa")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(t)

    metric_section("Database health", data["database"])
    metric_section("Email health", data["email"])
    metric_section("Storage utilization", data["storage"])
    metric_section("Backup status", data["backups"],
                   skip=("next_run", "legacy", "artifact"))

    story.append(Paragraph("Active alerts", heading_style))
    alert_rows = [
        [
            Paragraph("<b>Severity</b>", cell_style),
            Paragraph("<b>Service</b>", cell_style),
            Paragraph("<b>Title</b>", cell_style),
            Paragraph("<b>First detected</b>", cell_style),
            Paragraph("<b>Status</b>", cell_style),
        ]
    ]
    if data["open_alerts"]:
        for alert in data["open_alerts"]:
            alert_rows.append(
                [
                    Paragraph(alert.severity, cell_style),
                    Paragraph(alert.service_name, cell_style),
                    Paragraph(alert.title[:80], cell_style),
                    Paragraph(
                        timezone.localtime(alert.first_detected_at).strftime(
                            "%d %b %Y %H:%M"
                        ),
                        cell_style,
                    ),
                    Paragraph(alert.status, cell_style),
                ]
            )
    else:
        alert_rows.append(
            [
                Paragraph("-", cell_style),
                Paragraph("-", cell_style),
                Paragraph("No active alerts.", cell_style),
                Paragraph("-", cell_style),
                Paragraph("-", cell_style),
            ]
        )
    at = Table(alert_rows, colWidths=[24 * mm, 28 * mm, 70 * mm, 36 * mm, 24 * mm])
    at.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#12294a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#60a5fa")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(at)

    story.append(Paragraph("Recent backup history", heading_style))
    br = [
        [
            Paragraph("<b>Backup</b>", cell_style),
            Paragraph("<b>Type</b>", cell_style),
            Paragraph("<b>Status</b>", cell_style),
            Paragraph("<b>Completed</b>", cell_style),
        ]
    ]
    for backup in data["recent_backups"][:10]:
        br.append(
            [
                Paragraph(str(backup["backup_id"]), cell_style),
                Paragraph(f"{backup['backup_type']} {backup['content_kind']}", cell_style),
                Paragraph(str(backup["creation_status"]), cell_style),
                Paragraph(
                    timezone.localtime(backup["completed_at"]).strftime("%d %b %Y %H:%M")
                    if backup["completed_at"]
                    else "-",
                    cell_style,
                ),
            ]
        )
    if len(br) == 1:
        br.append(
            [
                Paragraph("-", cell_style),
                Paragraph("-", cell_style),
                Paragraph("No backups recorded.", cell_style),
                Paragraph("-", cell_style),
            ]
        )
    bt = Table(br, colWidths=[55 * mm, 45 * mm, 35 * mm, 47 * mm])
    bt.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#12294a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#60a5fa")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(bt)

    story.append(Spacer(1, 10))
    story.append(
        Paragraph(
            "This report is generated from stored monitoring snapshots. "
            "It does not prove that backups are restorable; restore testing "
            "is a separate procedure.",
            small_style,
        )
    )

    doc.build(story)
    return buffer.getvalue()
