"""Deterministic synthetic rainfall for prototype-only development.

This module is separate from the real CHIRPS ingestion routes. Its values are
simulation outputs, not official observations and not calibrated to CHIRPS.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from config.settings import COUNTIES, PROCESSED_DATA_DIR
from src import db
from src.source_status import SourceStatus

DATASET_ID = "kenya_asal_synthetic_rainfall_v1"
GENERATOR_VERSION = "synthetic-rainfall-generator-1.0.0"
RANDOM_SEED = 20261213
UNIT = "mm/month"
WARNING = "SYNTHETIC RAINFALL DATA — FOR PROTOTYPE DEMONSTRATION ONLY. NOT OFFICIAL CHIRPS OBSERVATIONS."
START = "2000-01"
END = "2026-12"
OUTPUT_PATH = PROCESSED_DATA_DIR / "synthetic_rainfall.parquet"
PANEL_PATH = PROCESSED_DATA_DIR / "synthetic_admin_panel.parquet"
SOURCE_ID = "synthetic-rainfall-v1-source"

COUNTY_IDS = {
    "Turkana": "KE-43", "Marsabit": "KE-25", "Wajir": "KE-46",
    "Mandera": "KE-24", "Garissa": "KE-07", "Isiolo": "KE-09",
}
# Explicit domain assumptions; these were not fitted to CHIRPS observations.
ANNUAL_MEAN_MM = {
    "Turkana": 220.0, "Marsabit": 300.0, "Wajir": 260.0,
    "Mandera": 310.0, "Garissa": 380.0, "Isiolo": 430.0,
}
# March-May long rains and October-December short rains.
SEASON_WEIGHTS = (0.045, 0.045, 0.14, 0.16, 0.14, 0.055, 0.035, 0.035, 0.05, 0.10, 0.10, 0.095)
EPISODES = {
    "drought_2005": ("2005-01", "2006-06", 0.42),
    "drought_2011": ("2010-10", "2011-09", 0.38),
    "wet_2018": ("2018-03", "2018-12", 1.75),
    "drought_2022": ("2021-10", "2022-09", 0.35),
    "wet_2024": ("2024-03", "2024-12", 1.55),
}


def status() -> SourceStatus:
    return SourceStatus(
        name="Synthetic prototype rainfall",
        state="SYNTHETIC",
        coverage=f"{START} to {END}; six target counties; monthly",
        provenance=f"{DATASET_ID}; {GENERATOR_VERSION}; seed={RANDOM_SEED}",
        limitation="Simulated only; not official CHIRPS and not scientifically validated.",
    )


def _episode(period: pd.Period) -> tuple[str | None, float]:
    value = period.strftime("%Y-%m")
    for name, (start, end, multiplier) in EPISODES.items():
        if start <= value <= end:
            return name, multiplier
    return None, 1.0


def generate(*, generated_at: str | None = None) -> pd.DataFrame:
    """Generate exactly one finite, non-negative row per county-month."""
    months = pd.period_range(START, END, freq="M")
    rng = np.random.default_rng(RANDOM_SEED)
    year_factor = {year: float(np.exp(rng.normal(0.0, 0.22))) for year in sorted({p.year for p in months})}
    timestamp = generated_at or datetime.now(timezone.utc).isoformat()
    rows: list[dict[str, Any]] = []
    for county_index, county in enumerate(COUNTIES):
        county_rng = np.random.default_rng(RANDOM_SEED + county_index * 1009)
        for period in months:
            episode_name, episode_multiplier = _episode(period)
            mean = ANNUAL_MEAN_MM[county] * SEASON_WEIGHTS[period.month - 1]
            mean *= year_factor[period.year] * episode_multiplier
            shape = 2.2
            rainfall = float(county_rng.gamma(shape=shape, scale=max(mean, 1e-9) / shape))
            county_id = COUNTY_IDS[county]
            rows.append({
                "synthetic_id": f"{DATASET_ID}:{county_id}:{period}",
                "dataset_id": DATASET_ID,
                "generator_version": GENERATOR_VERSION,
                "generation_timestamp": timestamp,
                "random_seed": RANDOM_SEED,
                "county_id": county_id,
                "county_name": county,
                "year": period.year,
                "month": period.month,
                "rainfall_mm": rainfall,
                "unit": UNIT,
                "generation_method": "county climatology x seasonal weights x shared lognormal year factor x gamma(shape=2.2)",
                "simulation_classification": episode_name or "baseline_stochastic",
                "episode_multiplier": episode_multiplier,
                "source_status": "SYNTHETIC",
                "official_observation": False,
            })
    return pd.DataFrame(rows)


def _ensure_table(conn) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS synthetic_rainfall (
            synthetic_id VARCHAR PRIMARY KEY, dataset_id VARCHAR NOT NULL,
            generator_version VARCHAR NOT NULL, generation_timestamp TIMESTAMP NOT NULL,
            random_seed INTEGER NOT NULL, county_id VARCHAR NOT NULL REFERENCES county(county_id),
            county_name VARCHAR NOT NULL, year INTEGER NOT NULL,
            month INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12), rainfall_mm DOUBLE NOT NULL,
            unit VARCHAR NOT NULL, generation_method VARCHAR NOT NULL,
            simulation_classification VARCHAR NOT NULL, episode_multiplier DOUBLE NOT NULL,
            source_status VARCHAR NOT NULL CHECK (source_status = 'SYNTHETIC'),
            official_observation BOOLEAN NOT NULL CHECK (official_observation = FALSE),
            UNIQUE (dataset_id, county_id, year, month)
        )
    """)


def persist(frame: pd.DataFrame | None = None, *, conn=None, output_path: Path = OUTPUT_PATH) -> dict[str, Any]:
    """Persist synthetic data in its own table and separate panel artifact."""
    frame = frame.copy() if frame is not None else generate()
    expected = len(COUNTIES) * 324
    required = {"synthetic_id", "dataset_id", "county_id", "county_name", "year", "month", "rainfall_mm", "source_status"}
    if not required.issubset(frame.columns):
        raise ValueError(f"Synthetic rainfall missing columns: {sorted(required - set(frame.columns))}")
    if len(frame) != expected or frame.duplicated(["county_id", "year", "month"]).any():
        raise ValueError("Synthetic rainfall must contain one row per six-county month")
    if set(frame["county_name"]) != set(COUNTIES) or set(frame["source_status"]) != {"SYNTHETIC"}:
        raise ValueError("Synthetic rainfall has invalid county or source classification")
    if frame["official_observation"].any() or (frame["rainfall_mm"] < 0).any() or not np.isfinite(frame["rainfall_mm"]).all():
        raise ValueError("Synthetic rainfall must be finite, non-negative, and non-official")
    conn = conn or db.connect()
    db.ensure_schema(conn)
    _ensure_table(conn)
    digest = hashlib.sha256(frame.to_csv(index=False).encode()).hexdigest()
    db.upsert_rows("dataset_source", [{
        "source_id": SOURCE_ID, "dataset_name": DATASET_ID,
        "organisation": "Project simulation (not an external source)",
        "access_url": "local://synthetic-rainfall-generator", "license": "Internal prototype simulation",
        "accessed_at": datetime.now(timezone.utc), "sha256": digest,
        "row_count": len(frame), "open_status": "SYNTHETIC",
    }], conn=conn)
    columns = ["synthetic_id", "dataset_id", "generator_version", "generation_timestamp", "random_seed", "county_id", "county_name", "year", "month", "rainfall_mm", "unit", "generation_method", "simulation_classification", "episode_multiplier", "source_status", "official_observation"]
    db.upsert_rows("synthetic_rainfall", frame[columns].to_dict("records"), conn=conn)
    output_path = Path(output_path); output_path.parent.mkdir(parents=True, exist_ok=True); frame.to_parquet(output_path, index=False)
    panel = frame[["county_id", "county_name", "year", "month", "rainfall_mm", "unit", "source_status", "simulation_classification"]].copy()
    panel["synthetic_warning"] = WARNING
    panel.to_parquet(PANEL_PATH, index=False)
    return {"rows_written": len(frame), "output_path": str(output_path), "panel_path": str(PANEL_PATH), "warning": WARNING, "status": status().as_dict(), "source_id": SOURCE_ID}


def run(*, conn=None, output_path: Path = OUTPUT_PATH) -> dict[str, Any]:
    return persist(generate(), conn=conn, output_path=output_path)