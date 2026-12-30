"""Console report rendering."""

from __future__ import annotations

from typing import Any

from reports import DEFAULT_PROCESS_LIMIT
from reports.txt_report import render_txt


def render_console(report: dict[str, Any], *, top: int = DEFAULT_PROCESS_LIMIT) -> str:
    """Render the report for console display.

    The console uses the same readable plain-text layout as TXT export, with
    process rows limited by ``top`` (``0`` means unlimited).
    """
    return render_txt(report, top=top)


__all__ = ["render_console"]
