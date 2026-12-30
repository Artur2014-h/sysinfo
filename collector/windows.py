"""Windows edition, version, build and architecture collector."""

from __future__ import annotations

import os
import platform

from collector.base import SectionResult, ok, partial, unavailable
from utils.cim import CimError, query_cim_one
from utils.logging_setup import get_logger
from utils.validators import text_or_none

_LOGGER = get_logger(__name__)
_NAME = "windows"


def release_from_build(build: int | None) -> str | None:
    """Map a Windows build number to a release name when it is known."""
    if build is None:
        return None
    if build >= 22000:
        return "Windows 11"
    if build >= 10240:
        return "Windows 10"
    return None


def normalize_architecture(raw: str | None) -> str | None:
    """Normalize processor architecture identifiers for display."""
    text = text_or_none(raw)
    if text is None:
        return None
    lowered = text.lower()
    if lowered in {"amd64", "x86_64", "x64"}:
        return "64-bit (x64)"
    if lowered in {"arm64", "aarch64"}:
        return "ARM64"
    if lowered in {"x86", "i386", "i686"}:
        return "32-bit (x86)"
    return text


def _architecture() -> str | None:
    raw = os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE")
    return normalize_architecture(raw or platform.machine())


def _parse_build(value: object) -> int | None:
    text = text_or_none(value)
    if text is None:
        return None
    try:
        build = int(text)
    except ValueError:
        return None
    return build if build > 0 else None


def collect() -> SectionResult:
    """Collect Windows release information, falling back to ``platform``."""
    errors: list[str] = []
    edition: str | None = None
    version: str | None = None
    build_text: str | None = None

    try:
        row = query_cim_one(
            "Win32_OperatingSystem",
            ["Caption", "Version", "BuildNumber"],
        )
    except (CimError, ValueError) as exc:
        _LOGGER.warning("CIM Windows query failed: %s", exc)
        errors.append(f"CIM Windows query failed: {exc}")
        row = None
    except Exception as exc:  # noqa: BLE001 - collector boundary
        _LOGGER.warning("Unexpected Windows query failure: %s", exc)
        errors.append(f"Windows query failed: {exc}")
        row = None

    if row:
        edition = text_or_none(row.get("Caption"))
        version = text_or_none(row.get("Version"))
        build_text = text_or_none(row.get("BuildNumber"))
    elif not errors:
        errors.append("CIM returned no operating system information")

    if edition is None:
        try:
            edition = text_or_none(platform.win32_edition())
        except Exception as exc:  # noqa: BLE001 - best-effort fallback
            _LOGGER.debug("platform.win32_edition failed: %s", exc)
            edition = None
    if version is None:
        version = text_or_none(platform.version()) or text_or_none(platform.release())
    if build_text is None and version:
        parts = version.split(".")
        if len(parts) >= 3 and parts[2].isdigit():
            build_text = parts[2]

    build = _parse_build(build_text)
    if build_text is not None and build is None:
        errors.append(f"Windows build number is invalid: {build_text!r}")
        build_text = None
    if build is not None:
        build_text = str(build)
    if build_text is None:
        errors.append("Windows build number is unavailable")
    release = release_from_build(build)
    if release is None and build is not None:
        errors.append(f"Windows build {build} is outside the supported Windows 10/11 range")
    architecture = _architecture()

    data = {
        "edition": edition,
        "version": version,
        "build": build_text,
        "release": release,
        "architecture": architecture,
    }
    if all(value is None for value in data.values()):
        return unavailable(_NAME, "; ".join(errors) or "Windows information is unavailable")
    if errors or any(value is None for value in data.values()):
        if not errors:
            errors.append("Some Windows fields are unavailable")
        return partial(_NAME, data, errors)
    return ok(_NAME, data)
