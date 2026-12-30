"""GPU collector with registry and CIM video-memory fallbacks."""

from __future__ import annotations

import re
from typing import Any

from collector.base import SectionResult, ok, partial, unavailable
from utils import registry
from utils.cim import CimError, query_cim
from utils.logging_setup import get_logger
from utils.validators import text_or_none

_LOGGER = get_logger(__name__)
_NAME = "gpu"
_DISPLAY_CLASS_PATH = (
    r"SYSTEM\CurrentControlSet\Control\Class"
    r"\{4d36e968-e325-11ce-bfc1-08002be10318}"
)
_ADAPTER_SUBKEY_RE = re.compile(r"^\d{4}$")


def parse_memory_value(value: Any) -> int | None:
    """Convert a registry or CIM memory value to positive bytes, or ``None``.

    Accepts positive integers (``REG_QWORD``/``REG_DWORD``/CIM numeric values)
    and 4- or 8-byte little-endian ``REG_BINARY`` blobs. Zero and unsupported
    types are treated as unknown.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, (bytes, bytearray)):
        if len(value) not in (4, 8):
            return None
        number = int.from_bytes(bytes(value), byteorder="little", signed=False)
        return number if number > 0 else None
    return None


def _read_registry_adapters() -> list[dict[str, Any]]:
    """Enumerate display-class registry subkeys and their memory values."""
    try:
        subkeys = registry.enum_subkeys(registry.HKEY_LOCAL_MACHINE, _DISPLAY_CLASS_PATH)
    except OSError as exc:
        _LOGGER.debug("GPU registry class key is unavailable: %s", exc)
        return []

    adapters: list[dict[str, Any]] = []
    for subkey in subkeys:
        if not _ADAPTER_SUBKEY_RE.match(subkey):
            continue
        path = f"{_DISPLAY_CLASS_PATH}\\{subkey}"
        try:
            driver_desc = text_or_none(
                registry.read_value(registry.HKEY_LOCAL_MACHINE, path, "DriverDesc")
            )
            qw_value = registry.read_value(
                registry.HKEY_LOCAL_MACHINE, path, "HardwareInformation.qwMemorySize"
            )
            memory_value = registry.read_value(
                registry.HKEY_LOCAL_MACHINE, path, "HardwareInformation.MemorySize"
            )
        except OSError as exc:
            _LOGGER.debug("GPU registry subkey %s is unreadable: %s", subkey, exc)
            continue

        vram_bytes = parse_memory_value(qw_value)
        source = "registry_qwMemorySize" if vram_bytes is not None else None
        if vram_bytes is None:
            vram_bytes = parse_memory_value(memory_value)
            source = "registry_MemorySize" if vram_bytes is not None else None
        adapters.append(
            {"driver_desc": driver_desc, "vram_bytes": vram_bytes, "source": source}
        )
    return adapters


def _match_registry_entry(
    name: str | None, entries: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Return an unambiguous registry match for an adapter name."""
    if not name:
        return None
    folded = name.casefold()
    matches = [
        entry
        for entry in entries
        if entry.get("driver_desc") and entry["driver_desc"].casefold() == folded
    ]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    signatures = {(entry.get("vram_bytes"), entry.get("source")) for entry in matches}
    if len(signatures) == 1:
        return matches[0]
    return None


def _cim_adapters() -> tuple[list[dict[str, Any]], str | None]:
    """Query display adapters via CIM, returning rows and an optional error."""
    try:
        rows = query_cim(
            "Win32_VideoController", ["Name", "DriverVersion", "DriverDate", "AdapterRAM"]
        )
    except (CimError, ValueError) as exc:
        return [], f"CIM GPU query failed: {exc}"
    return rows, None


def _build_adapters(
    rows: list[dict[str, Any]], registry_entries: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[str]]:
    """Merge CIM adapter rows with registry VRAM data."""
    adapters: list[dict[str, Any]] = []
    errors: list[str] = []
    for row in rows:
        name = text_or_none(row.get("Name"))
        driver_version = text_or_none(row.get("DriverVersion"))
        driver_date = text_or_none(row.get("DriverDate"))
        adapter_ram = parse_memory_value(row.get("AdapterRAM"))

        match = _match_registry_entry(name, registry_entries)
        if match and match.get("vram_bytes") is not None:
            vram_bytes = match["vram_bytes"]
            vram_source = match["source"]
            may_be_capped: bool | None = False
        elif adapter_ram is not None:
            vram_bytes = adapter_ram
            vram_source = "cim_AdapterRAM"
            may_be_capped = True
        else:
            vram_bytes = None
            vram_source = None
            may_be_capped = None

        label = name or "unknown adapter"
        if name is None:
            errors.append("GPU name is unavailable")
        if driver_version is None:
            errors.append(f"Driver version is unavailable for {label}")
        if driver_date is None:
            errors.append(f"Driver date is unavailable for {label}")
        if vram_bytes is None:
            errors.append(f"Video memory is unavailable for {label}")

        adapters.append(
            {
                "name": name,
                "driver_version": driver_version,
                "driver_date": driver_date,
                "vram_bytes": vram_bytes,
                "vram_source": vram_source,
                "vram_may_be_capped": may_be_capped,
            }
        )
    return adapters, errors


def _registry_only_adapters(registry_entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build fallback adapter records from the registry when CIM is unavailable."""
    adapters: list[dict[str, Any]] = []
    seen: set[tuple[str | None, int | None]] = set()
    for entry in registry_entries:
        name = entry.get("driver_desc")
        vram_bytes = entry.get("vram_bytes")
        if name is None and vram_bytes is None:
            continue
        key = (name.casefold() if name else None, vram_bytes)
        if key in seen:
            continue
        seen.add(key)
        adapters.append(
            {
                "name": name,
                "driver_version": None,
                "driver_date": None,
                "vram_bytes": vram_bytes,
                "vram_source": entry.get("source"),
                "vram_may_be_capped": False if vram_bytes is not None else None,
            }
        )
    return adapters


def collect() -> SectionResult:
    """Collect GPU model, driver, and video memory information."""
    errors: list[str] = []
    registry_entries = _read_registry_adapters()
    rows, cim_error = _cim_adapters()

    if cim_error is not None:
        _LOGGER.warning("%s", cim_error)
        errors.append(cim_error)
        adapters = _registry_only_adapters(registry_entries)
        if not adapters:
            return unavailable(_NAME, cim_error)
        errors.append("GPU driver information is unavailable because CIM failed")
    else:
        adapters, adapter_errors = _build_adapters(rows, registry_entries)
        errors.extend(adapter_errors)
        if not adapters:
            adapters = _registry_only_adapters(registry_entries)
            errors.append("No video controllers reported by CIM")

    data = {"adapters": adapters}
    if not adapters and errors:
        return unavailable(_NAME, "; ".join(errors))
    if errors:
        return partial(_NAME, data, errors)
    return ok(_NAME, data)
