"""PostgreSQL connectivity and capacity monitoring.

All queries are lightweight, read-only catalog/statistics reads wrapped in
a short transaction with a session-local ``statement_timeout`` so a stuck
monitor can never hold a connection open. No query text or student data is
ever retrieved, and existing database settings are never modified
(``SET LOCAL`` is rolled back at the end of the transaction).
"""
from __future__ import annotations

import time

from django.db import connection, transaction
from django.utils.translation import gettext_lazy as _

from .constants import DATABASE
from .outcome import CheckOutcome

_QUERY_TIMEOUT_MS = 8000


def check_database() -> CheckOutcome:
    started = time.monotonic()
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                # Literal is safe (module constant); SET does not take bind params.
                cursor.execute(f"SET LOCAL statement_timeout = {_QUERY_TIMEOUT_MS}")

                cursor.execute("SELECT 1")
                cursor.fetchone()
                latency_ms = int((time.monotonic() - started) * 1000)

                cursor.execute("SELECT version()")
                version_raw = cursor.fetchone()[0] or ""
                server_version = version_raw.split(",")[0].replace("PostgreSQL", "").strip()

                cursor.execute("SELECT pg_database_size(current_database())")
                db_size_bytes = int(cursor.fetchone()[0])

                cursor.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                )
                active_connections = int(cursor.fetchone()[0])

                cursor.execute("SHOW max_connections")
                max_connections = int(cursor.fetchone()[0])

                cursor.execute(
                    "SELECT COALESCE(EXTRACT(EPOCH FROM (now() - pg_postmaster_start_time())), NULL)"
                )
                uptime_seconds = cursor.fetchone()[0]
                uptime_seconds = int(uptime_seconds) if uptime_seconds is not None else None

                # Count only - never select query text or parameters.
                cursor.execute(
                    "SELECT count(*) FROM pg_stat_activity"
                    " WHERE state = 'active' AND datname = current_database()"
                    " AND now() - query_start > interval '60 seconds'"
                )
                long_running = int(cursor.fetchone()[0])

                cursor.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock'"
                )
                waiting_on_locks = int(cursor.fetchone()[0])
    except Exception as exc:  # noqa: BLE001 - any driver error means unavailable
        return CheckOutcome(
            service_name=DATABASE,
            status="UNAVAILABLE",
            message=_("Database connection failed: {error}").format(
                error=_scrub(str(exc))
            ),
            metrics={"connected": False},
            duration_ms=int((time.monotonic() - started) * 1000),
            alert_key="connectivity",
            alert_title="PostgreSQL database unreachable",
        )

    utilisation = round(active_connections / max_connections * 100, 1) if max_connections else None
    metrics = {
        "connected": True,
        "database_name": connection.settings_dict.get("NAME") or "",
        "server_version": server_version,
        "db_size_bytes": db_size_bytes,
        "active_connections": active_connections,
        "max_connections": max_connections,
        "connection_utilisation_pct": utilisation,
        "response_time_ms": latency_ms,
        "uptime_seconds": uptime_seconds,
        "long_running_queries": long_running,
        "waiting_on_locks": waiting_on_locks,
        "connection_errors": None,  # not exposed by PostgreSQL reliably
    }

    if utilisation is not None and utilisation >= 90:
        return CheckOutcome(
            service_name=DATABASE,
            status="CRITICAL",
            message=_(
                "Connection pool nearly exhausted: {used} of {max} connections in use."
            ).format(used=active_connections, max=max_connections),
            metrics=metrics,
            duration_ms=int((time.monotonic() - started) * 1000),
            alert_key="connection_usage",
            alert_title="PostgreSQL connection utilisation critical",
        )
    if utilisation is not None and utilisation >= 75:
        return CheckOutcome(
            service_name=DATABASE,
            status="WARNING",
            message=_(
                "Elevated connection usage: {used} of {max} connections in use."
            ).format(used=active_connections, max=max_connections),
            metrics=metrics,
            duration_ms=int((time.monotonic() - started) * 1000),
            alert_key="connection_usage",
            alert_title="PostgreSQL connection utilisation elevated",
        )
    if long_running > 0:
        return CheckOutcome(
            service_name=DATABASE,
            status="WARNING",
            message=_(
                "{count} quer{plural} running for more than 60 seconds."
            ).format(count=long_running, plural="y" if long_running == 1 else "ies"),
            metrics=metrics,
            duration_ms=int((time.monotonic() - started) * 1000),
            alert_key="long_running_queries",
            alert_title="PostgreSQL long-running queries detected",
        )

    return CheckOutcome(
        service_name=DATABASE,
        status="HEALTHY",
        message=_("Database reachable; {connections} active connection(s), {latency} ms response.").format(
            connections=active_connections, latency=latency_ms
        ),
        metrics=metrics,
        duration_ms=int((time.monotonic() - started) * 1000),
    )


def _scrub(text: str, limit: int = 300) -> str:
    """Strip anything that could carry credentials before storing/logging."""
    lowered = text.lower()
    for marker in ("password=", "password :", "password:", "secret", "token="):
        idx = lowered.find(marker)
        if idx != -1:
            text = text[: idx + len(marker)] + "***"
            lowered = text.lower()
    return text[:limit]
