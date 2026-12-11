"""Full test plan for db.py, run against isolated :memory: / tmp_path connections only."""
import math
import uuid

import duckdb
import pytest

from src import db


def fresh_conn():
    key = f":memory:#{uuid.uuid4()}"
    return db.connect(key)


def seed_reference_data(conn):
    db.upsert_rows("county", [
        {"county_id": "KE_TUR", "adm1_name": "Turkana", "adm1_pcode": "KE023",
         "centroid_lat": 3.1, "centroid_lon": 35.6, "is_corridor": True},
        {"county_id": "KE_MAR", "adm1_name": "Marsabit", "adm1_pcode": "KE010",
         "centroid_lat": 2.3, "centroid_lon": 37.9, "is_corridor": True},
    ], conn=conn)
    db.upsert_rows("sub_county", [
        {"subcounty_id": "KE_TUR_01", "county_id": "KE_TUR", "adm2_name": "Turkana Central",
         "adm2_pcode": "KE02301", "area_km2": 1200.0},
    ], conn=conn)
    db.upsert_rows("dataset_source", [
        {"source_id": "src1", "dataset_name": "chirps_v3", "organisation": "CHC",
         "access_url": "data.chc.ucsb.edu/...", "license": "CC BY 4.0",
         "accessed_at": "2026-12-11 00:00:00", "sha256": "abc", "row_count": 12,
         "open_status": "open"},
    ], conn=conn)
    db.upsert_rows("model_run", [
        {"model_run_id": "run1", "algorithm": "rf", "label_scheme": "ndma",
         "trained_at": "2026-12-11 00:00:00", "params_json": "{}", "metrics_json": "{}",
         "artifact_path": "models/artifacts/run1.joblib", "data_through": "2026-10"},
    ], conn=conn)


# 1-2. Fresh creation + repeated schema init
def test_fresh_creation_and_repeat_init():
    conn = fresh_conn()
    db.ensure_schema(conn)
    tables = {r[0] for r in conn.execute("SHOW TABLES").fetchall()}
    expected = set(db.TABLE_COLUMNS.keys()) | {"schema_version"}
    assert expected.issubset(tables)
    db.ensure_schema(conn)
    assert conn.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == 1


# 3. Schema version tracking
def test_schema_version_tracking():
    conn = fresh_conn()
    db.ensure_schema(conn)
    assert conn.execute("SELECT version FROM schema_version").fetchone()[0] == db.CURRENT_SCHEMA_VERSION
    db.ensure_schema(conn)
    assert conn.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == 1


# 4. FK enforcement
def test_fk_enforcement():
    conn = fresh_conn()
    db.ensure_schema(conn)
    with pytest.raises(duckdb.ConstraintException):
        db.upsert_rows("sub_county", [
            {"subcounty_id": "orphan", "county_id": "DOES_NOT_EXIST",
             "adm2_name": "x", "adm2_pcode": "y", "area_km2": 1.0}
        ], conn=conn)


# 5. PK / unique constraint enforcement
def test_pk_and_unique_enforcement():
    conn = fresh_conn()
    db.ensure_schema(conn)
    seed_reference_data(conn)
    with pytest.raises(duckdb.ConstraintException):
        conn.execute(
            "INSERT INTO county (county_id, adm1_name) VALUES ('KE_TUR', 'Duplicate')"
        )


# 6-7. Batch insert + repeated upsert (idempotency)
def test_batch_insert_and_idempotent_upsert():
    conn = fresh_conn()
    db.ensure_schema(conn)
    seed_reference_data(conn)
    rows = [{
        "indicator_id": f"mi_{m}", "admin_id": "KE_TUR", "admin_level": "adm1",
        "year": 2024, "month": m, "chirps_mm": float(m * 10),
        "spi_1": None, "spi_3": None, "spi_6": None, "rain_anom_1m": None,
        "chirps_mm_lag1": None, "chirps_mm_lag2": None, "chirps_mm_lag3": None,
        "era5_temp_mean": None, "era5_precip_mm": None, "data_through": False,
    } for m in range(1, 13)]
    n1 = db.upsert_rows("monthly_indicator", rows, conn=conn)
    assert n1 == 12
    panel = db.get_panel(admin_id="KE_TUR", year=2024, conn=conn)
    assert len(panel) == 12

    rows2 = [dict(r, chirps_mm=999.0) for r in rows]
    n2 = db.upsert_rows("monthly_indicator", rows2, conn=conn)
    assert n2 == 12
    panel2 = db.get_panel(admin_id="KE_TUR", year=2024, conn=conn)
    assert len(panel2) == 12
    assert (panel2["chirps_mm"] == 999.0).all()


# 8. Duplicate natural keys within one batch -> deterministic last-write-wins
def test_duplicate_keys_within_batch_last_write_wins():
    conn = fresh_conn()
    db.ensure_schema(conn)
    seed_reference_data(conn)
    rows = [
        {"indicator_id": "a", "admin_id": "KE_TUR", "admin_level": "adm1", "year": 2024, "month": 1,
         "chirps_mm": 1.0, "spi_1": None, "spi_3": None, "spi_6": None, "rain_anom_1m": None,
         "chirps_mm_lag1": None, "chirps_mm_lag2": None, "chirps_mm_lag3": None,
         "era5_temp_mean": None, "era5_precip_mm": None, "data_through": False},
        {"indicator_id": "b", "admin_id": "KE_TUR", "admin_level": "adm1", "year": 2024, "month": 1,
         "chirps_mm": 2.0, "spi_1": None, "spi_3": None, "spi_6": None, "rain_anom_1m": None,
         "chirps_mm_lag1": None, "chirps_mm_lag2": None, "chirps_mm_lag3": None,
         "era5_temp_mean": None, "era5_precip_mm": None, "data_through": False},
    ]
    n = db.upsert_rows("monthly_indicator", rows, conn=conn)
    assert n == 1
    panel = db.get_panel(admin_id="KE_TUR", year=2024, month=1, conn=conn)
    assert len(panel) == 1
    assert panel.iloc[0]["chirps_mm"] == 2.0


# 9. Transaction rollback on partial failure
def test_transaction_rollback_on_failure():
    conn = fresh_conn()
    db.ensure_schema(conn)
    seed_reference_data(conn)
    before = len(db.get_panel(conn=conn))
    bad_rows = [
        {"indicator_id": "good", "admin_id": "KE_TUR", "admin_level": "adm1", "year": 2025, "month": 1,
         "chirps_mm": 1.0, "spi_1": None, "spi_3": None, "spi_6": None, "rain_anom_1m": None,
         "chirps_mm_lag1": None, "chirps_mm_lag2": None, "chirps_mm_lag3": None,
         "era5_temp_mean": None, "era5_precip_mm": None, "data_through": False},
        {"indicator_id": "bad", "admin_id": "KE_TUR", "admin_level": "adm1", "year": 2025, "month": 13,
         "chirps_mm": 1.0, "spi_1": None, "spi_3": None, "spi_6": None, "rain_anom_1m": None,
         "chirps_mm_lag1": None, "chirps_mm_lag2": None, "chirps_mm_lag3": None,
         "era5_temp_mean": None, "era5_precip_mm": None, "data_through": False},
    ]
    with pytest.raises(duckdb.ConstraintException):
        db.upsert_rows("monthly_indicator", bad_rows, conn=conn)
    after = len(db.get_panel(conn=conn))
    assert after == before


# 10. IPC analysis-period separation
def test_ipc_analysis_period_separation():
    conn = fresh_conn()
    db.ensure_schema(conn)
    seed_reference_data(conn)
    db.upsert_rows("ipc_observation", [
        {"ipc_obs_id": "ipc1", "county_id": "KE_TUR", "analysis_id": "A1", "area_id": "AREA1",
         "year": 2024, "period": "C", "from_date": "2024-01-01", "to_date": "2024-06-30",
         "overall_phase": 3, "estimated_population": 100000, "phase_1_population": 10000,
         "phase_2_population": 20000, "phase_3_population": 30000, "phase_4_population": 30000,
         "phase_5_population": 10000, "phase3_worse_population": 70000,
         "phase3_worse_percentage": 0.7, "risk_of_famine": False,
         "fetched_at": "2026-12-11 00:00:00", "source_id": "src1"},
        {"ipc_obs_id": "ipc2", "county_id": "KE_TUR", "analysis_id": "A2", "area_id": "AREA1",
         "year": 2024, "period": "C", "from_date": "2024-01-01", "to_date": "2024-06-30",
         "overall_phase": 4, "estimated_population": 100000, "phase_1_population": 5000,
         "phase_2_population": 15000, "phase_3_population": 30000, "phase_4_population": 40000,
         "phase_5_population": 10000, "phase3_worse_population": 80000,
         "phase3_worse_percentage": 0.8, "risk_of_famine": True,
         "fetched_at": "2026-12-11 00:00:00", "source_id": "src1"},
    ], conn=conn)
    ipc = db.get_ipc(county_id="KE_TUR", conn=conn)
    assert len(ipc) == 2


# 11. County/subcounty observations (vulnerability_indicator dual-key design)
def test_county_and_subcounty_vulnerability_rows():
    conn = fresh_conn()
    db.ensure_schema(conn)
    seed_reference_data(conn)
    db.upsert_rows("vulnerability_indicator", [
        {"vuln_id": "v_county", "county_id": "KE_MAR", "subcounty_id": None,
         "reference_year": 2024, "population": 50000, "pop_density_km2": 1.2,
         "dist_water_km": 5.0, "data_source": "worldpop"},
        {"vuln_id": "v_sub", "county_id": None, "subcounty_id": "KE_TUR_01",
         "reference_year": 2024, "population": 20000, "pop_density_km2": 2.0,
         "dist_water_km": 3.0, "data_source": "worldpop"},
    ], conn=conn)
    rows = conn.execute("SELECT * FROM vulnerability_indicator").fetchdf()
    assert len(rows) == 2

    db.upsert_rows("vulnerability_indicator", [
        {"vuln_id": "v_county_2", "county_id": "KE_MAR", "subcounty_id": None,
         "reference_year": 2024, "population": 55000, "pop_density_km2": 1.3,
         "dist_water_km": 4.5, "data_source": "worldpop"},
    ], conn=conn)
    rows2 = conn.execute("SELECT * FROM vulnerability_indicator WHERE county_id = 'KE_MAR'").fetchdf()
    assert len(rows2) == 1
    assert rows2.iloc[0]["population"] == 55000

    with pytest.raises(ValueError):
        db.upsert_rows("vulnerability_indicator", [
            {"vuln_id": "v_bad", "county_id": None, "subcounty_id": None,
             "reference_year": 2024, "population": 1, "pop_density_km2": 1.0,
             "dist_water_km": 1.0, "data_source": "x"},
        ], conn=conn)

    with pytest.raises(duckdb.ConstraintException):
        conn.execute(
            "INSERT INTO vulnerability_indicator "
            "(vuln_id, county_id, subcounty_id, reference_year) "
            "VALUES ('v_both', 'KE_MAR', 'KE_TUR_01', 2025)"
        )


# 12. Missing values and invalid numerical values
def test_missing_and_invalid_numeric_values():
    conn = fresh_conn()
    db.ensure_schema(conn)
    seed_reference_data(conn)
    with pytest.raises(ValueError):
        db.upsert_rows("monthly_indicator", [{
            "indicator_id": "nan1", "admin_id": "KE_TUR", "admin_level": "adm1",
            "year": 2026, "month": 1, "chirps_mm": float("nan"),
            "spi_1": None, "spi_3": None, "spi_6": None, "rain_anom_1m": None,
            "chirps_mm_lag1": None, "chirps_mm_lag2": None, "chirps_mm_lag3": None,
            "era5_temp_mean": None, "era5_precip_mm": None, "data_through": False,
        }], conn=conn)
    assert len(db.get_panel(admin_id="KE_TUR", year=2026, conn=conn)) == 0

    with pytest.raises(ValueError):
        db.upsert_rows("monthly_indicator", [{
            "indicator_id": "inf1", "admin_id": "KE_TUR", "admin_level": "adm1",
            "year": 2026, "month": 2, "chirps_mm": float("inf"),
            "spi_1": None, "spi_3": None, "spi_6": None, "rain_anom_1m": None,
            "chirps_mm_lag1": None, "chirps_mm_lag2": None, "chirps_mm_lag3": None,
            "era5_temp_mean": None, "era5_precip_mm": None, "data_through": False,
        }], conn=conn)

    db.upsert_rows("monthly_indicator", [{
        "indicator_id": "null1", "admin_id": "KE_TUR", "admin_level": "adm1",
        "year": 2026, "month": 3, "chirps_mm": None,
        "spi_1": None, "spi_3": None, "spi_6": None, "rain_anom_1m": None,
        "chirps_mm_lag1": None, "chirps_mm_lag2": None, "chirps_mm_lag3": None,
        "era5_temp_mean": None, "era5_precip_mm": None, "data_through": False,
    }], conn=conn)
    row = db.get_panel(admin_id="KE_TUR", year=2026, month=3, conn=conn).iloc[0]
    assert row["chirps_mm"] is None or pd_isna(row["chirps_mm"])

    with pytest.raises(ValueError):
        db.upsert_rows("monthly_indicator", [{
            "indicator_id": "bad_col", "admin_id": "KE_TUR", "admin_level": "adm1",
            "year": 2026, "month": 4, "not_a_real_column": 1.0,
        }], conn=conn)

    assert db.validate_phase(3) is True
    assert db.validate_phase(6) is False
    assert db.validate_probabilities(0.25, 0.25, 0.25, 0.25) is True
    assert db.validate_probabilities(0.5, 0.5, 0.5, 0.5) is False
    assert db.validate_probabilities(float("nan"), 0.3, 0.3, 0.3) is False
    assert db.validate_spi(2.5) is True
    assert db.validate_spi(9) is False
    assert db.validate_spi(float("inf")) is False
    assert db.validate_month(6) is True
    assert db.validate_month(13) is False


def pd_isna(x):
    import pandas as pd
    return pd.isna(x)


# 13. Provenance relationships
def test_provenance_relationships():
    conn = fresh_conn()
    db.ensure_schema(conn)
    seed_reference_data(conn)
    prov = db.get_provenance(dataset_name="chirps_v3", conn=conn)
    assert len(prov) == 1
    assert prov.iloc[0]["source_id"] == "src1"


# 14. Database reopening and persistence (file-backed, not :memory:)
def test_reopen_and_persistence(tmp_path):
    db_file = tmp_path / "test_warehouse.duckdb"
    conn1 = db.connect(str(db_file))
    db.ensure_schema(conn1)
    db.upsert_rows("county", [
        {"county_id": "KE_WAJ", "adm1_name": "Wajir", "adm1_pcode": "KE008",
         "centroid_lat": 1.7, "centroid_lon": 40.0, "is_corridor": True},
    ], conn=conn1)
    conn1.close()
    del db._connections[str(db_file)]
    conn2 = db.connect(str(db_file))
    rows = conn2.execute("SELECT * FROM county WHERE county_id = 'KE_WAJ'").fetchall()
    assert len(rows) == 1


# 15. Compatibility with the planned ingestion pipeline shape
def test_ingestion_shaped_batch():
    conn = fresh_conn()
    db.ensure_schema(conn)
    seed_reference_data(conn)
    six_counties = ["KE_TUR", "KE_MAR"]
    rows = []
    for admin_id in six_counties:
        for month in range(1, 13):
            rows.append({
                "indicator_id": f"{admin_id}_2024_{month:02d}",
                "admin_id": admin_id, "admin_level": "adm1", "year": 2024, "month": month,
                "chirps_mm": float(month), "spi_1": None, "spi_3": None, "spi_6": None,
                "rain_anom_1m": None, "chirps_mm_lag1": None, "chirps_mm_lag2": None,
                "chirps_mm_lag3": None, "era5_temp_mean": None, "era5_precip_mm": None,
                "data_through": False,
            })
    n = db.upsert_rows("monthly_indicator", rows, conn=conn)
    assert n == 24
    for admin_id in six_counties:
        assert len(db.get_panel(admin_id=admin_id, year=2024, conn=conn)) == 12