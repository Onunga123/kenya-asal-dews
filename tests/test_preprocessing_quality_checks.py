from __future__ import annotations

import uuid

import pytest

from src import db as db_module
from src.preprocessing import quality_checks as qc


# ---------------------------------------------------------------------------
# check_dekad_sum -- using the exact documented real numbers (Blueprint para 40)
# ---------------------------------------------------------------------------

def test_check_dekad_sum_flags_the_documented_august_2025_conflict():
    # Real documented numbers: dekads 6.26 + 14.97 + 6.55 = 27.78mm, stated total 16.38mm.
    result = qc.check_dekad_sum(6.26, 14.97, 6.55, 16.38)
    assert result["status"] == "flagged"
    assert result["computed_sum"] == 27.78
    assert result["stated_total"] == 16.38


def test_check_dekad_sum_passes_for_a_documented_reconciling_month():
    # The four documented reconciling months all sum exactly; using representative
    # values that sum cleanly within tolerance (exact real per-dekad figures for
    # those months were not individually itemised in the audit, only their totals).
    result = qc.check_dekad_sum(5.0, 5.0, 5.0, 15.0)
    assert result["status"] == "pass"
    assert result["delta"] == 0.0


def test_check_dekad_sum_incomplete_when_a_dekad_is_missing():
    # Matches the documented April 2025 case: only two of three dekads, no total.
    result = qc.check_dekad_sum(5.0, 5.0, None, None)
    assert result["status"] == "incomplete"
    assert result["computed_sum"] is None


def test_check_dekad_sum_no_stated_total_when_dekads_complete_but_no_total():
    result = qc.check_dekad_sum(1.0, 2.0, 3.0, None)
    assert result["status"] == "no_stated_total"
    assert result["computed_sum"] == 6.0


def test_check_dekad_sum_never_overwrites_either_input():
    # The returned dict must carry the stated total through unchanged -- the
    # function must never substitute the computed sum for it.
    result = qc.check_dekad_sum(6.26, 14.97, 6.55, 16.38)
    assert result["stated_total"] == 16.38  # not replaced by 27.78


# ---------------------------------------------------------------------------
# simple rule functions
# ---------------------------------------------------------------------------

def test_check_rainfall_non_negative():
    assert qc.check_rainfall_non_negative(None) is True
    assert qc.check_rainfall_non_negative(0.0) is True
    assert qc.check_rainfall_non_negative(12.5) is True
    assert qc.check_rainfall_non_negative(-0.01) is False
    assert qc.check_rainfall_non_negative(float("nan")) is False


def test_check_overall_phase_bounds():
    assert qc.check_overall_phase_bounds(None) is True  # not yet classified
    for p in (1, 2, 3, 4, 5):
        assert qc.check_overall_phase_bounds(p) is True
    assert qc.check_overall_phase_bounds(0) is False
    assert qc.check_overall_phase_bounds(6) is False
    assert qc.check_overall_phase_bounds(3.5) is False


def test_check_percentage_in_unit_interval():
    assert qc.check_percentage_in_unit_interval(None) is True
    assert qc.check_percentage_in_unit_interval(0.0) is True
    assert qc.check_percentage_in_unit_interval(1.0) is True
    assert qc.check_percentage_in_unit_interval(0.35) is True
    assert qc.check_percentage_in_unit_interval(-0.1) is False
    assert qc.check_percentage_in_unit_interval(1.01) is False
    assert qc.check_percentage_in_unit_interval(float("nan")) is False


def test_check_month_is_partial():
    assert qc.check_month_is_partial(2026, 10, data_through_year=2026, data_through_month=10) is False
    assert qc.check_month_is_partial(2026, 11, data_through_year=2026, data_through_month=10) is True
    assert qc.check_month_is_partial(2026, 12, data_through_year=2026, data_through_month=10) is True
    assert qc.check_month_is_partial(2025, 12, data_through_year=2026, data_through_month=10) is False


def test_check_file_fixity(tmp_path):
    path = tmp_path / "raw.csv"
    path.write_text("a,b\n1,2\n")
    from src.ingestion import utils
    real_hash = utils.sha256_file(path)
    assert qc.check_file_fixity(path, real_hash) is True
    assert qc.check_file_fixity(path, "0" * 64) is False
    assert qc.check_file_fixity(tmp_path / "missing.csv", real_hash) is False


# ---------------------------------------------------------------------------
# check_all() -- whole-database audit, synthetic fixtures
# ---------------------------------------------------------------------------

def _seed_county(conn):
    db_module.upsert_rows("county", [{
        "county_id": "KE-43", "adm1_name": "Turkana", "adm1_pcode": "KE-43",
        "centroid_lat": 3.0, "centroid_lon": 35.0, "is_corridor": True,
    }], conn=conn)


def test_check_all_flags_conflict_but_does_not_alter_values(tmp_path):
    conn = db_module.connect(f":memory:#test_qc_check_all_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn)

    rows = [
        {"obs_id": str(uuid.uuid4()), "county_id": "KE-43", "year": 2025, "month": 8,
         "period": "Dekad 1", "rainfall_mm_reported": 6.26, "lta_mm_reported": None,
         "quality_flag": None, "source_url": "https://example.org/aug1"},
        {"obs_id": str(uuid.uuid4()), "county_id": "KE-43", "year": 2025, "month": 8,
         "period": "Dekad 2", "rainfall_mm_reported": 14.97, "lta_mm_reported": None,
         "quality_flag": None, "source_url": "https://example.org/aug2"},
        {"obs_id": str(uuid.uuid4()), "county_id": "KE-43", "year": 2025, "month": 8,
         "period": "Dekad 3", "rainfall_mm_reported": 6.55, "lta_mm_reported": None,
         "quality_flag": None, "source_url": "https://example.org/aug3"},
        {"obs_id": str(uuid.uuid4()), "county_id": "KE-43", "year": 2025, "month": 8,
         "period": "Monthly", "rainfall_mm_reported": 16.38, "lta_mm_reported": 20.0,
         "quality_flag": None, "source_url": "https://example.org/aug-total"},
    ]
    db_module.upsert_rows("rainfall_observation", rows, conn=conn)

    report = qc.check_all(conn=conn)

    assert report["status"] == "flagged"
    conflicts = report["rainfall_observation"]["dekad_sum_conflicts"]
    assert len(conflicts) == 1
    assert conflicts[0]["year"] == 2025 and conflicts[0]["month"] == 8
    assert conflicts[0]["stated_total"] == 16.38  # untouched

    # The stated total in the database must be unchanged -- only quality_flag updates.
    stored = conn.execute(
        "SELECT rainfall_mm_reported, quality_flag FROM rainfall_observation "
        "WHERE county_id='KE-43' AND year=2025 AND month=8 AND period='Monthly'"
    ).fetchone()
    assert stored[0] == 16.38
    assert qc.DEKAD_SUM_MISMATCH_FLAG in stored[1]


def test_check_all_is_idempotent_does_not_duplicate_flag(tmp_path):
    conn = db_module.connect(f":memory:#test_qc_idempotent_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn)
    rows = [
        {"obs_id": str(uuid.uuid4()), "county_id": "KE-43", "year": 2025, "month": 8,
         "period": p, "rainfall_mm_reported": v, "lta_mm_reported": None,
         "quality_flag": None, "source_url": None}
        for p, v in [("Dekad 1", 6.26), ("Dekad 2", 14.97), ("Dekad 3", 6.55), ("Monthly", 16.38)]
    ]
    db_module.upsert_rows("rainfall_observation", rows, conn=conn)

    qc.check_all(conn=conn)
    qc.check_all(conn=conn)  # run twice

    stored = conn.execute(
        "SELECT quality_flag FROM rainfall_observation "
        "WHERE county_id='KE-43' AND year=2025 AND month=8 AND period='Monthly'"
    ).fetchone()[0]
    assert stored.count(qc.DEKAD_SUM_MISMATCH_FLAG) == 1


def test_check_all_passes_clean_reconciling_month():
    conn = db_module.connect(f":memory:#test_qc_clean_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn)
    rows = [
        {"obs_id": str(uuid.uuid4()), "county_id": "KE-43", "year": 2026, "month": 1,
         "period": p, "rainfall_mm_reported": v, "lta_mm_reported": None,
         "quality_flag": None, "source_url": None}
        for p, v in [("Dekad 1", 5.0), ("Dekad 2", 5.0), ("Dekad 3", 5.0), ("Monthly", 15.0)]
    ]
    db_module.upsert_rows("rainfall_observation", rows, conn=conn)
    report = qc.check_all(conn=conn)
    assert report["status"] == "pass"
    assert report["rainfall_observation"]["dekad_sum_conflicts"] == []


def test_check_all_catches_a_deliberately_corrupted_negative_row():
    conn = db_module.connect(f":memory:#test_qc_corrupted_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn)
    db_module.upsert_rows("rainfall_observation", [{
        "obs_id": str(uuid.uuid4()), "county_id": "KE-43", "year": 2026, "month": 2,
        "period": "Monthly", "rainfall_mm_reported": -5.0, "lta_mm_reported": None,
        "quality_flag": None, "source_url": None,
    }], conn=conn)
    report = qc.check_all(conn=conn)
    assert report["status"] == "flagged"
    assert len(report["rainfall_observation"]["non_negative_violations"]) == 1


def test_check_all_treats_null_ipc_fields_as_missing_not_violations():
    # Regression: fetchdf() renders SQL NULL in a nullable column as NaN; a
    # NULL overall_phase (ipc_api.py's "not yet classified" mapping) or a
    # NULL phase3_worse_percentage must never be reported as a violation.
    conn = db_module.connect(f":memory:#test_qc_ipc_null_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn)
    db_module.upsert_rows("dataset_source", [{
        "source_id": "src1", "dataset_name": "ipc", "organisation": "IPC",
        "access_url": "https://api.ipcinfo.org", "license": None,
        "accessed_at": "2026-12-13T00:00:00", "sha256": None, "row_count": 1,
        "open_status": "open",
    }], conn=conn)
    db_module.upsert_rows("ipc_observation", [{
        "ipc_obs_id": str(uuid.uuid4()), "county_id": "KE-43", "analysis_id": "anl1",
        "area_id": "area1", "year": 2026, "period": "C",
        "from_date": None, "to_date": None, "overall_phase": None,
        "estimated_population": None,
        "phase_1_population": None, "phase_2_population": None, "phase_3_population": None,
        "phase_4_population": None, "phase_5_population": None,
        "phase3_worse_population": None, "phase3_worse_percentage": None,
        "risk_of_famine": None, "fetched_at": "2026-12-13T00:00:00", "source_id": "src1",
    }], conn=conn)
    report = qc.check_all(conn=conn)
    assert report["ipc_observation"]["phase_bounds_violations"] == []
    assert report["ipc_observation"]["percentage_violations"] == []


def test_check_all_flags_partial_months_in_monthly_indicator():
    conn = db_module.connect(f":memory:#test_qc_partial_{uuid.uuid4().hex}")
    db_module.ensure_schema(conn)
    _seed_county(conn)
    db_module.upsert_rows("monthly_indicator", [
        {"indicator_id": str(uuid.uuid4()), "admin_id": "KE-43", "admin_level": "adm1",
         "year": 2026, "month": 10, "chirps_mm": 10.0},
        {"indicator_id": str(uuid.uuid4()), "admin_id": "KE-43", "admin_level": "adm1",
         "year": 2026, "month": 12, "chirps_mm": 2.0},
    ], conn=conn)
    report = qc.check_all(conn=conn)
    partial = report["monthly_indicator"]["partial_months"]
    assert {"admin_id": "KE-43", "year": 2026, "month": 12} in partial
    assert not any(p["month"] == 10 for p in partial)