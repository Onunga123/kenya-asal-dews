from __future__ import annotations

import uuid

import pandas as pd
import pytest

from src import db as db_module
from src.ingestion import ndma


# ---------------------------------------------------------------------------
# Fixture builders -- synthetic data reproducing the documented real shapes
# ---------------------------------------------------------------------------

def _monthly_csv(tmp_path, rows):
    df = pd.DataFrame(rows)
    path = tmp_path / ndma.NDMA_MONTHLY_CSV_NAME
    df.to_csv(path, index=False)
    return path


def _dekadal_csv(tmp_path, rows):
    df = pd.DataFrame(rows)
    path = tmp_path / ndma.NDMA_DEKADAL_CSV_NAME
    df.to_csv(path, index=False)
    return path


def _seed_county(conn, county_id="KE-43", name="Turkana"):
    db_module.upsert_rows("county", [{
        "county_id": county_id, "adm1_name": name, "adm1_pcode": county_id,
        "centroid_lat": 3.0, "centroid_lon": 35.0, "is_corridor": True,
    }], conn=conn)


# ---------------------------------------------------------------------------
# find_source_files
# ---------------------------------------------------------------------------

def test_find_source_files_raises_clearly_when_none_present(tmp_path):
    with pytest.raises(ndma.NdmaSourceFilesNotFoundError) as exc:
        ndma.find_source_files(tmp_path)
    msg = str(exc.value)
    assert ndma.NDMA_MONTHLY_CSV_NAME in msg
    assert ndma.NDMA_DEKADAL_CSV_NAME in msg
    assert ndma.NDMA_WORKBOOK_NAME in msg


def test_find_source_files_finds_the_two_csvs(tmp_path):
    _monthly_csv(tmp_path, [{"Year": 2026, "Month": 1,
                              "NDMA_bulletin_reported_rainfall_mm": 5.0,
                              "NDMA_long_term_average_mm": 4.0, "Data_status": "published bulletin values"}])
    _dekadal_csv(tmp_path, [{"Year": 2026, "Month": 1, "Period": "Monthly",
                              "Rainfall_mm_reported": 5.0, "LTA_mm_reported": 4.0,
                              "Source_URL": "https://example.org/bulletin"}])
    located = ndma.find_source_files(tmp_path)
    assert set(located.keys()) == {"monthly_csv", "dekadal_csv"}


# ---------------------------------------------------------------------------
# load_monthly_csv / load_dekadal_csv -- column validation, never guessing
# ---------------------------------------------------------------------------

def test_load_monthly_csv_fails_loudly_on_missing_column(tmp_path):
    path = _monthly_csv(tmp_path, [{"Year": 2026, "Month": 1,
                                     "NDMA_bulletin_reported_rainfall_mm": 5.0}])
    with pytest.raises(ndma.NdmaColumnMismatchError, match="NDMA_long_term_average_mm"):
        ndma.load_monthly_csv(path)


def test_load_dekadal_csv_rejects_undocumented_period_value(tmp_path):
    path = _dekadal_csv(tmp_path, [{"Year": 2026, "Month": 1, "Period": "Weekly 1",
                                     "Rainfall_mm_reported": 5.0, "LTA_mm_reported": 4.0,
                                     "Source_URL": "https://example.org"}])
    with pytest.raises(ndma.NdmaColumnMismatchError, match="Weekly 1"):
        ndma.load_dekadal_csv(path)


def test_derive_year_month_from_yyyy_mm_string(tmp_path):
    path = _dekadal_csv(tmp_path, [{"Year_Month": "2026-01", "Period": "Monthly",
                                     "Rainfall_mm_reported": 5.0, "LTA_mm_reported": 4.0,
                                     "Source_URL": "https://example.org"}])
    df = ndma.load_dekadal_csv(path)
    assert df.iloc[0]["Year"] == 2026 and df.iloc[0]["Month"] == 1


def test_derive_year_month_raises_when_unparseable(tmp_path):
    path = _dekadal_csv(tmp_path, [{"Period": "Monthly", "Rainfall_mm_reported": 5.0,
                                     "LTA_mm_reported": 4.0, "Source_URL": "https://example.org"}])
    with pytest.raises(ndma.NdmaColumnMismatchError, match="Year/Month"):
        ndma.load_dekadal_csv(path)


# ---------------------------------------------------------------------------
# build_rows / blanks-not-zero / the documented August 2025 conflict
# ---------------------------------------------------------------------------

def test_build_rows_never_coerces_blank_to_zero():
    monthly_df = ndma._derive_year_month(pd.DataFrame([
        {"Year": 2026, "Month": 3, "NDMA_bulletin_reported_rainfall_mm": None,
         "NDMA_long_term_average_mm": None, "Data_status": "un-extracted months"},
    ]), "monthly")
    dekadal_df = pd.DataFrame(columns=["Year", "Month", "Period", "Rainfall_mm_reported",
                                        "LTA_mm_reported", "Source_URL"])
    rows = ndma.build_rows(monthly_df, dekadal_df, "KE-43")
    # a fully-blank month produces no row at all, rather than a zero-valued one
    assert rows == []


def test_build_rows_reproduces_the_documented_august_2025_conflict():
    monthly_df = ndma._derive_year_month(pd.DataFrame([
        {"Year": 2025, "Month": 8, "NDMA_bulletin_reported_rainfall_mm": None,
         "NDMA_long_term_average_mm": None, "Data_status": "partial dekads"},
    ]), "monthly")
    dekadal_df = pd.DataFrame([
        {"Year": 2025, "Month": 8, "Period": "Dekad 1", "Rainfall_mm_reported": 6.26,
         "LTA_mm_reported": None, "Source_URL": "https://example.org/aug-d1"},
        {"Year": 2025, "Month": 8, "Period": "Dekad 2", "Rainfall_mm_reported": 14.97,
         "LTA_mm_reported": None, "Source_URL": "https://example.org/aug-d2"},
        {"Year": 2025, "Month": 8, "Period": "Dekad 3", "Rainfall_mm_reported": 6.55,
         "LTA_mm_reported": None, "Source_URL": "https://example.org/aug-d3"},
        {"Year": 2025, "Month": 8, "Period": "Monthly", "Rainfall_mm_reported": 16.38,
         "LTA_mm_reported": 20.0, "Source_URL": "https://example.org/aug-total"},
    ])
    rows = ndma.build_rows(monthly_df, dekadal_df, "KE-43")
    rows = ndma._apply_load_time_checks(rows)
    monthly_row = next(r for r in rows if r["period"] == "Monthly")
    # the stated total is kept untouched -- never replaced by the computed 27.78
    assert monthly_row["rainfall_mm_reported"] == 16.38
    assert "dekad_sum_mismatch" in monthly_row["quality_flag"]


def test_build_rows_reconciles_a_clean_month_without_flagging():
    monthly_df = ndma._derive_year_month(pd.DataFrame([
        {"Year": 2026, "Month": 1, "NDMA_bulletin_reported_rainfall_mm": None,
         "NDMA_long_term_average_mm": None, "Data_status": "published bulletin values"},
    ]), "monthly")
    dekadal_df = pd.DataFrame([
        {"Year": 2026, "Month": 1, "Period": p, "Rainfall_mm_reported": v,
         "LTA_mm_reported": None, "Source_URL": "https://example.org/jan"}
        for p, v in [("Dekad 1", 5.0), ("Dekad 2", 5.0), ("Dekad 3", 5.0), ("Monthly", 15.0)]
    ])
    rows = ndma.build_rows(monthly_df, dekadal_df, "KE-43")
    rows = ndma._apply_load_time_checks(rows)
    monthly_row = next(r for r in rows if r["period"] == "Monthly")
    assert monthly_row["quality_flag"] is None


def test_build_rows_handles_incomplete_april_2025_case_without_flagging():
    # Documented: only two of three dekads, no stated monthly total.
    monthly_df = ndma._derive_year_month(pd.DataFrame([
        {"Year": 2025, "Month": 4, "NDMA_bulletin_reported_rainfall_mm": None,
         "NDMA_long_term_average_mm": None, "Data_status": "partial dekads"},
    ]), "monthly")
    dekadal_df = pd.DataFrame([
        {"Year": 2025, "Month": 4, "Period": "Dekad 1", "Rainfall_mm_reported": 3.0,
         "LTA_mm_reported": None, "Source_URL": "https://example.org/apr-d1"},
        {"Year": 2025, "Month": 4, "Period": "Dekad 2", "Rainfall_mm_reported": 2.0,
         "LTA_mm_reported": None, "Source_URL": "https://example.org/apr-d2"},
    ])
    rows = ndma.build_rows(monthly_df, dekadal_df, "KE-43")
    rows = ndma._apply_load_time_checks(rows)
    assert not any(r["period"] == "Monthly" for r in rows)
    assert all(r["quality_flag"] is None for r in rows)


def test_build_rows_rejects_negative_rainfall():
    monthly_df = ndma._derive_year_month(pd.DataFrame(columns=[
        "Year", "Month", "NDMA_bulletin_reported_rainfall_mm",
        "NDMA_long_term_average_mm", "Data_status"]), "monthly")
    dekadal_df = pd.DataFrame([
        {"Year": 2026, "Month": 5, "Period": "Dekad 1", "Rainfall_mm_reported": -1.0,
         "LTA_mm_reported": None, "Source_URL": None},
    ])
    rows = ndma.build_rows(monthly_df, dekadal_df, "KE-43")
    with pytest.raises(ndma.NdmaColumnMismatchError, match="Negative"):
        ndma._apply_load_time_checks(rows)


# ---------------------------------------------------------------------------
# cross-source conflict between the two files for the same month
# ---------------------------------------------------------------------------

def test_merge_monthly_sources_keeps_dekadal_value_and_flags_conflict():
    monthly_survey = {(2026, 6): {
        "obs_id": "a", "county_id": "KE-43", "year": 2026, "month": 6, "period": "Monthly",
        "rainfall_mm_reported": 10.0, "lta_mm_reported": None, "quality_flag": None,
        "source_url": None,
    }}
    dekadal_rows = {(2026, 6, "Monthly"): {
        "obs_id": "b", "county_id": "KE-43", "year": 2026, "month": 6, "period": "Monthly",
        "rainfall_mm_reported": 18.0, "lta_mm_reported": None, "quality_flag": None,
        "source_url": "https://example.org/jun",
    }}
    merged = ndma._merge_monthly_sources(monthly_survey, dekadal_rows)
    assert len(merged) == 1
    assert merged[0]["rainfall_mm_reported"] == 18.0  # dekadal value kept
    assert merged[0]["quality_flag"] == ndma.CROSS_SOURCE_CONFLICT_FLAG


def test_merge_monthly_sources_agrees_without_flagging():
    monthly_survey = {(2026, 6): {
        "obs_id": "a", "county_id": "KE-43", "year": 2026, "month": 6, "period": "Monthly",
        "rainfall_mm_reported": 18.0, "lta_mm_reported": None, "quality_flag": None,
        "source_url": None,
    }}
    dekadal_rows = {(2026, 6, "Monthly"): {
        "obs_id": "b", "county_id": "KE-43", "year": 2026, "month": 6, "period": "Monthly",
        "rainfall_mm_reported": 18.1, "lta_mm_reported": None, "quality_flag": None,
        "source_url": "https://example.org/jun",
    }}
    merged = ndma._merge_monthly_sources(monthly_survey, dekadal_rows)
    assert merged[0]["quality_flag"] is None


def test_merge_monthly_sources_keeps_survey_only_months():
    monthly_survey = {(2024, 3): {
        "obs_id": "a", "county_id": "KE-43", "year": 2024, "month": 3, "period": "Monthly",
        "rainfall_mm_reported": 7.0, "lta_mm_reported": 6.0, "quality_flag": None,
        "source_url": None,
    }}
    merged = ndma._merge_monthly_sources(monthly_survey, {})
    assert len(merged) == 1
    assert merged[0]["rainfall_mm_reported"] == 7.0


# ---------------------------------------------------------------------------
# run() end-to-end, with synthetic fixture files
# ---------------------------------------------------------------------------

def test_find_source_files_and_load_workbook_located_by_column_shape(tmp_path):
    monthly_df = pd.DataFrame([{"Year": 2026, "Month": 1,
                                 "NDMA_bulletin_reported_rainfall_mm": 5.0,
                                 "NDMA_long_term_average_mm": 4.0,
                                 "Data_status": "published bulletin values"}])
    dekadal_df = pd.DataFrame([{"Year": 2026, "Month": 1, "Period": "Monthly",
                                 "Rainfall_mm_reported": 5.0, "LTA_mm_reported": 4.0,
                                 "Source_URL": "https://example.org/bulletin"}])
    quality_notes_df = pd.DataFrame([{"note": "x"}])
    sources_df = pd.DataFrame([{"source": "y"}])
    path = tmp_path / ndma.NDMA_WORKBOOK_NAME
    with pd.ExcelWriter(path) as writer:
        monthly_df.to_excel(writer, sheet_name="MonthlySheet", index=False)
        dekadal_df.to_excel(writer, sheet_name="DekadalSheet", index=False)
        quality_notes_df.to_excel(writer, sheet_name="QualityNotes", index=False)
        sources_df.to_excel(writer, sheet_name="Sources", index=False)

    located = ndma.find_source_files(tmp_path)
    assert set(located.keys()) == {"workbook"}
    loaded_monthly, loaded_dekadal = ndma.load_workbook(located["workbook"])
    assert loaded_monthly.iloc[0]["NDMA_bulletin_reported_rainfall_mm"] == 5.0
    assert loaded_dekadal.iloc[0]["Rainfall_mm_reported"] == 5.0


def test_run_raises_when_no_source_files_present(tmp_path):
    conn = db_module.connect(f":memory:#test_ndma_nofiles_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn)
    with pytest.raises(ndma.NdmaSourceFilesNotFoundError):
        ndma.run(data_dir=tmp_path, conn=conn)


def test_run_end_to_end_with_synthetic_fixtures(tmp_path):
    conn = db_module.connect(f":memory:#test_ndma_e2e_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn)

    _monthly_csv(tmp_path, [
        {"Year": 2026, "Month": 1, "NDMA_bulletin_reported_rainfall_mm": None,
         "NDMA_long_term_average_mm": None, "Data_status": "published bulletin values"},
        {"Year": 2026, "Month": 11, "NDMA_bulletin_reported_rainfall_mm": 9.5,
         "NDMA_long_term_average_mm": 11.0, "Data_status": "published bulletin values"},
    ])
    _dekadal_csv(tmp_path, [
        {"Year": 2026, "Month": 1, "Period": p, "Rainfall_mm_reported": v,
         "LTA_mm_reported": None, "Source_URL": "https://example.org/jan"}
        for p, v in [("Dekad 1", 5.0), ("Dekad 2", 5.0), ("Dekad 3", 5.0), ("Monthly", 15.0)]
    ])

    result = ndma.run(data_dir=tmp_path, conn=conn)
    assert result["rows_written"] == 5  # 3 dekads + Jan monthly + Nov monthly
    assert result["county_id"] == "KE-43"
    assert len(result["source_ids"]) == 2

    stored = conn.execute(
        "SELECT county_id, year, month, period, rainfall_mm_reported FROM rainfall_observation "
        "ORDER BY year, month, period"
    ).fetchdf()
    assert len(stored) == 5
    nov_row = stored[(stored["year"] == 2026) & (stored["month"] == 11)]
    assert nov_row.iloc[0]["rainfall_mm_reported"] == 9.5


def test_run_records_provenance_rows(tmp_path):
    conn = db_module.connect(f":memory:#test_ndma_prov_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn)
    _monthly_csv(tmp_path, [{"Year": 2026, "Month": 1,
                              "NDMA_bulletin_reported_rainfall_mm": 5.0,
                              "NDMA_long_term_average_mm": 4.0, "Data_status": "published bulletin values"}])
    _dekadal_csv(tmp_path, [{"Year": 2026, "Month": 1, "Period": "Monthly",
                              "Rainfall_mm_reported": 5.0, "LTA_mm_reported": 4.0,
                              "Source_URL": "https://example.org/bulletin"}])
    ndma.run(data_dir=tmp_path, conn=conn)
    count = conn.execute(
        "SELECT COUNT(*) FROM dataset_source WHERE dataset_name LIKE 'ndma_%'"
    ).fetchone()[0]
    assert count == 2


def test_run_is_rerunnable_without_duplicating_rows(tmp_path):
    conn = db_module.connect(f":memory:#test_ndma_rerun_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn)
    _monthly_csv(tmp_path, [{"Year": 2026, "Month": 1,
                              "NDMA_bulletin_reported_rainfall_mm": 5.0,
                              "NDMA_long_term_average_mm": 4.0, "Data_status": "published bulletin values"}])
    _dekadal_csv(tmp_path, [{"Year": 2026, "Month": 1, "Period": "Monthly",
                              "Rainfall_mm_reported": 5.0, "LTA_mm_reported": 4.0,
                              "Source_URL": "https://example.org/bulletin"}])
    ndma.run(data_dir=tmp_path, conn=conn)
    ndma.run(data_dir=tmp_path, conn=conn)
    count = conn.execute("SELECT COUNT(*) FROM rainfall_observation").fetchone()[0]
    assert count == 1  # natural key (county_id, year, month, period) dedupes


# ---------------------------------------------------------------------------
# monthly_bulletin_view
# ---------------------------------------------------------------------------

def test_monthly_bulletin_view_reports_completeness_and_reconciliation(tmp_path):
    conn = db_module.connect(f":memory:#test_ndma_view_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn)
    _monthly_csv(tmp_path, [{"Year": 2026, "Month": 1,
                              "NDMA_bulletin_reported_rainfall_mm": None,
                              "NDMA_long_term_average_mm": None, "Data_status": "published bulletin values"}])
    _dekadal_csv(tmp_path, [
        {"Year": 2026, "Month": 1, "Period": p, "Rainfall_mm_reported": v,
         "LTA_mm_reported": None, "Source_URL": "https://example.org/jan"}
        for p, v in [("Dekad 1", 6.26), ("Dekad 2", 14.97), ("Dekad 3", 6.55), ("Monthly", 16.38)]
    ])
    ndma.run(data_dir=tmp_path, conn=conn)
    view = ndma.monthly_bulletin_view(conn=conn)
    row = view.iloc[0]
    assert bool(row["dekads_complete"]) is True
    assert bool(row["reconciles"]) is False
    assert row["monthly_total"] == 16.38