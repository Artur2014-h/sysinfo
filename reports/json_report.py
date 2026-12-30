"""JSON report exporter."""

from __future__ import annotations

import json
from typing import Any

from utils.validators import validate_report_document


def render_json(report: dict[str, Any]) -> str:
    """Serialize a report document as pretty-printed UTF-8 JSON.

    The JSON representation always contains the complete report, including the
    full process list; console/TXT process limits are not applied here.

    Raises:
        ValueError: if the report document does not match the expected shape.
    """
    problems = validate_report_document(report)
    if problems:
        raise ValueError("Invalid report document: " + "; ".join(problems))
    return json.dumps(report, ensure_ascii=False, indent=2) + "\n"


__all__ = ["render_json"]
