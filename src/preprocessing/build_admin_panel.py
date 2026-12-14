"""Canonical monthly admin panel assembly (Handoff Table 18 Order 8 / Table
37's src/preprocessing/build_admin_panel.py row / Table 54 Step 8).

Table 37's own wording -- "merges CHIRPS routes and (P1) ERA5 into
monthly_indicator with admin_level column" -- describes the data flow
leading up to this module, not new work this module repeats: src/ingestion/
chirps.py already upserts both CHIRPS routes directly into monthly_indicator
(run_fastpath()/run_history()), admin_level included. There is no committed
ERA5 ingestion module yet (CDS access is a documented, separate blocker), so
monthly_indicator's era5_temp_mean/era5_precip_mm columns are currently all
NULL -- this module must not invent ERA5 values; it reports the gap instead
of crashing on it.

This module's own job, per Table 54's gate ("Completeness to data-through;
no orphan ids; parquet snapshot written"), is to assemble the canonical
read-side panel from what already exists:
1. read monthly_indicator as-is (no mutation of ingestion tables here);
2. attach src.ingestion.ndma's monthly_bulletin_view() as bulletin_*
   columns, left-joined on (admin_id == county_id, year, month) -- NDMA's
   source is Turkana-only (Blueprint Table 36), so every other corridor
   county legitimately gets NULL bulletin_* columns, not an error;
3. check for orphan admin_ids (not present in the county table) and
   completeness gaps relative to the documented data-through boundary
   (config.settings.DATA_THROUGH_YEAR/MONTH) -- both reported, never
   silently dropped or patched;
4. report, rather than hide, every source that is currently unavailable:
   ERA5 (P1, not yet ingested), the pending Route 2 CHC live acceptance,
   and non-Turkana NDMA coverage;
5. write a parquet snapshot and report which dataset_source rows
   (CHIRPS/NDMA provenance) fed the panel.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from config.logging_config import get_logger
from config.settings import DATA_THROUGH_MONTH, DATA_THROUGH_YEAR, PROCESSED_DATA_DIR
from src import db
from src.ingestion import ndma

logger = get_logger(__name__)

DEFAULT_OUTPUT_PATH = PROCESSED_DATA_DIR / "admin_panel.parquet"
ERA5_COLUMNS = ("era5_temp_mean", "era5_precip_mm")
NDMA_COUNTY_PREFIX = "ndma_"
CHIRPS_ROUTE2_PRODUCTION_START_YEAR = 2024  # ADR-001: Route 2 covers 1981-2023


def _read_monthly_indicator(conn) -> pd.DataFrame:
    df = conn.execute("SELECT * FROM monthly_indicator").fetchdf()
    return df.astype(object).where(pd.notnull(df), None)


def _attach_bulletin_view(panel_df: pd.DataFrame, conn) -> pd.DataFrame:
    bulletin_df = ndma.monthly_bulletin_view(conn=conn)
    if bulletin_df.empty:
        for col in ("dekad_1", "dekad_2", "dekad_3", "monthly_total",
                    "dekads_complete", "reconciles", "quality_flag"):
            panel_df[f"bulletin_{col}"] = None
        return panel_df

    bulletin_df = bulletin_df.rename(columns={
        "county_id": "admin_id",
        **{c: f"bulletin_{c}" for c in
           ("dekad_1", "dekad_2", "dekad_3", "monthly_total",
            "dekads_complete", "reconciles", "quality_flag")},
    })
    return panel_df.merge(bulletin_df, on=["admin_id", "year", "month"], how="left")


def _find_orphan_admin_ids(panel_df: pd.DataFrame, conn) -> list[str]:
    known = {row[0] for row in conn.execute("SELECT county_id FROM county").fetchall()}
    present = set(panel_df["admin_id"].dropna().unique())
    return sorted(present - known)


def _completeness_gaps(panel_df: pd.DataFrame) -> list[dict[str, Any]]:
    """For each admin_id, reports any (year, month) missing between that
    admin_id's own earliest row and the documented data-through boundary.
    Months after the boundary are never expected (Blueprint para 42), so
    they are never reported as gaps."""
    gaps: list[dict[str, Any]] = []
    through = (DATA_THROUGH_YEAR, DATA_THROUGH_MONTH)
    for admin_id, group in panel_df.groupby("admin_id"):
        present = {(int(y), int(m)) for y, m in zip(group["year"], group["month"])}
        if not present:
            continue
        start = min(present)
        expected = set()
        y, m = start
        while (y, m) <= through:
            expected.add((y, m))
            m += 1
            if m == 13:
                m = 1
                y += 1
        missing = sorted(expected - present)
        for year, month in missing:
            gaps.append({"admin_id": admin_id, "year": year, "month": month})
    return gaps


def _missing_sources_report(panel_df: pd.DataFrame, conn) -> dict[str, Any]:
    era5_available = any(
        panel_df[col].notna().any() for col in ERA5_COLUMNS if col in panel_df.columns
    )
    route2_years_present = set()
    if "year" in panel_df.columns:
        route2_years_present = {
            int(y) for y in panel_df.loc[panel_df["year"] < CHIRPS_ROUTE2_PRODUCTION_START_YEAR, "year"]
        }
    bulletin_counties = set()
    if "bulletin_monthly_total" in panel_df.columns or "bulletin_dekad_1" in panel_df.columns:
        has_bulletin = panel_df.filter(like="bulletin_").notna().any(axis=1)
        bulletin_counties = set(panel_df.loc[has_bulletin, "admin_id"].dropna().unique())
    all_counties = set(panel_df["admin_id"].dropna().unique())

    return {
        "era5": "not yet ingested (P1 -- CDS/ERA5 access is a separate documented blocker)"
                if not era5_available else "available",
        "chirps_route2_pre_2024_history": (
            "no rows found before 2024 -- Route 2 live acceptance is still pending"
            if not route2_years_present
            else f"present for years {sorted(route2_years_present)}"
        ),
        "ndma_bulletin_coverage": {
            "covered_counties": sorted(bulletin_counties),
            "not_covered_counties": sorted(all_counties - bulletin_counties),
            "note": "NDMA's documented source is Turkana-only; other corridor "
                    "counties are expected to have no bulletin_* data, not an error",
        },
    }


def _dataset_source_joins(conn) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT source_id, dataset_name, row_count, accessed_at FROM dataset_source "
        "WHERE dataset_name LIKE 'chirps%' OR dataset_name LIKE 'ndma_%' "
        "ORDER BY accessed_at"
    ).fetchdf()
    return rows.to_dict(orient="records")


def run(conn=None, output_path: Path | None = None) -> dict[str, Any]:
    conn = conn or db.connect()
    db.ensure_schema(conn)
    output_path = Path(output_path) if output_path is not None else DEFAULT_OUTPUT_PATH

    panel_df = _read_monthly_indicator(conn)
    panel_df = _attach_bulletin_view(panel_df, conn)

    orphan_admin_ids = _find_orphan_admin_ids(panel_df, conn)
    completeness_gaps = _completeness_gaps(panel_df)
    missing_sources = _missing_sources_report(panel_df, conn)
    source_joins = _dataset_source_joins(conn)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    panel_df.to_parquet(output_path, index=False)

    if orphan_admin_ids:
        logger.warning("build_admin_panel: orphan admin_id(s) found: %s", orphan_admin_ids)
    if completeness_gaps:
        logger.warning(
            "build_admin_panel: %d (admin_id, year, month) gap(s) found relative to "
            "data-through %s-%02d", len(completeness_gaps), DATA_THROUGH_YEAR, DATA_THROUGH_MONTH,
        )

    return {
        "rows_written": len(panel_df),
        "output_path": str(output_path),
        "orphan_admin_ids": orphan_admin_ids,
        "completeness_gaps": completeness_gaps,
        "missing_sources": missing_sources,
        "dataset_source_joins": source_joins,
        "data_through": f"{DATA_THROUGH_YEAR}-{DATA_THROUGH_MONTH:02d}",
    }