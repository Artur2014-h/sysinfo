"""Installed software collector based on read-only registry uninstall keys."""

from __future__ import annotations

from typing import Any

from collector.base import SectionResult, ok, partial, unavailable
from utils import registry
from utils.logging_setup import get_logger
from utils.validators import text_or_none

_LOGGER = get_logger(__name__)
_NAME = "software"
_UNINSTALL_PATH = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
_HIVES = (
    ("HKLM", registry.HKEY_LOCAL_MACHINE),
    ("HKCU", registry.HKEY_CURRENT_USER),
)
_VIEWS = (
    ("64-bit", registry.VIEW_64),
    ("32-bit", registry.VIEW_32),
)


def normalize_install_date(value: Any) -> str | None:
    """Normalize a registry InstallDate value (usually ``YYYYMMDD``) for display."""
    text = text_or_none(value)
    if text is None:
        return None
    if len(text) == 8 and text.isdigit():
        year, month, day = text[0:4], text[4:6], text[6:8]
        if 1990 <= int(year) <= 2100 and 1 <= int(month) <= 12 and 1 <= int(day) <= 31:
            return f"{year}-{month}-{day}"
    return text


def _entry_key(entry: dict[str, str | None]) -> tuple[str, str, str]:
    return (
        (entry.get("name") or "").casefold(),
        (entry.get("version") or "").casefold(),
        (entry.get("publisher") or "").casefold(),
    )


def merge_software_entries(entries: list[dict[str, str | None]]) -> list[dict[str, str | None]]:
    """Deduplicate software entries and enrich duplicates with missing fields.

    Entries are deduplicated by case-insensitive ``(name, version, publisher)``.
    The first occurrence supplies the record; later duplicates only fill fields
    that are missing (``None``) without overwriting known values.
    """
    merged: dict[tuple[str, str, str], dict[str, str | None]] = {}
    for raw in entries:
        entry = {
            "name": text_or_none(raw.get("name")),
            "version": text_or_none(raw.get("version")),
            "publisher": text_or_none(raw.get("publisher")),
            "install_date": text_or_none(raw.get("install_date")),
        }
        if entry["name"] is None:
            continue
        key = _entry_key(entry)
        existing = merged.get(key)
        if existing is None:
            merged[key] = entry
            continue
        for field in ("version", "publisher", "install_date"):
            if existing.get(field) is None and entry.get(field) is not None:
                existing[field] = entry[field]
    return sorted(
        merged.values(),
        key=lambda item: (
            (item.get("name") or "").casefold(),
            (item.get("version") or "").casefold(),
            (item.get("publisher") or "").casefold(),
        ),
    )


def _read_view(
    root: int,
    root_label: str,
    view_label: str,
    view: int,
    errors: list[str],
) -> tuple[list[dict[str, str | None]], bool]:
    """Read one hive/view combination; return entries and whether enumeration worked."""
    try:
        subkeys = registry.enum_subkeys(root, _UNINSTALL_PATH, view)
    except FileNotFoundError:
        return [], True
    except OSError as exc:
        errors.append(f"{root_label} {view_label} uninstall keys are unreadable: {exc}")
        return [], False

    entries: list[dict[str, str | None]] = []
    read_failures = 0
    for subkey in subkeys:
        path = f"{_UNINSTALL_PATH}\\{subkey}"
        try:
            display_name = text_or_none(
                registry.read_value(root, path, "DisplayName", view)
            )
            if display_name is None:
                continue
            version = text_or_none(registry.read_value(root, path, "DisplayVersion", view))
            publisher = text_or_none(registry.read_value(root, path, "Publisher", view))
            install_date = normalize_install_date(
                registry.read_value(root, path, "InstallDate", view)
            )
        except OSError as exc:
            read_failures += 1
            _LOGGER.debug(
                "Could not read %s %s uninstall entry %s: %s",
                root_label,
                view_label,
                subkey,
                exc,
            )
            continue
        entries.append(
            {
                "name": display_name,
                "version": version,
                "publisher": publisher,
                "install_date": install_date,
            }
        )
    if read_failures:
        errors.append(
            f"{root_label} {view_label}: {read_failures} uninstall entries could not be read"
        )
    return entries, True


def collect() -> SectionResult:
    """Collect installed programs from 64-bit and 32-bit registry views."""
    errors: list[str] = []
    all_entries: list[dict[str, str | None]] = []
    successful_views = 0
    for root_label, root in _HIVES:
        for view_label, view in _VIEWS:
            entries, succeeded = _read_view(root, root_label, view_label, view, errors)
            if succeeded:
                successful_views += 1
            all_entries.extend(entries)

    if successful_views == 0:
        return unavailable(_NAME, "; ".join(errors) or "Registry uninstall keys are unavailable")

    installed = merge_software_entries(all_entries)
    data = {"installed": installed}
    if errors:
        return partial(_NAME, data, errors)
    return ok(_NAME, data)
