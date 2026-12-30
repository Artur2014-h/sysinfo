"""Collection layer: gathers report sections without rendering them."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Sequence

from collector.base import Collector, SectionResult, partial, unavailable
from version import __version__

SCHEMA_VERSION = "1.0"

_LOGGER = logging.getLogger("sysinfo.collector")
_SECTION_NAMES = (
    "computer",
    "windows",
    "cpu",
    "memory",
    "gpu",
    "motherboard",
    "bios",
    "storage",
    "network",
    "processes",
    "software",
    "python",
)


def _default_collectors() -> list[tuple[str, Collector]]:
    """Import and return the built-in collectors in report order."""
    from collector import (
        bios,
        computer,
        cpu,
        gpu,
        memory,
        motherboard,
        network,
        processes,
        python_info,
        software,
        storage,
        windows,
    )

    return [
        ("computer", computer.collect),
        ("windows", windows.collect),
        ("cpu", cpu.collect),
        ("memory", memory.collect),
        ("gpu", gpu.collect),
        ("motherboard", motherboard.collect),
        ("bios", bios.collect),
        ("storage", storage.collect),
        ("network", network.collect),
        ("processes", processes.collect),
        ("software", software.collect),
        ("python", python_info.collect),
    ]


def collect_results(
    collectors: Sequence[tuple[str, Collector]] | None = None,
) -> list[SectionResult]:
    """Run collectors, isolating failures so one section cannot stop the rest."""
    registered = list(collectors) if collectors is not None else _default_collectors()
    results: list[SectionResult] = []
    for name, collect in registered:
        try:
            result = collect()
        except Exception as exc:  # noqa: BLE001 - isolation boundary
            _LOGGER.error("Section %s failed: %s", name, exc, exc_info=True)
            results.append(unavailable(name, f"Collector failed: {exc}"))
            continue
        if not isinstance(result, SectionResult):
            message = f"Collector returned {type(result).__name__} instead of SectionResult"
            _LOGGER.error("Section %s failed: %s", name, message)
            results.append(unavailable(name, message))
            continue
        if result.name != name:
            _LOGGER.warning(
                "Collector registered as %s returned section named %s", name, result.name
            )
        if result.errors:
            _LOGGER.debug(
                "Section %s is %s: %s",
                result.name,
                result.status,
                "; ".join(result.errors),
            )
        results.append(result)
    return results


def build_report(
    results: Sequence[SectionResult],
    *,
    tool_version: str = __version__,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Build the versioned report document from section results."""
    timestamp = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sections: dict[str, dict[str, Any]] = {}
    for result in results:
        sections[result.name] = {
            "status": result.status,
            "data": result.data,
            "errors": list(result.errors),
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "tool_version": tool_version,
        "generated_at": timestamp,
        "sections": sections,
    }


def collect_all(
    collectors: Sequence[tuple[str, Collector]] | None = None,
) -> dict[str, Any]:
    """Collect every section and return the complete report document."""
    return build_report(collect_results(collectors))


__all__ = [
    "SCHEMA_VERSION",
    "build_report",
    "collect_all",
    "collect_results",
    "partial",
    "unavailable",
]
