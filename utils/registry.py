"""Read-only helpers for accessing the Windows registry with :mod:`winreg`."""

from __future__ import annotations

import winreg
from typing import Any

HKEY_LOCAL_MACHINE = winreg.HKEY_LOCAL_MACHINE
HKEY_CURRENT_USER = winreg.HKEY_CURRENT_USER

#: Registry views for 64-bit and 32-bit logical views. On platforms where the
#: constants are unavailable the value falls back to zero (no redirection).
VIEW_64 = getattr(winreg, "KEY_WOW64_64KEY", 0)
VIEW_32 = getattr(winreg, "KEY_WOW64_32KEY", 0)


def open_key(root: int, path: str, view: int = 0) -> Any:
    """Open a registry key for reading only, optionally in a WOW64 view."""
    return winreg.OpenKey(root, path, 0, winreg.KEY_READ | view)


def enum_subkeys(root: int, path: str, view: int = 0) -> list[str]:
    """Return the names of the immediate subkeys of a registry key."""
    subkeys: list[str] = []
    with open_key(root, path, view) as key:
        index = 0
        while True:
            try:
                subkeys.append(winreg.EnumKey(key, index))
            except OSError:
                break
            index += 1
    return subkeys


def query_value(key: Any, name: str) -> Any | None:
    """Return a value from an open key, or ``None`` when the value is absent."""
    try:
        value, _value_type = winreg.QueryValueEx(key, name)
    except FileNotFoundError:
        return None
    return value


def read_value(root: int, path: str, name: str, view: int = 0) -> Any | None:
    """Read one registry value; return ``None`` if the key or value is absent."""
    try:
        with open_key(root, path, view) as key:
            return query_value(key, name)
    except FileNotFoundError:
        return None


__all__ = [
    "HKEY_CURRENT_USER",
    "HKEY_LOCAL_MACHINE",
    "VIEW_32",
    "VIEW_64",
    "enum_subkeys",
    "open_key",
    "query_value",
    "read_value",
]
