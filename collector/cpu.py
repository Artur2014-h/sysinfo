"""CPU model, core counts, frequency and load collector."""

from __future__ import annotations

import platform

import psutil

from collector.base import SectionResult, ok, partial, unavailable
from utils.cim import CimError, query_cim
from utils.logging_setup import get_logger
from utils.validators import (
    non_negative_int,
    non_negative_number,
    percentage,
    text_or_none,
)

_LOGGER = get_logger(__name__)
_NAME = "cpu"
_LOAD_INTERVAL_SECONDS = 0.5


def _cim_model(errors: list[str]) -> str | None:
    try:
        rows = query_cim("Win32_Processor", ["Name"])
    except (CimError, ValueError) as exc:
        _LOGGER.warning("CIM CPU query failed: %s", exc)
        errors.append(f"CIM CPU query failed: {exc}")
        rows = []
    names = sorted({name for row in rows if (name := text_or_none(row.get("Name")))})
    if names:
        return " / ".join(names)
    fallback = text_or_none(platform.processor())
    if fallback:
        return fallback
    return None


def collect() -> SectionResult:
    """Collect CPU information from CIM for the model and psutil for live data."""
    errors: list[str] = []
    model = _cim_model(errors)

    physical_cores: int | None = None
    logical_cores: int | None = None
    frequency_mhz: float | None = None
    load_percent: float | None = None
    try:
        physical_raw = psutil.cpu_count(logical=False)
        logical_raw = psutil.cpu_count(logical=True)
        freq = psutil.cpu_freq()
        frequency_raw = freq.current if freq is not None else None
        load_raw = psutil.cpu_percent(interval=_LOAD_INTERVAL_SECONDS)
    except Exception as exc:  # noqa: BLE001 - collector boundary
        _LOGGER.warning("psutil CPU query failed: %s", exc)
        errors.append(f"psutil CPU query failed: {exc}")
    else:
        physical_cores = non_negative_int(physical_raw, "cpu.physical_cores", errors)
        logical_cores = non_negative_int(logical_raw, "cpu.logical_cores", errors)
        frequency_mhz = non_negative_number(frequency_raw, "cpu.frequency_mhz", errors)
        load_percent = percentage(load_raw, "cpu.load_percent", errors)
        if frequency_mhz is not None:
            frequency_mhz = round(frequency_mhz, 2)

    if model is None:
        errors.append("CPU model is unavailable")
    if physical_cores is None:
        errors.append("Physical core count is unavailable")
    if logical_cores is None:
        errors.append("Logical core count is unavailable")
    if frequency_mhz is None:
        errors.append("CPU frequency is unavailable")
    if load_percent is None:
        errors.append("CPU load is unavailable")

    data = {
        "model": model,
        "physical_cores": physical_cores,
        "logical_cores": logical_cores,
        "frequency_mhz": frequency_mhz,
        "load_percent": load_percent,
    }
    if all(value is None for value in data.values()):
        return unavailable(_NAME, "; ".join(errors) or "CPU information is unavailable")
    if errors:
        return partial(_NAME, data, errors)
    return ok(_NAME, data)
