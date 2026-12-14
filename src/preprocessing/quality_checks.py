"""Load-time and whole-database quality validations (Handoff Table 18 Order 9;
Table 37's src/preprocessing/quality_checks.py row; Section 10's "Validation
rules at load" paragraph; Table 140 TC-01/TC-03).

Exposes individual rule functions (reused by src/ingestion/ndma.py at load
time, and by check_all() here as a standalone whole-database audit pass run
after build_admin_panel.py, per Table 18 Order 9) plus check_all(), which
never corrects a flagged value -- it only ever writes to the quality_flag
column, never to the numeric value it is checking. This is deliberate: the
Handoff's own acceptance criterion for this module is "deliberately corrupted
row is caught; August 2025 conflict flagged not fixed" (Table 37), and
Section 10's validation-rules paragraph requires SPI-out-of-range values to
be "flagged, not dropped" -- the same principle applies to every rule here.

Reuses src.db's existing validation helpers (validate_phase, validate_month,
validate_spi) rather than duplicating them, per db.py's own docstring, which
already lists "validation helpers (phase bounds, probability sums)" as part
of its approved scope.
"""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

from config.logging_config import get_logger
from config.settings import DATA_THROUGH_MONTH, DATA_THROUGH_YEAR
from src import db

logger = get_logger(__name__)

DEKAD_SUM_TOLERANCE_MM = 0.5  # absolute mm; matches ADR-style "documented tolerance", not invented
PERIOD_DEKAD_1 = "Dekad 1"
PERIOD_DEKAD_2 = "Dekad 2"
PERIOD_DEKAD_3 = "Dekad 3"
PERIOD_MONTHLY = "Monthly"
DEKAD_SUM_MISMATCH_FLAG = "dekad_sum_mismatch"


# ---------------------------------------------------------------------------
# Individual rule functions -- each pure, each reusable from ndma.py at load
# time and from check_all() as a later whole-database audit.
# ---------------------------------------------------------------------------

def check_dekad_sum(
    dekad_1: float | None,
    dekad_2: float | None,
    dekad_3: float | None,
    stated_monthly_total: float | None,
    tolerance: float = DEKAD_SUM_TOLERANCE_MM,
) -> dict[str, Any]:
    """Cross-checks a month's three dekad values against its stated monthly
    total. Never recomputes or overwrites either side -- returns a status for
    the caller to record as a quality_flag.

    Statuses:
    - "incomplete": fewer than three dekad values present (nothing to check
      yet; not a conflict -- matches the documented April 2025 case, which
      has only two of three dekads and no stated total).
    - "no_stated_total": all three dekads present but no monthly total was
      extracted to compare against.
    - "pass": computed sum agrees with the stated total within tolerance
      (matches the four documented reconciling months: Dec 2025, Jan 2026,
      Feb 2026, Jun 2026).
    - "flagged": computed sum disagrees with the stated total beyond
      tolerance (matches the documented August 2025 case: dekads 6.26 +
      14.97 + 6.55 = 27.78mm vs a stated total of 16.38mm). The stated total
      is never replaced by the computed sum.
    """
    dekads = [dekad_1, dekad_2, dekad_3]
    if any(d is None for d in dekads):
        return {"status": "incomplete", "computed_sum": None,
                "stated_total": stated_monthly_total, "delta": None}
    computed_sum = round(sum(dekads), 2)
    if stated_monthly_total is None:
        return {"status": "no_stated_total", "computed_sum": computed_sum,
                "stated_total": None, "delta": None}
    delta = round(computed_sum - stated_monthly_total, 2)
    status = "pass" if abs(delta) <= tolerance else "flagged"
    return {"status": status, "computed_sum": computed_sum,
            "stated_total": stated_monthly_total, "delta": delta}


def check_rainfall_non_negative(value: float | None) -> bool:
    """Blank (None) passes -- missing is not the same as invalid. A negative
    reported value is never valid."""
    if value is None:
        return True
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return False
    return value >= 0.0


def check_overall_phase_bounds(value: int | None) -> bool:
    """ipc_observation.overall_phase: None (not yet classified -- see
    ipc_api.py's overall_phase=0 -> NULL mapping) passes; otherwise must be
    an integer 1-5 per db.validate_phase()."""
    if value is None:
        return True
    return db.validate_phase(value)


def check_percentage_in_unit_interval(value: float | None) -> bool:
    """Percentages (e.g. ipc_observation.phase3_worse_percentage) must be a
    fraction in [0, 1]. None (not available) passes; ipc_api.py's own
    _scaled_percentage() already rescales a 0-100 value at load time, so by
    the time a value reaches the database it must already be a fraction --
    this is a post-hoc audit of that invariant, not a rescaling step."""
    if value is None:
        return True
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return False
    return 0.0 <= value <= 1.0


def check_month_is_partial(
    year: int,
    month: int,
    data_through_year: int = DATA_THROUGH_YEAR,
    data_through_month: int = DATA_THROUGH_MONTH,
) -> bool:
    """True if (year, month) is after the documented data-through boundary
    (Blueprint para 42: Nov/Dec 2026 "may be preliminary", Dec 2026 is
    explicitly a partial month) -- such months must be suppressed from
    full-month climatology comparisons in the interface, not silently
    compared as if complete."""
    return (year, month) > (data_through_year, data_through_month)


def check_file_fixity(file_path, expected_sha256: str) -> bool:
    """Recomputes a cached raw file's hash and compares it to the hash
    recorded in dataset_source at ingestion time. True only if the file is
    still present and its hash is unchanged."""
    from pathlib import Path

    from src.ingestion import utils

    path = Path(file_path)
    if not path.exists():
        return False
    return utils.sha256_file(path) == expected_sha256


# ---------------------------------------------------------------------------
# Whole-database audit pass (Table 18 Order 9, after build_admin_panel.py)
# ---------------------------------------------------------------------------

def _audit_rainfall_observation(conn) -> dict[str, Any]:
    """Groups rainfall_observation by (county_id, year, month), re-runs the
    dekad-sum cross-check, and flags (never overwrites) any mismatch found
    that is not already recorded. Also checks every reported value is
    non-negative."""
    df = conn.execute(
        "SELECT obs_id, county_id, year, month, period, rainfall_mm_reported, "
        "lta_mm_reported, quality_flag FROM rainfall_observation"
    ).fetchdf()
    # fetchdf() renders a SQL NULL in a DOUBLE column as float('nan'); db.py's
    # own _reject_non_finite() guarantees no genuine NaN was ever written, so
    # any NaN seen here is necessarily NULL/missing, not a corrupted value.
    df = df.astype(object).where(pd.notnull(df), None)

    non_negative_violations: list[dict[str, Any]] = []
    for obs_id, rainfall_mm, lta_mm in zip(
        df["obs_id"], df["rainfall_mm_reported"], df["lta_mm_reported"]
    ):
        rainfall_mm = _normalize_na(rainfall_mm)
        lta_mm = _normalize_na(lta_mm)
        if not check_rainfall_non_negative(rainfall_mm):
            non_negative_violations.append({
                "obs_id": obs_id, "field": "rainfall_mm_reported", "value": rainfall_mm,
            })
        if not check_rainfall_non_negative(lta_mm):
            non_negative_violations.append({
                "obs_id": obs_id, "field": "lta_mm_reported", "value": lta_mm,
            })

    dekad_sum_results: list[dict[str, Any]] = []
    newly_flagged: list[str] = []  # obs_ids of Monthly rows to flag
    for (county_id, year, month), group in df.groupby(["county_id", "year", "month"]):
        by_period = dict(zip(group["period"], group["rainfall_mm_reported"]))
        monthly_row = group[group["period"] == PERIOD_MONTHLY]
        result = check_dekad_sum(
            by_period.get(PERIOD_DEKAD_1), by_period.get(PERIOD_DEKAD_2),
            by_period.get(PERIOD_DEKAD_3), by_period.get(PERIOD_MONTHLY),
        )
        result.update({"county_id": county_id, "year": int(year), "month": int(month)})
        dekad_sum_results.append(result)
        if result["status"] == "flagged" and not monthly_row.empty:
            obs_id = monthly_row.iloc[0]["obs_id"]
            existing_flag = monthly_row.iloc[0]["quality_flag"] or ""
            if DEKAD_SUM_MISMATCH_FLAG not in existing_flag:
                newly_flagged.append(obs_id)

    for obs_id in newly_flagged:
        current = conn.execute(
            "SELECT quality_flag FROM rainfall_observation WHERE obs_id = ?", [obs_id]
        ).fetchone()[0]
        new_flag = f"{current};{DEKAD_SUM_MISMATCH_FLAG}" if current else DEKAD_SUM_MISMATCH_FLAG
        conn.execute(
            "UPDATE rainfall_observation SET quality_flag = ? WHERE obs_id = ?",
            [new_flag, obs_id],
        )

    return {
        "non_negative_violations": non_negative_violations,
        "dekad_sum_results": dekad_sum_results,
        "newly_flagged_obs_ids": newly_flagged,
    }


def _normalize_na(value: Any) -> Any:
    """pandas re-introduces float('nan') for a missing value in several code
    paths (DataFrame.iterrows() in particular) even after a column has been
    converted to object dtype with None in place of NaN. db.py's own
    _reject_non_finite() guarantees no genuine NaN is ever written to the
    database, so pd.isna() on a value read back from it always means
    missing/NULL, never a real invalid number -- callers normalize to None
    at the point of use rather than relying on a DataFrame's dtype."""
    return None if pd.isna(value) else value


def _audit_ipc_observation(conn) -> dict[str, Any]:
    df = conn.execute(
        "SELECT ipc_obs_id, overall_phase, phase3_worse_percentage FROM ipc_observation"
    ).fetchdf()
    phase_violations = []
    percentage_violations = []
    for ipc_obs_id, overall_phase, pct in zip(
        df["ipc_obs_id"], df["overall_phase"], df["phase3_worse_percentage"]
    ):
        overall_phase = _normalize_na(overall_phase)
        pct = _normalize_na(pct)
        if not check_overall_phase_bounds(overall_phase):
            phase_violations.append({"ipc_obs_id": ipc_obs_id, "overall_phase": overall_phase})
        if not check_percentage_in_unit_interval(pct):
            percentage_violations.append({"ipc_obs_id": ipc_obs_id, "phase3_worse_percentage": pct})
    return {"phase_bounds_violations": phase_violations,
            "percentage_violations": percentage_violations}


def _audit_monthly_indicator_partial_months(conn) -> list[dict[str, Any]]:
    df = conn.execute("SELECT DISTINCT admin_id, year, month FROM monthly_indicator").fetchdf()
    return [
        {"admin_id": row["admin_id"], "year": int(row["year"]), "month": int(row["month"])}
        for _, row in df.iterrows() if check_month_is_partial(int(row["year"]), int(row["month"]))
    ]


def _audit_fixity(conn) -> list[dict[str, Any]]:
    """Best-effort: only dataset_source rows whose access_url is a local
    filesystem path (NDMA's file-based ingestion) can be re-verified this
    way; API-sourced rows record host+path, not a re-openable local file, and
    are correctly out of scope for this check."""
    from pathlib import Path

    rows = conn.execute(
        "SELECT source_id, dataset_name, access_url, sha256 FROM dataset_source "
        "WHERE sha256 IS NOT NULL"
    ).fetchdf()
    results = []
    for _, row in rows.iterrows():
        candidate = Path(row["access_url"])
        if not candidate.is_absolute():
            continue  # not a local path -- an API host+path string, out of scope
        ok = check_file_fixity(candidate, row["sha256"])
        if not ok:
            results.append({"source_id": row["source_id"], "dataset_name": row["dataset_name"],
                             "access_url": row["access_url"]})
    return results


def check_all(conn=None) -> dict[str, Any]:
    """Runs every applicable rule across the persisted database (Table 18
    Order 9, run after build_admin_panel.py). Returns a structured report;
    writes only to quality_flag columns, never to the values being checked.
    """
    conn = conn or db.connect()
    db.ensure_schema(conn)

    rainfall = _audit_rainfall_observation(conn)
    ipc = _audit_ipc_observation(conn)
    partial_months = _audit_monthly_indicator_partial_months(conn)
    fixity_failures = _audit_fixity(conn)

    flagged_dekad_months = [r for r in rainfall["dekad_sum_results"] if r["status"] == "flagged"]

    all_green = (
        not rainfall["non_negative_violations"]
        and not flagged_dekad_months
        and not ipc["phase_bounds_violations"]
        and not ipc["percentage_violations"]
        and not fixity_failures
    )

    return {
        "status": "pass" if all_green else "flagged",
        "rainfall_observation": {
            "non_negative_violations": rainfall["non_negative_violations"],
            "dekad_sum_conflicts": flagged_dekad_months,
            "dekad_sum_incomplete_months": [
                r for r in rainfall["dekad_sum_results"] if r["status"] == "incomplete"
            ],
            "newly_flagged_obs_ids": rainfall["newly_flagged_obs_ids"],
        },
        "ipc_observation": ipc,
        "monthly_indicator": {"partial_months": partial_months},
        "fixity_failures": fixity_failures,
    }