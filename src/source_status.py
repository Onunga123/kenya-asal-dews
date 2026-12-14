"""Shared Phase 2 source-state vocabulary and redacted run summaries.

The states are deliberately explicit: a source that was not acquired must not
look like an ingested source in logs or UI output.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any

SOURCE_STATES = {"LIVE", "CACHE", "SUPPLIED", "STUB", "BLOCKED", "PENDING", "SYNTHETIC"}


@dataclass(frozen=True)
class SourceStatus:
    name: str
    state: str
    coverage: str
    provenance: str
    limitation: str | None = None

    def __post_init__(self) -> None:
        if self.state not in SOURCE_STATES:
            raise ValueError(f"Unknown source state: {self.state!r}")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def redacted_summary(statuses: list[SourceStatus]) -> dict[str, Any]:
    """Return a JSON-serialisable summary without credentials or raw URLs."""
    return {
        "sources": [status.as_dict() for status in statuses],
        "state_counts": {
            state: sum(item.state == state for item in statuses)
            for state in sorted(SOURCE_STATES)
            if any(item.state == state for item in statuses)
        },
    }