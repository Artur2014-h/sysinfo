"""Network interface collector limited to non-secret, local configuration data."""

from __future__ import annotations

import socket
from typing import Any

import psutil

from collector.base import SectionResult, ok, partial, unavailable
from utils.logging_setup import get_logger
from utils.validators import non_negative_int, text_or_none

_LOGGER = get_logger(__name__)
_NAME = "network"

# Only these fields are copied into the report. Broadcast/peer addresses,
# Wi-Fi profiles, credentials and any other secret-bearing data are excluded.
_ADDRESS_FAMILIES = {
    socket.AF_INET: "IPv4",
    socket.AF_INET6: "IPv6",
}


def _mac_address(addresses: list[Any]) -> str | None:
    link_family = getattr(psutil, "AF_LINK", None)
    for address in addresses:
        if link_family is not None and getattr(address, "family", None) == link_family:
            mac = text_or_none(getattr(address, "address", None))
            if mac:
                return mac
    return None


def _ip_addresses(addresses: list[Any]) -> list[dict[str, str | None]]:
    result: list[dict[str, str | None]] = []
    for address in addresses:
        family = _ADDRESS_FAMILIES.get(getattr(address, "family", None))
        if family is None:
            continue
        value = text_or_none(getattr(address, "address", None))
        if value is None:
            continue
        result.append(
            {
                "family": family,
                "address": value,
                "netmask": text_or_none(getattr(address, "netmask", None)),
            }
        )
    return result


def build_interface(
    name: str,
    addresses: list[Any],
    stats: Any | None,
    errors: list[str],
) -> dict[str, Any]:
    """Build an allowlisted interface record from psutil address and stats objects."""
    is_up: bool | None = None
    speed_raw: Any = None
    mtu_raw: Any = None
    if stats is not None:
        is_up = bool(getattr(stats, "isup", False))
        speed_raw = getattr(stats, "speed", None)
        mtu_raw = getattr(stats, "mtu", None)
    speed_mbps = non_negative_int(speed_raw, f"network.speed_mbps[{name}]", errors)
    if speed_mbps == 0:
        speed_mbps = None
    mtu = non_negative_int(mtu_raw, f"network.mtu[{name}]", errors)
    if mtu == 0:
        mtu = None
    return {
        "name": text_or_none(name),
        "mac_address": _mac_address(addresses),
        "addresses": _ip_addresses(addresses),
        "is_up": is_up,
        "speed_mbps": speed_mbps,
        "mtu": mtu,
    }


def collect() -> SectionResult:
    """Collect local interface names, MAC/IP addresses, link state, speed and MTU."""
    try:
        addrs_by_name = psutil.net_if_addrs()
    except Exception as exc:  # noqa: BLE001 - collector boundary
        _LOGGER.warning("psutil network address query failed: %s", exc)
        return unavailable(_NAME, f"Network address query failed: {exc}")

    stats_errors: list[str] = []
    try:
        stats_by_name = psutil.net_if_stats()
    except Exception as exc:  # noqa: BLE001 - collector boundary
        _LOGGER.warning("psutil network statistics query failed: %s", exc)
        stats_errors.append(f"Network statistics are unavailable: {exc}")
        stats_by_name = {}

    interfaces: list[dict[str, Any]] = []
    errors: list[str] = list(stats_errors)
    for name in sorted(addrs_by_name):
        stats = stats_by_name.get(name)
        if stats_by_name and stats is None:
            errors.append(f"Network statistics are unavailable for {name}")
        interfaces.append(build_interface(name, list(addrs_by_name[name]), stats, errors))

    if not interfaces:
        return unavailable(
            _NAME,
            "; ".join(errors) or "No network interfaces reported",
        )
    data = {"interfaces": interfaces}
    if errors:
        return partial(_NAME, data, errors)
    return ok(_NAME, data)
