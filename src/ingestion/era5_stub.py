"""Approved Phase 2 ERA5 stub-first integration contract.

This module deliberately creates no observations.  It records the expected
source contract and exposes a truthful STUB status until live CDS acquisition
is separately approved and configured.
"""

from __future__ import annotations

from typing import Any

from src.source_status import SourceStatus

EXPECTED_SOURCE = "Copernicus Climate Data Store ERA5-Land / ERA5"
EXPECTED_VARIABLES = ("2m_temperature", "total_precipitation")
EXPECTED_UNITS = {"2m_temperature": "K", "total_precipitation": "m"}
EXPECTED_GEOGRAPHY = "Kenya ASAL corridor counties, county-level aggregation"
EXPECTED_TIME_RESOLUTION = "monthly"


def status() -> SourceStatus:
    return SourceStatus(
        name="ERA5",
        state="STUB",
        coverage="none (no observations loaded)",
        provenance=EXPECTED_SOURCE,
        limitation="Live CDS acquisition is not performed in Phase 2; analytical ERA5 columns remain NULL.",
    )


def contract() -> dict[str, Any]:
    return {
        "source": EXPECTED_SOURCE,
        "variables": list(EXPECTED_VARIABLES),
        "units": dict(EXPECTED_UNITS),
        "geography": EXPECTED_GEOGRAPHY,
        "time_resolution": EXPECTED_TIME_RESOLUTION,
        "status": status().as_dict(),
    }


def run(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
    """Return STUB metadata and never fabricate or load an observation."""
    return {"status": status().as_dict(), "rows_written": 0, "observations": []}