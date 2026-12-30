"""PowerShell/CIM bridge used for read-only Windows management queries."""

from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone
from typing import Any, Sequence

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_JSON_DATE_RE = re.compile(r"^/Date\((-?\d+)(?:[+-]\d{4})?\)/$")


class CimError(RuntimeError):
    """Raised when PowerShell or a CIM query fails."""


def _validate_identifier(value: str, label: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER_RE.match(value):
        raise ValueError(f"Invalid {label}: {value!r}")
    return value


def _normalize_value(value: Any) -> Any:
    """Recursively convert PowerShell JSON date strings to ISO dates."""
    if isinstance(value, dict):
        return {key: _normalize_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalize_value(item) for item in value]
    if isinstance(value, str):
        match = _JSON_DATE_RE.match(value)
        if match:
            try:
                milliseconds = int(match.group(1))
                moment = datetime.fromtimestamp(milliseconds / 1000.0, tz=timezone.utc)
                return moment.strftime("%Y-%m-%d")
            except (OverflowError, OSError, ValueError):
                return value
    return value


def _build_cim_script(class_name: str, properties: Sequence[str] | None) -> str:
    lines = [
        "$ErrorActionPreference = 'Stop'",
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8",
        "$OutputEncoding = [System.Text.Encoding]::UTF8",
    ]
    pipeline = f"Get-CimInstance -ClassName '{class_name}'"
    if properties:
        selected = ", ".join(
            f"'{_validate_identifier(name, 'property name')}'" for name in properties
        )
        pipeline = f"{pipeline} | Select-Object -Property {selected}"
    lines.append(f"$items = @({pipeline})")
    lines.append("ConvertTo-Json -InputObject $items -Depth 4 -Compress")
    return "\n".join(lines)


def _decode(data: bytes | str | None) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace").strip()
    return data.strip()


def _clean_error(stderr: str, stdout: str = "") -> str:
    text = stderr or stdout
    text = " ".join(text.split())
    if len(text) > 500:
        text = text[:497] + "..."
    return text or "no error output"


def run_powershell_json(script: str, timeout: float = 20.0) -> Any:
    """Execute a PowerShell command that writes JSON and return parsed data.

    Raises:
        CimError: if PowerShell is missing, times out, exits non-zero, or
            returns output that is not valid JSON.
    """
    if not isinstance(script, str) or not script.strip():
        raise ValueError("PowerShell script must be a non-empty string")
    command = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        script,
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise CimError("PowerShell executable was not found") from exc
    except subprocess.TimeoutExpired as exc:
        raise CimError(f"PowerShell command timed out after {timeout:g} s") from exc
    except OSError as exc:
        raise CimError(f"Failed to start PowerShell: {exc}") from exc

    stdout = _decode(completed.stdout)
    stderr = _decode(completed.stderr)
    if completed.returncode != 0:
        raise CimError(
            f"PowerShell exited with code {completed.returncode}: {_clean_error(stderr, stdout)}"
        )
    if not stdout:
        raise CimError("PowerShell returned no output")
    try:
        return json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise CimError(f"PowerShell returned invalid JSON: {exc}") from exc


def query_cim(
    class_name: str,
    properties: Sequence[str] | None = None,
    *,
    timeout: float = 20.0,
) -> list[dict[str, Any]]:
    """Query a CIM class through PowerShell and return rows as dictionaries."""
    _validate_identifier(class_name, "CIM class name")
    if properties is not None:
        if isinstance(properties, str):
            raise ValueError("properties must be a sequence of names, not a string")
        if not properties:
            properties = None
        else:
            for name in properties:
                _validate_identifier(name, "property name")

    script = _build_cim_script(class_name, properties)
    payload = run_powershell_json(script, timeout=timeout)
    if payload is None:
        return []
    if isinstance(payload, dict):
        rows = [payload]
    elif isinstance(payload, list):
        rows = payload
    else:
        raise CimError(
            f"CIM query {class_name} returned unexpected JSON type {type(payload).__name__}"
        )

    result: list[dict[str, Any]] = []
    for row in rows:
        if row is None:
            continue
        if not isinstance(row, dict):
            raise CimError(
                f"CIM query {class_name} returned a non-object row: {type(row).__name__}"
            )
        result.append(_normalize_value(row))
    return result


def query_cim_one(
    class_name: str,
    properties: Sequence[str] | None = None,
    *,
    timeout: float = 20.0,
) -> dict[str, Any] | None:
    """Query a CIM class and return the first row, or ``None`` if there are none."""
    rows = query_cim(class_name, properties, timeout=timeout)
    return rows[0] if rows else None


__all__ = ["CimError", "query_cim", "query_cim_one", "run_powershell_json"]
