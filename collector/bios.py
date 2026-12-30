"""BIOS/UEFI firmware information collector."""

from __future__ import annotations

from collector.base import SectionResult, ok, partial, unavailable
from utils.cim import CimError, query_cim_one
from utils.logging_setup import get_logger
from utils.validators import text_or_none

_LOGGER = get_logger(__name__)
_NAME = "bios"


def collect() -> SectionResult:
    """Collect BIOS/UEFI manufacturer, version and release date via CIM."""
    try:
        row = query_cim_one(
            "Win32_BIOS", ["Manufacturer", "SMBIOSBIOSVersion", "ReleaseDate"]
        )
    except (CimError, ValueError) as exc:
        _LOGGER.warning("CIM BIOS query failed: %s", exc)
        return unavailable(_NAME, f"CIM BIOS query failed: {exc}")
    except Exception as exc:  # noqa: BLE001 - collector boundary
        _LOGGER.warning("Unexpected BIOS query failure: %s", exc)
        return unavailable(_NAME, f"BIOS query failed: {exc}")

    if not row:
        return unavailable(_NAME, "No BIOS information reported by CIM")

    manufacturer = text_or_none(row.get("Manufacturer"))
    version = text_or_none(row.get("SMBIOSBIOSVersion"))
    release_date = text_or_none(row.get("ReleaseDate"))
    errors: list[str] = []
    if manufacturer is None:
        errors.append("BIOS manufacturer is unavailable")
    if version is None:
        errors.append("BIOS version is unavailable")
    if release_date is None:
        errors.append("BIOS release date is unavailable")

    data = {
        "manufacturer": manufacturer,
        "version": version,
        "release_date": release_date,
    }
    if all(value is None for value in data.values()):
        return unavailable(_NAME, "; ".join(errors))
    if errors:
        return partial(_NAME, data, errors)
    return ok(_NAME, data)
