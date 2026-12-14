from __future__ import annotations

import uuid

from src import db as db_module
from src.preprocessing import build_admin_panel


def _seed_county(conn, county_id="KE-43", name="Turkana"):
    db_module.upsert_rows("county", [{
        "county_id": county_id, "adm1_name": name, "adm1_pcode": county_id,
        "centroid_lat": 3.0, "centroid_lon": 35.0, "is_corridor": True,
    }], conn=conn)


def _seed_monthly_indicator(conn, admin_id, year, month, chirps_mm=10.0):
    db_module.upsert_rows("monthly_indicator", [{
        "indicator_id": str(uuid.uuid4()), "admin_id": admin_id, "admin_level": "adm1",
        "year": year, "month": month, "chirps_mm": chirps_mm,
        "spi_1": None, "spi_3": None, "spi_6": None, "rain_anom_1m": None,
        "chirps_mm_lag1": None, "chirps_mm_lag2": None, "chirps_mm_lag3": None,
        "era5_temp_mean": None, "era5_precip_mm": None, "data_through": None,
    }], conn=conn)


def test_run_writes_parquet_and_attaches_bulletin_columns(tmp_path):
    conn = db_module.connect(f":memory:#test_bap_basic_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn, "KE-43", "Turkana")
    _seed_monthly_indicator(conn, "KE-43", 2026, 1)

    out_path = tmp_path / "admin_panel.parquet"
    result = build_admin_panel.run(conn=conn, output_path=out_path)

    assert result["rows_written"] == 1
    assert out_path.exists()
    assert result["orphan_admin_ids"] == []

    import pandas as pd
    df = pd.read_parquet(out_path)
    assert "bulletin_dekad_1" in df.columns or "bulletin_monthly_total" in df.columns


def test_run_flags_orphan_admin_ids(tmp_path):
    conn = db_module.connect(f":memory:#test_bap_orphan_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn, "KE-43", "Turkana")
    # admin_id "KE-99" has no corresponding county row
    _seed_monthly_indicator(conn, "KE-99", 2026, 1)

    result = build_admin_panel.run(conn=conn, output_path=tmp_path / "panel.parquet")
    assert "KE-99" in result["orphan_admin_ids"]


def test_run_reports_completeness_gaps_relative_to_data_through(tmp_path):
    conn = db_module.connect(f":memory:#test_bap_gaps_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn, "KE-43", "Turkana")
    _seed_monthly_indicator(conn, "KE-43", 2026, 1)
    _seed_monthly_indicator(conn, "KE-43", 2026, 3)  # Feb (month 2) is a gap

    result = build_admin_panel.run(conn=conn, output_path=tmp_path / "panel.parquet")
    gaps = result["completeness_gaps"]
    assert {"admin_id": "KE-43", "year": 2026, "month": 2} in gaps
    # never reports a gap for a month past the data-through boundary
    assert not any(g["year"] == 2026 and g["month"] > 10 for g in gaps if g["admin_id"] == "KE-43")


def test_run_never_flags_gaps_past_data_through_even_with_no_rows(tmp_path):
    conn = db_module.connect(f":memory:#test_bap_future_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn, "KE-43", "Turkana")
    _seed_monthly_indicator(conn, "KE-43", 2026, 10)

    result = build_admin_panel.run(conn=conn, output_path=tmp_path / "panel.parquet")
    assert result["completeness_gaps"] == []


def test_run_reports_era5_as_unavailable_without_crashing(tmp_path):
    conn = db_module.connect(f":memory:#test_bap_era5_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn, "KE-43", "Turkana")
    _seed_monthly_indicator(conn, "KE-43", 2026, 1)

    result = build_admin_panel.run(conn=conn, output_path=tmp_path / "panel.parquet")
    assert "not yet ingested" in result["missing_sources"]["era5"]


def test_run_reports_chirps_route2_history_pending_when_no_pre_2024_rows(tmp_path):
    conn = db_module.connect(f":memory:#test_bap_route2_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn, "KE-43", "Turkana")
    _seed_monthly_indicator(conn, "KE-43", 2026, 1)

    result = build_admin_panel.run(conn=conn, output_path=tmp_path / "panel.parquet")
    assert "pending" in result["missing_sources"]["chirps_route2_pre_2024_history"]


def test_run_distinguishes_ndma_covered_vs_uncovered_counties(tmp_path):
    conn = db_module.connect(f":memory:#test_bap_ndma_cov_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn, "KE-43", "Turkana")
    _seed_county(conn, "KE-07", "Garissa")
    _seed_monthly_indicator(conn, "KE-43", 2026, 1)
    _seed_monthly_indicator(conn, "KE-07", 2026, 1)

    result = build_admin_panel.run(conn=conn, output_path=tmp_path / "panel.parquet")
    coverage = result["missing_sources"]["ndma_bulletin_coverage"]
    assert "KE-07" in coverage["not_covered_counties"]


def test_run_does_not_crash_with_empty_monthly_indicator(tmp_path):
    conn = db_module.connect(f":memory:#test_bap_empty_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn, "KE-43", "Turkana")

    result = build_admin_panel.run(conn=conn, output_path=tmp_path / "panel.parquet")
    assert result["rows_written"] == 0
    assert result["orphan_admin_ids"] == []
    assert result["completeness_gaps"] == []


def test_run_emits_dataset_source_joins_for_chirps_and_ndma(tmp_path):
    conn = db_module.connect(f":memory:#test_bap_joins_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn, "KE-43", "Turkana")
    _seed_monthly_indicator(conn, "KE-43", 2026, 1)
    db_module.upsert_rows("dataset_source", [{
        "source_id": "src-chirps-1", "dataset_name": "chirps_route1", "organisation": "Baobabtech",
        "access_url": "data-geo.baobabtech.app/chirps", "license": "CC-BY",
        "accessed_at": "2026-12-01T00:00:00", "sha256": None, "row_count": 1,
        "open_status": "open",
    }], conn=conn)

    result = build_admin_panel.run(conn=conn, output_path=tmp_path / "panel.parquet")
    names = [r["dataset_name"] for r in result["dataset_source_joins"]]
    assert "chirps_route1" in names