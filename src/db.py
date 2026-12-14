"""DuckDB singleton connection, schema DDL, idempotent upserts and read helpers.

Schema source: Developer Handoff Section 10 (Table 16, ERD), reviewed and approved
per the architecture review of 11 December 2026. Key decisions from that review:

- Section 10's table lists eleven tables though its prose says "ten"; all eleven
  are implemented, plus one infrastructure table (schema_version) that is not a
  Section 10 table and does not replace any of the eleven.
- monthly_indicator's "lag columns" and "era5 columns nullable" are unenumerated
  in Section 10; placeholder nullable columns are used, disclosed in comments,
  pending the Phase 2A feature-engineering step for their real content.
- vulnerability_indicator's "nullable, county fallback" note could not be
  satisfied by subcounty_id alone: SQL NULL never equals NULL for uniqueness
  purposes, so repeated ingestion of a county-level fallback row (no approved
  sub-county breakdown) would duplicate rather than update. Approved fix:
  vulnerability_indicator carries both a nullable county_id and a nullable
  subcounty_id, a CHECK that exactly one is set, and two separate UNIQUE
  constraints -- (county_id, reference_year) and (subcounty_id, reference_year)
  -- so each granularity dedupes correctly without the other interfering.
- Upserts use INSERT ... ON CONFLICT ... DO UPDATE (verified supported), never
  delete-then-insert: deleting a parent row referenced by a foreign key, even
  transiently within a transaction, risks a constraint violation; ON CONFLICT
  never deletes.
- DuckDB enforces foreign keys (verified) but does not reject NaN/Infinity into
  DOUBLE columns (verified) -- that check is done here in Python before any SQL
  is built, and a batch containing one is rejected whole, not silently coerced.
- A single INSERT ... ON CONFLICT statement whose VALUES list itself contains two
  rows mapping to the same natural key does not reliably apply last-write-wins
  (verified: DuckDB kept the first occurrence's value here, not the last) -- so
  within-batch duplicates are detected and resolved to last-write-wins in Python
  before any SQL is built, never left for the database to arbitrate.
"""

from __future__ import annotations

import math
import threading
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence, Union

import duckdb
import pandas as pd

from config.settings import PROJECT_ROOT

DB_PATH = PROJECT_ROOT / "data" / "processed" / "warehouse.duckdb"

_lock = threading.Lock()
_connections: dict[str, duckdb.DuckDBPyConnection] = {}

SCHEMA_DDL: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS schema_version (
        version INTEGER NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS county (
        county_id VARCHAR PRIMARY KEY,
        adm1_name VARCHAR NOT NULL,
        adm1_pcode VARCHAR,
        centroid_lat DOUBLE,
        centroid_lon DOUBLE,
        is_corridor BOOLEAN DEFAULT FALSE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS sub_county (
        subcounty_id VARCHAR PRIMARY KEY,
        county_id VARCHAR NOT NULL REFERENCES county(county_id),
        adm2_name VARCHAR NOT NULL,
        adm2_pcode VARCHAR,
        area_km2 DOUBLE
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS dataset_source (
        source_id VARCHAR PRIMARY KEY,
        dataset_name VARCHAR NOT NULL,
        organisation VARCHAR NOT NULL,
        access_url VARCHAR NOT NULL,
        license VARCHAR,
        accessed_at TIMESTAMP NOT NULL,
        sha256 VARCHAR,
        row_count BIGINT,
        open_status VARCHAR,
        metadata_json VARCHAR
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS model_run (
        model_run_id VARCHAR PRIMARY KEY,
        algorithm VARCHAR NOT NULL,
        label_scheme VARCHAR NOT NULL,
        trained_at TIMESTAMP NOT NULL,
        params_json VARCHAR,
        metrics_json VARCHAR,
        artifact_path VARCHAR,
        data_through VARCHAR
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS monthly_indicator (
        indicator_id VARCHAR PRIMARY KEY,
        admin_id VARCHAR NOT NULL,
        admin_level VARCHAR NOT NULL CHECK (admin_level IN ('adm1','adm2')),
        year INTEGER NOT NULL,
        month INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
        chirps_mm DOUBLE,
        spi_1 DOUBLE,
        spi_3 DOUBLE,
        spi_6 DOUBLE,
        rain_anom_1m DOUBLE,
        chirps_mm_lag1 DOUBLE,
        chirps_mm_lag2 DOUBLE,
        chirps_mm_lag3 DOUBLE,
        era5_temp_mean DOUBLE,
        era5_precip_mm DOUBLE,
        data_through BOOLEAN DEFAULT FALSE,
        UNIQUE (admin_id, year, month)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS rainfall_observation (
        obs_id VARCHAR PRIMARY KEY,
        county_id VARCHAR NOT NULL REFERENCES county(county_id),
        year INTEGER NOT NULL,
        month INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
        period VARCHAR NOT NULL CHECK (period IN ('Dekad 1','Dekad 2','Dekad 3','Monthly')),
        rainfall_mm_reported DOUBLE,
        lta_mm_reported DOUBLE,
        quality_flag VARCHAR,
        source_url VARCHAR,
        UNIQUE (county_id, year, month, period)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS ipc_observation (
        ipc_obs_id VARCHAR PRIMARY KEY,
        county_id VARCHAR NOT NULL REFERENCES county(county_id),
        analysis_id VARCHAR NOT NULL,
        area_id VARCHAR NOT NULL,
        year INTEGER NOT NULL,
        period VARCHAR NOT NULL CHECK (period IN ('C','P','A')),
        from_date DATE,
        to_date DATE,
        overall_phase INTEGER CHECK (overall_phase BETWEEN 1 AND 5),
        estimated_population BIGINT,
        phase_1_population BIGINT,
        phase_2_population BIGINT,
        phase_3_population BIGINT,
        phase_4_population BIGINT,
        phase_5_population BIGINT,
        phase3_worse_population BIGINT,
        phase3_worse_percentage DOUBLE,
        risk_of_famine BOOLEAN,
        fetched_at TIMESTAMP NOT NULL,
        source_id VARCHAR REFERENCES dataset_source(source_id),
        UNIQUE (analysis_id, area_id, period)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS labels (
        label_id VARCHAR PRIMARY KEY,
        admin_id VARCHAR NOT NULL,
        year INTEGER NOT NULL,
        month INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
        label_class VARCHAR NOT NULL,
        label_scheme VARCHAR NOT NULL CHECK (label_scheme IN ('ipc','ndma','spi')),
        source_ref VARCHAR,
        coverage_flag VARCHAR,
        UNIQUE (admin_id, year, month, label_scheme)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS forecast (
        forecast_id VARCHAR PRIMARY KEY,
        admin_id VARCHAR NOT NULL,
        model_run_id VARCHAR NOT NULL REFERENCES model_run(model_run_id),
        target_year INTEGER NOT NULL,
        target_month INTEGER NOT NULL CHECK (target_month BETWEEN 1 AND 12),
        lead_months INTEGER NOT NULL,
        predicted_class VARCHAR NOT NULL,
        prob_normal DOUBLE NOT NULL,
        prob_alert DOUBLE NOT NULL,
        prob_alarm DOUBLE NOT NULL,
        prob_emergency DOUBLE NOT NULL,
        UNIQUE (admin_id, model_run_id, target_year, target_month)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS drought_risk_index (
        dri_id VARCHAR PRIMARY KEY,
        admin_id VARCHAR NOT NULL,
        year INTEGER NOT NULL,
        month INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
        hazard_component DOUBLE,
        food_security_component DOUBLE,
        vulnerability_component DOUBLE,
        missing_components VARCHAR,
        dri_score DOUBLE,
        weights_version VARCHAR,
        UNIQUE (admin_id, year, month)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS vulnerability_indicator (
        vuln_id VARCHAR PRIMARY KEY,
        county_id VARCHAR REFERENCES county(county_id),
        subcounty_id VARCHAR REFERENCES sub_county(subcounty_id),
        reference_year INTEGER NOT NULL,
        population BIGINT,
        pop_density_km2 DOUBLE,
        dist_water_km DOUBLE,
        data_source VARCHAR,
        CHECK (
            (county_id IS NOT NULL AND subcounty_id IS NULL)
            OR (county_id IS NULL AND subcounty_id IS NOT NULL)
        ),
        UNIQUE (county_id, reference_year),
        UNIQUE (subcounty_id, reference_year)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS synthetic_rainfall (
        synthetic_id VARCHAR PRIMARY KEY,
        dataset_id VARCHAR NOT NULL,
        generator_version VARCHAR NOT NULL,
        generation_timestamp TIMESTAMP NOT NULL,
        random_seed INTEGER NOT NULL,
        county_id VARCHAR NOT NULL REFERENCES county(county_id),
        county_name VARCHAR NOT NULL,
        year INTEGER NOT NULL,
        month INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
        rainfall_mm DOUBLE NOT NULL,
        unit VARCHAR NOT NULL,
        generation_method VARCHAR NOT NULL,
        simulation_classification VARCHAR NOT NULL,
        episode_multiplier DOUBLE NOT NULL,
        source_status VARCHAR NOT NULL CHECK (source_status = 'SYNTHETIC'),
        official_observation BOOLEAN NOT NULL CHECK (official_observation = FALSE),
        UNIQUE (dataset_id, county_id, year, month)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS synthetic_ndma (
        synthetic_ndma_id VARCHAR PRIMARY KEY, dataset_id VARCHAR NOT NULL,
        generator_version VARCHAR NOT NULL, generation_timestamp TIMESTAMP NOT NULL,
        random_seed INTEGER NOT NULL, county_id VARCHAR NOT NULL REFERENCES county(county_id),
        county_name VARCHAR NOT NULL, year INTEGER NOT NULL,
        month INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
        reporting_period VARCHAR NOT NULL, rainfall_status VARCHAR,
        simulated_rainfall_mm DOUBLE,
        vegetation_condition_index DOUBLE, water_availability_index DOUBLE,
        livelihood_condition_index DOUBLE, food_security_pressure_index DOUBLE,
        drought_phase VARCHAR, reporting_complete BOOLEAN NOT NULL,
        simulation_episode VARCHAR NOT NULL,
        source_status VARCHAR NOT NULL CHECK (source_status = 'SYNTHETIC'),
        official_ndma_observation BOOLEAN NOT NULL CHECK (official_ndma_observation = FALSE),
        official_source_url VARCHAR, archive_guid VARCHAR,
        rainfall_unit VARCHAR NOT NULL, vegetation_unit VARCHAR NOT NULL,
        water_unit VARCHAR NOT NULL, livelihood_unit VARCHAR NOT NULL,
        food_security_pressure_unit VARCHAR NOT NULL, provenance_note VARCHAR NOT NULL,
        UNIQUE (dataset_id, county_id, year, month)
    );
    """,
]

MIGRATIONS: list[tuple[int, str, list[str]]] = [
    (2, "Add explicit synthetic NDMA units and provenance", [
        "ALTER TABLE synthetic_ndma ADD COLUMN IF NOT EXISTS rainfall_unit VARCHAR",
        "ALTER TABLE synthetic_ndma ADD COLUMN IF NOT EXISTS vegetation_unit VARCHAR",
        "ALTER TABLE synthetic_ndma ADD COLUMN IF NOT EXISTS water_unit VARCHAR",
        "ALTER TABLE synthetic_ndma ADD COLUMN IF NOT EXISTS livelihood_unit VARCHAR",
        "ALTER TABLE synthetic_ndma ADD COLUMN IF NOT EXISTS food_security_pressure_unit VARCHAR",
    ]),
    (3, "Add synthetic NDMA simulated rainfall field", [
        "ALTER TABLE synthetic_ndma ADD COLUMN IF NOT EXISTS simulated_rainfall_mm DOUBLE",
    ]),
    (4, "Add structured source metadata", [
        "ALTER TABLE dataset_source ADD COLUMN IF NOT EXISTS metadata_json VARCHAR",
    ]),
]

CURRENT_SCHEMA_VERSION = 4

TABLE_COLUMNS: dict[str, list[str]] = {
    "county": ["county_id", "adm1_name", "adm1_pcode", "centroid_lat", "centroid_lon", "is_corridor"],
    "sub_county": ["subcounty_id", "county_id", "adm2_name", "adm2_pcode", "area_km2"],
    "dataset_source": ["source_id", "dataset_name", "organisation", "access_url", "license",
                        "accessed_at", "sha256", "row_count", "open_status", "metadata_json"],
    "model_run": ["model_run_id", "algorithm", "label_scheme", "trained_at", "params_json",
                  "metrics_json", "artifact_path", "data_through"],
    "monthly_indicator": ["indicator_id", "admin_id", "admin_level", "year", "month", "chirps_mm",
                           "spi_1", "spi_3", "spi_6", "rain_anom_1m", "chirps_mm_lag1",
                           "chirps_mm_lag2", "chirps_mm_lag3", "era5_temp_mean", "era5_precip_mm",
                           "data_through"],
    "rainfall_observation": ["obs_id", "county_id", "year", "month", "period",
                              "rainfall_mm_reported", "lta_mm_reported", "quality_flag", "source_url"],
    "ipc_observation": ["ipc_obs_id", "county_id", "analysis_id", "area_id", "year", "period",
                         "from_date", "to_date", "overall_phase", "estimated_population",
                         "phase_1_population", "phase_2_population", "phase_3_population",
                         "phase_4_population", "phase_5_population", "phase3_worse_population",
                         "phase3_worse_percentage", "risk_of_famine", "fetched_at", "source_id"],
    "labels": ["label_id", "admin_id", "year", "month", "label_class", "label_scheme",
               "source_ref", "coverage_flag"],
    "forecast": ["forecast_id", "admin_id", "model_run_id", "target_year", "target_month",
                 "lead_months", "predicted_class", "prob_normal", "prob_alert", "prob_alarm",
                 "prob_emergency"],
    "drought_risk_index": ["dri_id", "admin_id", "year", "month", "hazard_component",
                            "food_security_component", "vulnerability_component",
                            "missing_components", "dri_score", "weights_version"],
    "vulnerability_indicator": ["vuln_id", "county_id", "subcounty_id", "reference_year",
                                 "population", "pop_density_km2", "dist_water_km", "data_source"],
    "synthetic_rainfall": ["synthetic_id", "dataset_id", "generator_version", "generation_timestamp",
                            "random_seed", "county_id", "county_name", "year", "month", "rainfall_mm",
                            "unit", "generation_method", "simulation_classification", "episode_multiplier",
                            "source_status", "official_observation"],
    "synthetic_ndma": ["synthetic_ndma_id", "dataset_id", "generator_version", "generation_timestamp",
                       "random_seed", "county_id", "county_name", "year", "month", "reporting_period",
                       "rainfall_status", "vegetation_condition_index", "water_availability_index",
                       "simulated_rainfall_mm",
                       "livelihood_condition_index", "food_security_pressure_index", "drought_phase",
                       "reporting_complete", "simulation_episode", "source_status",
                       "official_ndma_observation", "official_source_url", "archive_guid",
                       "rainfall_unit", "vegetation_unit", "water_unit", "livelihood_unit",
                       "food_security_pressure_unit", "provenance_note"],
}

TABLE_PK: dict[str, str] = {
    "county": "county_id",
    "sub_county": "subcounty_id",
    "dataset_source": "source_id",
    "model_run": "model_run_id",
    "monthly_indicator": "indicator_id",
    "rainfall_observation": "obs_id",
    "ipc_observation": "ipc_obs_id",
    "labels": "label_id",
    "forecast": "forecast_id",
    "drought_risk_index": "dri_id",
    "vulnerability_indicator": "vuln_id",
    "synthetic_rainfall": "synthetic_id",
    "synthetic_ndma": "synthetic_ndma_id",
}

NaturalKey = Union[tuple[str, ...], Callable[[Mapping[str, Any]], tuple[str, ...]]]


def _vulnerability_key(row: Mapping[str, Any]) -> tuple[str, ...]:
    """vulnerability_indicator's natural key depends on which FK the row sets.

    Approved design (architecture review, 11 December 2026): county-level rows
    key on (county_id, reference_year); sub-county-level rows key on
    (subcounty_id, reference_year). A row must set exactly one of the two FKs
    (enforced by the table's CHECK constraint too).
    """
    has_county = row.get("county_id") is not None
    has_subcounty = row.get("subcounty_id") is not None
    if has_county and not has_subcounty:
        return ("county_id", "reference_year")
    if has_subcounty and not has_county:
        return ("subcounty_id", "reference_year")
    raise ValueError(
        "vulnerability_indicator row must set exactly one of county_id or subcounty_id, "
        f"got county_id={row.get('county_id')!r} subcounty_id={row.get('subcounty_id')!r}"
    )


NATURAL_KEYS: dict[str, NaturalKey] = {
    "county": ("county_id",),
    "sub_county": ("subcounty_id",),
    "dataset_source": ("source_id",),
    "model_run": ("model_run_id",),
    "monthly_indicator": ("admin_id", "year", "month"),
    "rainfall_observation": ("county_id", "year", "month", "period"),
    "ipc_observation": ("analysis_id", "area_id", "period"),
    "labels": ("admin_id", "year", "month", "label_scheme"),
    "forecast": ("admin_id", "model_run_id", "target_year", "target_month"),
    "drought_risk_index": ("admin_id", "year", "month"),
    "vulnerability_indicator": _vulnerability_key,
    "synthetic_rainfall": ("dataset_id", "county_id", "year", "month"),
    "synthetic_ndma": ("dataset_id", "county_id", "year", "month"),
}


def connect(db_path: str | Path | None = None) -> duckdb.DuckDBPyConnection:
    """Return the singleton connection for db_path (default: the project warehouse)."""
    key = str(db_path) if db_path is not None else str(DB_PATH)
    with _lock:
        conn = _connections.get(key)
        if conn is None:
            if key != ":memory:":
                Path(key).parent.mkdir(parents=True, exist_ok=True)
            conn = duckdb.connect(key)
            _connections[key] = conn
        return conn


def ensure_schema(conn: duckdb.DuckDBPyConnection | None = None) -> None:
    """Create every table/constraint if absent, then apply any pending migration."""
    conn = conn or connect()
    for statement in SCHEMA_DDL:
        conn.execute(statement)

    row = conn.execute("SELECT version FROM schema_version LIMIT 1").fetchone()
    if row is None:
        conn.execute("INSERT INTO schema_version VALUES (?)", [CURRENT_SCHEMA_VERSION])
        return

    current_version = row[0]
    for version, _description, statements in sorted(MIGRATIONS, key=lambda m: m[0]):
        if version <= current_version:
            continue
        for statement in statements:
            conn.execute(statement)
        conn.execute("UPDATE schema_version SET version = ?", [version])
        current_version = version


def _reject_non_finite(table: str, rows: Sequence[Mapping[str, Any]]) -> None:
    """Reject the whole batch if any analytical numeric value is NaN or infinite."""
    for i, row in enumerate(rows):
        for column, value in row.items():
            if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
                raise ValueError(
                    f"Rejected batch for '{table}': row {i} column '{column}' is "
                    f"{value!r} (NaN/Infinity are never written; fix or flag the source row)"
                )


def _dedupe_last_write_wins(
    rows: Sequence[Mapping[str, Any]], key_columns: tuple[str, ...]
) -> list[Mapping[str, Any]]:
    """Collapse rows sharing a natural key to the last occurrence, preserving order."""
    by_key: dict[tuple[Any, ...], Mapping[str, Any]] = {}
    order: list[tuple[Any, ...]] = []
    for row in rows:
        key = tuple(row[c] for c in key_columns)
        if key not in by_key:
            order.append(key)
        by_key[key] = row
    return [by_key[key] for key in order]


def upsert_rows(
    table: str,
    rows: Sequence[Mapping[str, Any]],
    conn: duckdb.DuckDBPyConnection | None = None,
) -> int:
    """Batch upsert via INSERT ... ON CONFLICT ... DO UPDATE, inside one transaction."""
    if table not in TABLE_COLUMNS:
        raise ValueError(f"Unknown table '{table}'")
    if not rows:
        return 0

    valid_columns = set(TABLE_COLUMNS[table])
    for i, row in enumerate(rows):
        unknown = set(row.keys()) - valid_columns
        if unknown:
            raise ValueError(f"Row {i} for '{table}' has unknown column(s) {sorted(unknown)}")

    _reject_non_finite(table, rows)

    key_spec = NATURAL_KEYS[table]
    groups: dict[tuple[str, ...], list[Mapping[str, Any]]] = {}
    for row in rows:
        key_columns = key_spec(row) if callable(key_spec) else key_spec
        groups.setdefault(key_columns, []).append(row)

    pk_column = TABLE_PK[table]
    conn = conn or connect()
    total_written = 0

    conn.execute("BEGIN TRANSACTION")
    try:
        for key_columns, group_rows in groups.items():
            deduped = _dedupe_last_write_wins(group_rows, key_columns)
            columns = list(deduped[0].keys())
            update_columns = [c for c in columns if c not in key_columns and c != pk_column]

            placeholders = ", ".join(["?"] * len(columns))
            conflict_target = ", ".join(key_columns)
            set_clause = ", ".join(f"{c} = EXCLUDED.{c}" for c in update_columns)
            sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"
            if set_clause:
                sql += f" ON CONFLICT ({conflict_target}) DO UPDATE SET {set_clause}"
            else:
                sql += f" ON CONFLICT ({conflict_target}) DO NOTHING"

            for row in deduped:
                conn.execute(sql, [row[c] for c in columns])
            total_written += len(deduped)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    return total_written


def get_panel(
    admin_id: str | None = None,
    year: int | None = None,
    month: int | None = None,
    conn: duckdb.DuckDBPyConnection | None = None,
) -> pd.DataFrame:
    """Read monthly_indicator rows, optionally filtered."""
    conn = conn or connect()
    clauses, params = [], []
    if admin_id is not None:
        clauses.append("admin_id = ?")
        params.append(admin_id)
    if year is not None:
        clauses.append("year = ?")
        params.append(year)
    if month is not None:
        clauses.append("month = ?")
        params.append(month)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return conn.execute(f"SELECT * FROM monthly_indicator {where}", params).fetchdf()


def get_forecasts(
    admin_id: str | None = None,
    model_run_id: str | None = None,
    conn: duckdb.DuckDBPyConnection | None = None,
) -> pd.DataFrame:
    """Read forecast rows, optionally filtered."""
    conn = conn or connect()
    clauses, params = [], []
    if admin_id is not None:
        clauses.append("admin_id = ?")
        params.append(admin_id)
    if model_run_id is not None:
        clauses.append("model_run_id = ?")
        params.append(model_run_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return conn.execute(f"SELECT * FROM forecast {where}", params).fetchdf()


def get_ipc(
    county_id: str | None = None,
    conn: duckdb.DuckDBPyConnection | None = None,
) -> pd.DataFrame:
    """Read ipc_observation rows, optionally filtered by county."""
    conn = conn or connect()
    if county_id is not None:
        return conn.execute(
            "SELECT * FROM ipc_observation WHERE county_id = ?", [county_id]
        ).fetchdf()
    return conn.execute("SELECT * FROM ipc_observation").fetchdf()


def get_dri(
    admin_id: str | None = None,
    conn: duckdb.DuckDBPyConnection | None = None,
) -> pd.DataFrame:
    """Read drought_risk_index rows, optionally filtered by admin unit."""
    conn = conn or connect()
    if admin_id is not None:
        return conn.execute(
            "SELECT * FROM drought_risk_index WHERE admin_id = ?", [admin_id]
        ).fetchdf()
    return conn.execute("SELECT * FROM drought_risk_index").fetchdf()


def get_provenance(
    dataset_name: str | None = None,
    conn: duckdb.DuckDBPyConnection | None = None,
) -> pd.DataFrame:
    """Read dataset_source rows, optionally filtered by dataset name."""
    conn = conn or connect()
    if dataset_name is not None:
        return conn.execute(
            "SELECT * FROM dataset_source WHERE dataset_name = ?", [dataset_name]
        ).fetchdf()
    return conn.execute("SELECT * FROM dataset_source").fetchdf()


def validate_phase(phase: int) -> bool:
    """IPC overall_phase / labels phase bounds: integer 1-5."""
    return isinstance(phase, int) and 1 <= phase <= 5


def validate_probabilities(
    prob_normal: float,
    prob_alert: float,
    prob_alarm: float,
    prob_emergency: float,
    tol: float = 1e-6,
) -> bool:
    """Forecast probabilities must each be in [0,1] and sum to 1 within tol."""
    probs = (prob_normal, prob_alert, prob_alarm, prob_emergency)
    if any(math.isnan(p) or math.isinf(p) for p in probs):
        return False
    if any(p < 0.0 or p > 1.0 for p in probs):
        return False
    return abs(sum(probs) - 1.0) <= tol


def validate_month(month: int) -> bool:
    """Calendar month bounds: 1-12."""
    return isinstance(month, int) and 1 <= month <= 12


def validate_spi(value: float) -> bool:
    """SPI values outside [-4, 4] are flagged, not dropped, per Section 10."""
    if math.isnan(value) or math.isinf(value):
        return False
    return -4.0 <= value <= 4.0