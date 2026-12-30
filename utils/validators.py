"""Validation helpers for collected values and report documents."""

from __future__ import annotations

import math
from numbers import Real
from typing import Any

_VALID_STATUSES = frozenset({"ok", "partial", "unavailable"})
_REQUIRED_REPORT_KEYS = ("schema_version", "tool_version", "generated_at", "sections")


def text_or_none(value: Any) -> str | None:
    """Return stripped non-empty text, or ``None`` for empty/unknown values."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def non_negative_number(value: Any, field: str, errors: list[str]) -> float | None:
    """Validate a finite number >= 0, recording an error and returning None if invalid."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, Real):
        errors.append(f"{field}: expected a number, got {type(value).__name__}")
        return None
    number = float(value)
    if not math.isfinite(number):
        errors.append(f"{field}: value is not finite")
        return None
    if number < 0:
        errors.append(f"{field}: expected a non-negative value, got {number}")
        return None
    return number


def non_negative_int(value: Any, field: str, errors: list[str]) -> int | None:
    """Validate an integer >= 0, recording an error and returning None if invalid."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append(f"{field}: expected an integer, got {type(value).__name__}")
        return None
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            errors.append(f"{field}: expected an integer, got {value}")
            return None
    number = int(value)
    if number < 0:
        errors.append(f"{field}: expected a non-negative value, got {number}")
        return None
    return number


def percentage(value: Any, field: str, errors: list[str]) -> float | None:
    """Validate a percentage in the inclusive range 0..100."""
    number = non_negative_number(value, field, errors)
    if number is None:
        return None
    if number > 100.0:
        errors.append(f"{field}: expected a percentage in 0..100, got {number}")
        return None
    return round(number, 2)


def validate_report_document(document: Any) -> list[str]:
    """Return a list of structural problems found in a report document."""
    if not isinstance(document, dict):
        return ["Report document must be a JSON object"]
    problems: list[str] = []
    for key in _REQUIRED_REPORT_KEYS:
        if key not in document:
            problems.append(f"Missing report field: {key}")
    sections = document.get("sections")
    if sections is not None and not isinstance(sections, dict):
        problems.append("Report field 'sections' must be an object")
        return problems
    if isinstance(sections, dict):
        for name, section in sections.items():
            if not isinstance(section, dict):
                problems.append(f"Section {name!r} must be an object")
                continue
            for key in ("status", "data", "errors"):
                if key not in section:
                    problems.append(f"Section {name!r} is missing field {key!r}")
            status = section.get("status")
            if status not in _VALID_STATUSES:
                problems.append(f"Section {name!r} has invalid status {status!r}")
            if "errors" in section and not isinstance(section.get("errors"), list):
                problems.append(f"Section {name!r} field 'errors' must be a list")
    return problems
