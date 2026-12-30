"""Python interpreter and installed-package collector."""

from __future__ import annotations

import platform
import sys
from importlib import metadata

from collector.base import SectionResult, ok, partial, unavailable
from utils.logging_setup import get_logger
from utils.validators import text_or_none

_LOGGER = get_logger(__name__)
_NAME = "python"


def collect_packages() -> tuple[list[dict[str, str | None]] | None, str | None]:
    """List installed distributions via importlib.metadata without invoking pip."""
    packages: dict[tuple[str, str], dict[str, str | None]] = {}
    try:
        distributions = metadata.distributions()
        for distribution in distributions:
            try:
                name = text_or_none(distribution.metadata.get("Name"))
                version = text_or_none(distribution.version)
            except Exception as exc:  # noqa: BLE001 - skip broken metadata entries
                _LOGGER.debug("Skipping unreadable package metadata entry: %s", exc)
                continue
            if name is None:
                continue
            key = (name.casefold(), (version or "").casefold())
            if key not in packages:
                packages[key] = {"name": name, "version": version}
    except Exception as exc:  # noqa: BLE001 - collector boundary
        _LOGGER.warning("Could not enumerate Python packages: %s", exc)
        return None, f"Python package enumeration failed: {exc}"
    return sorted(
        packages.values(),
        key=lambda item: (
            (item.get("name") or "").casefold(),
            (item.get("version") or "").casefold(),
        ),
    ), None


def collect() -> SectionResult:
    """Collect Python version, implementation, executable and installed packages."""
    errors: list[str] = []
    version = text_or_none(platform.python_version())
    implementation = text_or_none(platform.python_implementation())
    executable = text_or_none(sys.executable)
    packages, package_error = collect_packages()
    if package_error is not None:
        errors.append(package_error)
    if version is None:
        errors.append("Python version is unavailable")
    if implementation is None:
        errors.append("Python implementation is unavailable")
    if executable is None:
        errors.append("Python executable path is unavailable")

    data = {
        "version": version,
        "implementation": implementation,
        "executable": executable,
        "packages": packages,
    }
    if all(value is None for value in (version, implementation, executable, packages)):
        return unavailable(_NAME, "; ".join(errors) or "Python information is unavailable")
    if errors or any(value is None for value in (version, implementation, executable, packages)):
        if not errors:
            errors.append("Some Python fields are unavailable")
        return partial(_NAME, data, errors)
    return ok(_NAME, data)
