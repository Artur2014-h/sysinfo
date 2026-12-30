"""Physical memory collector."""

from __future__ import annotations

import psutil

from collector.base import SectionResult, ok, partial, unavailable
from utils.logging_setup import get_logger
from utils.validators import non_negative_int, percentage

_LOGGER = get_logger(__name__)
_NAME = "memory"


def collect() -> SectionResult:
    """Collect total, available and used RAM together with its usage percentage."""
    try:
        vm = psutil.virtual_memory()
    except Exception as exc:  # noqa: BLE001 - collector boundary
        _LOGGER.warning("psutil memory query failed: %s", exc)
        return unavailable(_NAME, f"psutil memory query failed: {exc}")

    errors: list[str] = []
    total = non_negative_int(vm.total, "memory.total_bytes", errors)
    available = non_negative_int(vm.available, "memory.available_bytes", errors)
    used = non_negative_int(vm.used, "memory.used_bytes", errors)
    percent = percentage(vm.percent, "memory.percent", errors)

    if total == 0:
        errors.append("memory.total_bytes: total memory is zero")
        total = None
    if total is not None and available is not None and available > total:
        errors.append("memory.available_bytes exceeds total memory")
        available = None
    if total is not None and used is not None and used > total:
        errors.append("memory.used_bytes exceeds total memory")
        used = None
    used_was_invalid = any(error.startswith("memory.used_bytes") for error in errors)
    if total is not None and available is not None and used is None and not used_was_invalid:
        used = max(0, total - available)

    data = {
        "total_bytes": total,
        "available_bytes": available,
        "used_bytes": used,
        "percent": percent,
    }
    if all(value is None for value in data.values()):
        return unavailable(_NAME, "; ".join(errors) or "Memory information is unavailable")
    if errors or any(value is None for value in data.values()):
        if not errors:
            errors.append("Some memory fields are unavailable")
        return partial(_NAME, data, errors)
    return ok(_NAME, data)
