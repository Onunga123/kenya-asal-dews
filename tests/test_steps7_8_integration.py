"""Integration test for Table 18 Steps 7-8 run together, in the pipeline
order Table 54 declares: ndma.run() -> build_admin_panel.run() ->
quality_checks.check_all(). Uses synthetic fixtures reproducing the
documented real August 2025 conflict, confirming the conflict survives the
whole pipeline flagged, never silently resolved, and that the existing
Steps 1-6 data (seeded here as a stand-in for CHIRPS/IPC output) is
untouched by the new modules.
"""
from __future__ import annotations

import uuid

import pandas as pd
import pytest

from src import db as db_module
from src.ingestion import ndma
from src.preprocessing import build_admin_panel, quality_checks as qc


def _seed_county(conn, county_id, name):
    db_module.upsert_rows("county", [{
        "county_id": county_id, "adm1_name": name, "adm1_pcode": county_id,
        "centroid_lat": 3.0, "centroid_lon": 35.0, "is_corridor": True,
    }], conn=conn)


def _seed_chirps_rows(conn, admin_id, months):
    db_module.upsert_rows("monthly_indicator", [{
        "indicator_id": str(uuid.uuid4()), "admin_id": admin_id, "admin_level": "adm1",
        "year": y, "month": m, "chirps_mm": 20.0,
        "spi_1": None, "spi_3": None, "spi_6": None, "rain_anom_1m": None,
        "chirps_mm_lag1": None, "chirps_mm_lag2": None, "chirps_mm_lag3": None,
        "era5_temp_mean": None, "era5_precip_mm": None, "data_through": None,
    } for (y, m) in months], conn=conn)


def test_steps_7_8_full_pipeline_preserves_the_conflict_end_to_end(tmp_path):
    conn = db_module.connect(f":memory:#test_steps78_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn, "KE-43", "Turkana")
    _seed_county(conn, "KE-07", "Garissa")  # non-Turkana corridor county, no NDMA coverage

    # Stand-in for already-accepted Steps 1-6 CHIRPS output.
    _seed_chirps_rows(conn, "KE-43", [(2025, 8), (2026, 1)])
    _seed_chirps_rows(conn, "KE-07", [(2026, 1)])

    # NDMA source files: the documented August 2025 conflict plus one clean month.
    monthly_df = pd.DataFrame([
        {"Year": 2025, "Month": 8, "NDMA_bulletin_reported_rainfall_mm": None,
         "NDMA_long_term_average_mm": None, "Data_status": "partial dekads"},
    ])
    monthly_df.to_csv(tmp_path / ndma.NDMA_MONTHLY_CSV_NAME, index=False)
    dekadal_rows = [
        {"Year": 2025, "Month": 8, "Period": p, "Rainfall_mm_reported": v,
         "LTA_mm_reported": None, "Source_URL": "https://example.org/aug"}
        for p, v in [("Dekad 1", 6.26), ("Dekad 2", 14.97), ("Dekad 3", 6.55), ("Monthly", 16.38)]
    ] + [
        {"Year": 2026, "Month": 1, "Period": p, "Rainfall_mm_reported": v,
         "LTA_mm_reported": None, "Source_URL": "https://example.org/jan"}
        for p, v in [("Dekad 1", 5.0), ("Dekad 2", 5.0), ("Dekad 3", 5.0), ("Monthly", 15.0)]
    ]
    pd.DataFrame(dekadal_rows).to_csv(tmp_path / ndma.NDMA_DEKADAL_CSV_NAME, index=False)

    # Step 7: ndma.run()
    ndma_result = ndma.run(data_dir=tmp_path, conn=conn)
    assert ndma_result["rows_written"] == 8  # 2 months x 4 periods each
    assert "2025-08" in ndma_result["months_flagged"]

    # Step 8: build_admin_panel.run()
    panel_result = build_admin_panel.run(conn=conn, output_path=tmp_path / "panel.parquet")
    assert panel_result["orphan_admin_ids"] == []
    assert panel_result["rows_written"] == 3  # KE-43 x2 months + KE-07 x1 month
    coverage = panel_result["missing_sources"]["ndma_bulletin_coverage"]
    assert "KE-43" in coverage["covered_counties"]
    assert "KE-07" in coverage["not_covered_counties"]

    # Final whole-database audit: quality_checks.check_all()
    audit_report = qc.check_all(conn=conn)
    assert audit_report["status"] == "flagged"
    conflict = next(
        c for c in audit_report["rainfall_observation"]["dekad_sum_conflicts"]
        if c["year"] == 2025 and c["month"] == 8
    )
    assert conflict["stated_total"] == 16.38  # never overwritten anywhere in the pipeline

    # Existing CHIRPS data (Steps 1-6 stand-in) must be untouched.
    chirps_check = conn.execute(
        "SELECT chirps_mm FROM monthly_indicator WHERE admin_id='KE-43' AND year=2025 AND month=8"
    ).fetchone()
    assert chirps_check[0] == 20.0

    # Re-running Step 7 and Step 8 must not duplicate anything or change the conflict.
    ndma.run(data_dir=tmp_path, conn=conn)
    build_admin_panel.run(conn=conn, output_path=tmp_path / "panel.parquet")
    rerun_count = conn.execute("SELECT COUNT(*) FROM rainfall_observation").fetchone()[0]
    assert rerun_count == 8