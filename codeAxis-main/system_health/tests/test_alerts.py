"""Alert lifecycle: detection, deduplication, acknowledgement, resolution."""
from __future__ import annotations

from unittest import mock

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from notifications.models import Notification

from system_health.models import SystemAlert
from system_health.services import alerting
from system_health.services.outcome import CheckOutcome
from .helpers import make_super_admin, make_user


def _warning_outcome(message: str = "Disk usage at 75%") -> CheckOutcome:
    return CheckOutcome(
        service_name="storage",
        status="WARNING",
        message=message,
        alert_key="disk_usage",
        alert_title="Storage usage elevated",
    )


def _healthy_outcome(message: str = "Storage healthy") -> CheckOutcome:
    return CheckOutcome(
        service_name="storage",
        status="HEALTHY",
        message=message,
        alert_key="disk_usage",
    )


class AlertLifecycleTests(TestCase):
    def test_warning_creates_detected_alert(self):
        alert = alerting.evaluate_outcome(_warning_outcome())
        self.assertIsNotNone(alert)
        self.assertEqual(alert.status, SystemAlert.Status.DETECTED)
        self.assertEqual(alert.severity, SystemAlert.Severity.WARNING)
        self.assertEqual(alert.occurrence_count, 1)

    def test_repeat_failure_updates_one_alert(self):
        alerting.evaluate_outcome(_warning_outcome())
        alert = alerting.evaluate_outcome(_warning_outcome("still full"))
        self.assertEqual(SystemAlert.objects.count(), 1)
        self.assertEqual(alert.status, SystemAlert.Status.ACTIVE)
        self.assertEqual(alert.occurrence_count, 2)
        self.assertEqual(alert.description, "still full")

    def test_healthy_outcome_resolves_open_alert(self):
        alerting.evaluate_outcome(_warning_outcome())
        result = alerting.evaluate_outcome(_healthy_outcome())
        self.assertIsNone(result)
        alert = SystemAlert.objects.get()
        self.assertEqual(alert.status, SystemAlert.Status.RESOLVED)
        self.assertIsNotNone(alert.resolved_at)

    def test_new_incident_after_resolution_is_a_new_alert(self):
        alerting.evaluate_outcome(_warning_outcome())
        alerting.evaluate_outcome(_healthy_outcome())
        alerting.evaluate_outcome(_warning_outcome("again"))
        self.assertEqual(SystemAlert.objects.count(), 2)
        statuses = list(
            SystemAlert.objects.order_by("first_detected_at").values_list(
                "status", flat=True
            )
        )
        self.assertEqual(statuses, [
            SystemAlert.Status.RESOLVED,
            SystemAlert.Status.DETECTED,
        ])

    def test_acknowledged_alert_stays_open_until_healthy(self):
        alert = alerting.evaluate_outcome(_warning_outcome())
        user = make_super_admin("ackuser")
        alerting.acknowledge(alert, user=user)
        alert.refresh_from_db()
        self.assertEqual(alert.status, SystemAlert.Status.ACKNOWLEDGED)
        self.assertEqual(alert.acknowledged_by, user)

        # Still unhealthy: remains acknowledged, not resolved.
        alerting.evaluate_outcome(_warning_outcome())
        alert.refresh_from_db()
        self.assertEqual(alert.status, SystemAlert.Status.ACKNOWLEDGED)

    def test_manual_resolve(self):
        user = make_super_admin("resuser")
        alert = alerting.evaluate_outcome(_warning_outcome())
        alerting.resolve_manually(alert, user=user, details="Capacity added.")
        alert.refresh_from_db()
        self.assertEqual(alert.status, SystemAlert.Status.RESOLVED)
        self.assertEqual(alert.resolution_details, "Capacity added.")
        self.assertEqual(alert.acknowledged_by, user)

    def test_distinct_alert_keys_do_not_collapse(self):
        other = CheckOutcome(
            service_name="storage",
            status="CRITICAL",
            message="Primary path missing",
            alert_key="disk_usage",
            # Same key as the warning: different service keys differ.
        )
        alerting.evaluate_outcome(_warning_outcome())
        alerting.evaluate_outcome(
            CheckOutcome(
                service_name="database",
                status="CRITICAL",
                message="Cannot connect",
                alert_key="check_failure",
            )
        )
        self.assertEqual(SystemAlert.objects.count(), 2)
        fingerprints = set(SystemAlert.objects.values_list("fingerprint", flat=True))
        self.assertEqual(len(fingerprints), 2)
        self.assertIsNotNone(other)

    def test_critical_escalates_severity_on_same_fingerprint(self):
        alerting.evaluate_outcome(_warning_outcome())
        alerting.evaluate_outcome(
            CheckOutcome(
                service_name="storage",
                status="CRITICAL",
                message="Disk full",
                alert_key="disk_usage",
            )
        )
        alert = SystemAlert.objects.get()
        self.assertEqual(alert.severity, SystemAlert.Severity.CRITICAL)

    def test_emergency_severity_override(self):
        alerting.evaluate_outcome(
            CheckOutcome(
                service_name="storage",
                status="CRITICAL",
                message="97% full",
                alert_key="disk_usage",
                alert_severity="EMERGENCY",
            )
        )
        self.assertEqual(
            SystemAlert.objects.get().severity, SystemAlert.Severity.EMERGENCY
        )


class AlertNotificationTests(TestCase):
    def test_first_detection_notifies_super_admin_role(self):
        alerting.evaluate_outcome(_warning_outcome())
        note = Notification.objects.filter(event="SYSTEM_HEALTH_ALERT").first()
        self.assertIsNotNone(note)
        self.assertIsNone(note.recipient)
        self.assertEqual(note.recipient_role, User.Role.SUPER_ADMINISTRATOR)
        self.assertIn("/system/health/alerts/", note.link)

    def test_notification_cooldown_prevents_blasts(self):
        alerting.evaluate_outcome(_warning_outcome())
        alerting.evaluate_outcome(_warning_outcome())
        alerting.evaluate_outcome(_warning_outcome())
        self.assertEqual(
            Notification.objects.filter(event="SYSTEM_HEALTH_ALERT").count(), 1
        )

    def test_notification_disabled_per_service_is_respected(self):
        from system_health.models import HealthCheckConfiguration

        HealthCheckConfiguration.objects.create(
            service_name="storage", notification_enabled=False
        )
        alerting.evaluate_outcome(_warning_outcome())
        self.assertFalse(
            Notification.objects.filter(event="SYSTEM_HEALTH_ALERT").exists()
        )

    def test_notification_failure_never_breaks_monitoring(self):
        with mock.patch(
            "notifications.models.Notification.objects.create",
            side_effect=RuntimeError("db down"),
        ):
            alert = alerting.evaluate_outcome(_warning_outcome())
        self.assertIsNotNone(alert)
        self.assertIsNone(alert.last_notified_at)


class AlertViewTests(TestCase):
    def setUp(self):
        self.super_admin = make_super_admin("shadmin")
        self.other = make_user("admin1", User.Role.ADMINISTRATOR)
        self.alert = alerting.evaluate_outcome(_warning_outcome())

    def test_alerts_page_lists_alerts(self):
        self.client.force_login(self.super_admin)
        response = self.client.get(reverse("system_health:alerts"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Storage usage elevated")

    def test_acknowledge_action(self):
        self.client.force_login(self.super_admin)
        response = self.client.post(
            reverse("system_health:acknowledge_alert", args=[self.alert.pk]),
            {"next": "/system/health/alerts/"},
        )
        self.assertEqual(response.status_code, 302)
        self.alert.refresh_from_db()
        self.assertEqual(self.alert.status, SystemAlert.Status.ACKNOWLEDGED)
        self.assertTrue(
            response["Location"].startswith("/system/health/")
        )

    def test_resolve_action_records_details(self):
        self.client.force_login(self.super_admin)
        response = self.client.post(
            reverse("system_health:resolve_alert", args=[self.alert.pk]),
            {"resolution_details": "Cleaned up logs.", "next": "/system/health/alerts/"},
        )
        self.assertEqual(response.status_code, 302)
        self.alert.refresh_from_db()
        self.assertEqual(self.alert.status, SystemAlert.Status.RESOLVED)
        self.assertEqual(self.alert.resolution_details, "Cleaned up logs.")

    def test_other_role_cannot_manage_alerts(self):
        self.client.force_login(self.other)
        response = self.client.post(
            reverse("system_health:acknowledge_alert", args=[self.alert.pk])
        )
        self.assertEqual(response.status_code, 403)
        self.alert.refresh_from_db()
        self.assertEqual(self.alert.status, SystemAlert.Status.DETECTED)

    def test_acknowledge_missing_alert_is_404(self):
        self.client.force_login(self.super_admin)
        response = self.client.post(
            reverse("system_health:acknowledge_alert", args=[999999])
        )
        self.assertEqual(response.status_code, 404)
