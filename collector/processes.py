"""Running process collector."""

from __future__ import annotations

import time
from typing import Any

import psutil

from collector.base import SectionResult, ok, partial, unavailable
from utils.logging_setup import get_logger
from utils.validators import non_negative_int, non_negative_number, text_or_none

_LOGGER = get_logger(__name__)
_NAME = "processes"
_CPU_SAMPLE_SECONDS = 0.2


def collect_processes() -> list[dict[str, Any]]:
    """Snapshot all accessible processes with CPU, RSS and status information.

    Processes that exit during the snapshot are skipped. Access-denied fields
    are reported as ``None`` while the process itself remains in the list.
    """
    processes: list[tuple[Any, int]] = []
    for process in psutil.process_iter():
        try:
            pid = process.pid
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            continue
        try:
            process.cpu_percent(interval=None)  # baseline for the next reading
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
        except psutil.AccessDenied:
            pass
        processes.append((process, pid))

    if processes:
        time.sleep(_CPU_SAMPLE_SECONDS)

    records: list[dict[str, Any]] = []
    validation_errors: list[str] = []
    for process, pid in processes:
        try:
            name = process.name()
        except psutil.NoSuchProcess:
            continue
        except (psutil.AccessDenied, psutil.ZombieProcess):
            name = None
        try:
            username = process.username()
        except psutil.NoSuchProcess:
            continue
        except (psutil.AccessDenied, psutil.ZombieProcess):
            username = None
        try:
            memory_rss = process.memory_info().rss
        except psutil.NoSuchProcess:
            continue
        except (psutil.AccessDenied, psutil.ZombieProcess):
            memory_rss = None
        try:
            cpu_percent = process.cpu_percent(interval=None)
        except psutil.NoSuchProcess:
            continue
        except (psutil.AccessDenied, psutil.ZombieProcess):
            cpu_percent = None
        try:
            status = process.status()
        except psutil.NoSuchProcess:
            continue
        except (psutil.AccessDenied, psutil.ZombieProcess):
            status = None

        # Per-process CPU can exceed 100% on multi-core systems.
        cpu_valid = non_negative_number(cpu_percent, "processes.cpu_percent", validation_errors)
        rss_valid = non_negative_int(memory_rss, "processes.memory_rss_bytes", validation_errors)
        if pid <= 0:
            validation_errors.append(f"processes.pid: invalid pid {pid}")
            continue
        records.append(
            {
                "pid": pid,
                "name": text_or_none(name),
                "username": text_or_none(username),
                "cpu_percent": round(cpu_valid, 1) if cpu_valid is not None else None,
                "memory_rss_bytes": rss_valid,
                "status": text_or_none(status),
            }
        )
    records.sort(key=lambda record: record["pid"])
    if validation_errors:
        _LOGGER.debug("Process snapshot had %d validation issue(s)", len(validation_errors))
    return records


def collect() -> SectionResult:
    """Collect all accessible processes as a section result."""
    try:
        processes = collect_processes()
    except Exception as exc:  # noqa: BLE001 - collector boundary
        _LOGGER.warning("Process collection failed: %s", exc)
        return unavailable(_NAME, f"Process collection failed: {exc}")
    if not processes:
        return unavailable(_NAME, "No accessible processes were reported")
    data = {"process_count": len(processes), "processes": processes}
    return ok(_NAME, data)
