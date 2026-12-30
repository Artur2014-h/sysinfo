"""Shared data contract for information collectors."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

STATUS_OK = "ok"
STATUS_PARTIAL = "partial"
STATUS_UNAVAILABLE = "unavailable"

VALID_STATUSES = frozenset({STATUS_OK, STATUS_PARTIAL, STATUS_UNAVAILABLE})


@dataclass
class SectionResult:
    """Result of collecting one report section.

    ``data`` contains only JSON-serialisable values. Unknown values are
    represented by ``None``. ``errors`` contains human-readable messages for
    data that could not be collected or failed validation.
    """

    name: str
    data: Any = None
    errors: list[str] = field(default_factory=list)
    status: str = STATUS_OK

    def __post_init__(self) -> None:
        if self.status not in VALID_STATUSES:
            raise ValueError(f"Unknown section status: {self.status!r}")
        if self.errors is None:
            self.errors = []


Collector = Callable[[], SectionResult]


def ok(name: str, data: Any) -> SectionResult:
    """Return a fully successful section result."""
    return SectionResult(name=name, data=data, errors=[], status=STATUS_OK)


def partial(name: str, data: Any, errors: list[str]) -> SectionResult:
    """Return a section result that is usable but incomplete."""
    messages = [str(message) for message in errors if str(message)]
    return SectionResult(name=name, data=data, errors=messages, status=STATUS_PARTIAL)


def unavailable(name: str, message: str) -> SectionResult:
    """Return a section result for data that could not be collected at all."""
    return SectionResult(name=name, data=None, errors=[str(message)], status=STATUS_UNAVAILABLE)
