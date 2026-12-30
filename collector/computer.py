"""Computer name and current user collector."""

from __future__ import annotations

import getpass
import platform

from collector.base import SectionResult, ok, partial, unavailable
from utils.logging_setup import get_logger
from utils.validators import text_or_none

_LOGGER = get_logger(__name__)
_NAME = "computer"


def collect() -> SectionResult:
    """Collect the computer host name and the current user name."""
    errors: list[str] = []
    try:
        hostname = text_or_none(platform.node())
    except Exception as exc:  # noqa: BLE001 - collector boundary
        _LOGGER.warning("Could not read computer name: %s", exc)
        hostname = None
        errors.append(f"Computer name is unavailable: {exc}")
    try:
        username = text_or_none(getpass.getuser())
    except Exception as exc:  # noqa: BLE001 - collector boundary
        _LOGGER.warning("Could not read user name: %s", exc)
        username = None
        errors.append(f"User name is unavailable: {exc}")

    if hostname is None and not errors:
        errors.append("Computer name is unavailable")
    if username is None and not errors:
        errors.append("User name is unavailable")

    data = {"hostname": hostname, "username": username}
    if hostname is None and username is None:
        return unavailable(_NAME, "; ".join(errors) or "Computer information is unavailable")
    if errors:
        return partial(_NAME, data, errors)
    return ok(_NAME, data)
