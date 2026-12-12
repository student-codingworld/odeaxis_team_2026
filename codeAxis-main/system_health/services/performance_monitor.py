"""Lightweight application performance sampling.

Samples only process/OS level counters that are cheap to read. No request
middleware is added, no request payloads are captured and no per-request
database logging occurs. Metrics that CodeAxis does not currently collect
(HTTP volume, 4xx/5xx counts) are reported as not available instead of
being invented.
"""
from __future__ import annotations

import os
import time

from django.utils.translation import gettext_lazy as _

from .constants import PERFORMANCE
from .outcome import CheckOutcome

CLOCKS_PER_TICK = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100


def _load_average() -> dict | None:
    try:
        one, five, fifteen = os.getloadavg()
        return {"load1": round(one, 2), "load5": round(five, 2), "load15": round(fifteen, 2)}
    except (OSError, AttributeError):
        return None


def _cpu_count() -> int | None:
    return os.cpu_count()


def _memory_info() -> dict | None:
    """System + process memory from /proc (Linux only, best effort)."""
    info: dict = {}
    try:
        with open("/proc/meminfo") as handle:
            for line in handle:
                key, _, rest = line.partition(":")
                if key in ("MemTotal", "MemAvailable"):
                    info[key.lower() + "_kb"] = int(rest.split()[0])
    except (OSError, ValueError, IndexError):
        return None
    try:
        with open("/proc/self/status") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    info["process_rss_kb"] = int(line.split()[1])
                    break
    except (OSError, ValueError, IndexError):
        pass
    return info or None


def _process_uptime_seconds() -> int | None:
    try:
        with open("/proc/stat") as handle:
            btime = None
            for line in handle:
                if line.startswith("btime "):
                    btime = int(line.split()[1])
                    break
        if btime is None:
            return None
        with open("/proc/self/stat") as handle:
            fields = handle.read().split()
        start_ticks = int(fields[21])
        started = btime + start_ticks / CLOCKS_PER_TICK
        return max(0, int(time.time() - started))
    except (OSError, ValueError, IndexError):
        return None


def check_performance() -> CheckOutcome:
    started = time.monotonic()
    load = _load_average()
    cpus = _cpu_count()
    memory = _memory_info()
    uptime = _process_uptime_seconds()

    mem_available_pct = None
    if memory and memory.get("memtotal_kb"):
        mem_available_pct = round(memory.get("memavailable_kb", 0) / memory["memtotal_kb"] * 100, 1)

    metrics = {
        "application_available": True,
        "load_average": load,
        "cpu_count": cpus,
        "memory": memory,
        "memory_available_pct": mem_available_pct,
        "process_uptime_seconds": uptime,
        # Not collected by CodeAxis today - reported honestly as unavailable.
        "request_volume": None,
        "http_4xx_count": None,
        "http_5xx_count": None,
        "slow_request_count": None,
        "exception_count": None,
        "response_time_ms": None,
        "notes": "Request-level metrics are not instrumented; OS-level metrics are sampled live.",
    }
    duration = int((time.monotonic() - started) * 1000)

    warnings = []
    if load and cpus and load["load1"] > cpus * 2:
        warnings.append(
            _("Load average {load} exceeds 2x CPU count ({cpus}).").format(
                load=load["load1"], cpus=cpus
            )
        )
    if mem_available_pct is not None and mem_available_pct < 10:
        warnings.append(
            _("Only {pct}% of system memory is available.").format(pct=mem_available_pct)
        )

    if warnings:
        return CheckOutcome(
            service_name=PERFORMANCE,
            status="WARNING",
            message=" ".join(str(w) for w in warnings),
            metrics=metrics,
            duration_ms=duration,
            alert_key="resource_pressure",
            alert_title="Application resource pressure",
        )

    return CheckOutcome(
        service_name=PERFORMANCE,
        status="HEALTHY",
        message=_("Application process running; {uptime}s uptime, load {load}.").format(
            uptime=uptime if uptime is not None else "unknown",
            load=load["load1"] if load else "unknown",
        ),
        metrics=metrics,
        duration_ms=duration,
    )
