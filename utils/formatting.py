"""Formatting helpers shared by text-based reports."""

from __future__ import annotations

import math
from typing import Any, Sequence

UNKNOWN = "Unknown"


def display_value(value: Any) -> str:
    """Render a scalar value for console/TXT reports; unknown values become ``Unknown``."""
    if value is None:
        return UNKNOWN
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else UNKNOWN
    return str(value)


def human_bytes(value: int | float | None) -> str:
    """Format a byte count using binary units."""
    if value is None or isinstance(value, bool):
        return UNKNOWN
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return UNKNOWN
    if not math.isfinite(amount) or amount < 0:
        return UNKNOWN
    if amount < 1024:
        return f"{int(amount)} B"
    units = ("KiB", "MiB", "GiB", "TiB", "PiB")
    for unit in units:
        amount /= 1024.0
        if amount < 1024.0 or unit == units[-1]:
            return f"{amount:.2f} {unit}"
    return f"{amount:.2f} PiB"


def human_percent(value: int | float | None) -> str:
    """Format a percentage value with one decimal place."""
    if value is None or isinstance(value, bool):
        return UNKNOWN
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return UNKNOWN
    if not math.isfinite(amount):
        return UNKNOWN
    return f"{amount:.1f}%"


def human_frequency_mhz(value: int | float | None) -> str:
    """Format a frequency supplied in MHz as MHz or GHz."""
    if value is None or isinstance(value, bool):
        return UNKNOWN
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return UNKNOWN
    if not math.isfinite(amount) or amount < 0:
        return UNKNOWN
    if amount >= 1000.0:
        return f"{amount / 1000.0:.2f} GHz"
    return f"{amount:.0f} MHz"


def format_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    aligns: Sequence[str] | None = None,
) -> str:
    """Render a plain-text table with aligned columns.

    ``aligns`` may contain ``"l"`` (left) or ``"r"`` (right) per column.
    Empty ``rows`` returns an empty string; callers decide how to display that.
    """
    if not rows:
        return ""
    text_rows = [[display_value(cell) for cell in row] for row in rows]
    text_headers = [str(header) for header in headers]
    column_count = len(text_headers)
    widths = [len(header) for header in text_headers]
    for row in text_rows:
        for index in range(min(column_count, len(row))):
            widths[index] = max(widths[index], len(row[index]))
    alignment = list(aligns) if aligns is not None else ["l"] * column_count

    def render_row(cells: Sequence[str]) -> str:
        padded: list[str] = []
        for index in range(column_count):
            cell = cells[index] if index < len(cells) else ""
            if index < len(alignment) and alignment[index] == "r":
                padded.append(cell.rjust(widths[index]))
            else:
                padded.append(cell.ljust(widths[index]))
        return "  ".join(padded).rstrip()

    separator = "  ".join("-" * width for width in widths)
    lines = [render_row(text_headers), separator]
    lines.extend(render_row(row) for row in text_rows)
    return "\n".join(lines)


__all__ = [
    "UNKNOWN",
    "display_value",
    "format_table",
    "human_bytes",
    "human_frequency_mhz",
    "human_percent",
]
