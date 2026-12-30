"""Motherboard manufacturer and model collector."""

from __future__ import annotations

from collector.base import SectionResult, ok, partial, unavailable
from utils.cim import CimError, query_cim_one
from utils.logging_setup import get_logger
from utils.validators import text_or_none

_LOGGER = get_logger(__name__)
_NAME = "motherboard"


def collect() -> SectionResult:
    """Collect motherboard manufacturer and product name via CIM."""
    try:
        row = query_cim_one("Win32_BaseBoard", ["Manufacturer", "Product"])
    except (CimError, ValueError) as exc:
        _LOGGER.warning("CIM motherboard query failed: %s", exc)
        return unavailable(_NAME, f"CIM motherboard query failed: {exc}")
    except Exception as exc:  # noqa: BLE001 - collector boundary
        _LOGGER.warning("Unexpected motherboard query failure: %s", exc)
        return unavailable(_NAME, f"Motherboard query failed: {exc}")

    if not row:
        return unavailable(_NAME, "No motherboard information reported by CIM")

    manufacturer = text_or_none(row.get("Manufacturer"))
    model = text_or_none(row.get("Product"))
    errors: list[str] = []
    if manufacturer is None:
        errors.append("Motherboard manufacturer is unavailable")
    if model is None:
        errors.append("Motherboard model is unavailable")
    data = {"manufacturer": manufacturer, "model": model}
    if manufacturer is None and model is None:
        return unavailable(_NAME, "; ".join(errors))
    if errors:
        return partial(_NAME, data, errors)
    return ok(_NAME, data)
