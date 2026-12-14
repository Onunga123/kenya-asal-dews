"""Deterministic NDMA demonstration data, isolated from real NDMA tables.

These records are simulation outputs for UI and integration demonstrations only.
They are not official NDMA bulletins, observations, classifications, or alerts.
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

DATASET_ID = "kenya_asal_synthetic_ndma_demo_v1"
GENERATOR_VERSION = "synthetic-ndma-generator-1.0.0"
RANDOM_SEED = 20261213
START, END = "2024-01", "2026-12"
SOURCE_STATUS = "SYNTHETIC"
WARNING = "SYNTHETIC NDMA DEMONSTRATION DATA — ILLUSTRATIVE ONLY. NOT OFFICIAL NDMA BULLETINS OR OBSERVATIONS."
OUTPUT_PATH = PROCESSED_DATA_DIR / "synthetic_ndma_demo.parquet"
SOURCE_ID = "synthetic-ndma-demo-v1-source"
RAINFALL_UNIT = "mm/month (simulation input)"
INDEX_UNIT = "0-1 index (simulation output)"
PROVENANCE_NOTE = (
    "Synthetic simulation only; no official NDMA bulletin, GUID, title, publication date, "
    "source URL, classification, or observation was fabricated."
)

COUNTY_IDS = {
    "Turkana": "KE-43", "Marsabit": "KE-25", "Wajir": "KE-46",
    "Mandera": "KE-24", "Garissa": "KE-07", "Isiolo": "KE-09",
}
COUNTY_FACTOR = {"Turkana": .78, "Marsabit": .88, "Wajir": .84, "Mandera": .91, "Garissa": 1.0, "Isiolo": 1.08}
DRY_EPISODES = {"2024-01": "dry_start_2024", "2024-02": "dry_start_2024", "2025-01": "dry_start_2025", "2025-02": "dry_start_2025", "2026-07": "dry_spell_2026"}


def generate(*, generated_at: str | None = None) -> pd.DataFrame:
    months = pd.period_range(START, END, freq="M")
    rng = np.random.default_rng(RANDOM_SEED)
    timestamp = generated_at or datetime.now(timezone.utc).isoformat()
    rows: list[dict[str, Any]] = []
    for county_index, county in enumerate(COUNTIES):
        county_rng = np.random.default_rng(RANDOM_SEED + county_index * 101)
        for period in months:
            key = period.strftime("%Y-%m")
            seasonal = 0.65 + 0.35 * np.sin((period.month - 2) / 12 * 2 * np.pi)
            dry = key in DRY_EPISODES
            rainfall = max(0.0, float(55 * COUNTY_FACTOR[county] * seasonal * (0.35 if dry else 1.0) * county_rng.lognormal(0, .18)))
            vegetation = float(np.clip(0.25 + rainfall / 180 + county_rng.normal(0, .04), 0, 1))
            water = float(np.clip(0.35 + rainfall / 160 + county_rng.normal(0, .05), 0, 1))
            livelihood = float(np.clip(0.3 + vegetation * .45 + water * .25, 0, 1))
            pressure = float(np.clip(1 - livelihood + (0.15 if dry else 0), 0, 1))
            phase = "Alarm" if pressure >= .72 else "Alert" if pressure >= .52 else "Normal"
            missing = (period.month == 6 and county in {"Turkana", "Wajir"})
            rows.append({
                "synthetic_ndma_id": f"{DATASET_ID}:{COUNTY_IDS[county]}:{period}",
                "dataset_id": DATASET_ID, "generator_version": GENERATOR_VERSION,
                "generation_timestamp": timestamp, "random_seed": RANDOM_SEED,
                "county_id": COUNTY_IDS[county], "county_name": county,
                "year": period.year, "month": period.month,
                "reporting_period": str(period), "rainfall_status": None if missing else ("below_normal" if dry else "near_normal"),
                "simulated_rainfall_mm": None if missing else rainfall,
                "vegetation_condition_index": None if missing else vegetation,
                "water_availability_index": None if missing else water,
                "livelihood_condition_index": None if missing else livelihood,
                "food_security_pressure_index": None if missing else pressure,
                "drought_phase": None if missing else phase,
                "reporting_complete": not missing, "simulation_episode": DRY_EPISODES.get(key, "baseline"),
                "source_status": SOURCE_STATUS, "official_ndma_observation": False,
                "official_source_url": None, "archive_guid": None,
                "rainfall_unit": RAINFALL_UNIT, "vegetation_unit": INDEX_UNIT,
                "water_unit": INDEX_UNIT, "livelihood_unit": INDEX_UNIT,
                "food_security_pressure_unit": INDEX_UNIT,
                "provenance_note": PROVENANCE_NOTE,
            })
    return pd.DataFrame(rows)


def persist(frame: pd.DataFrame | None = None, *, conn=None, output_path: Path = OUTPUT_PATH) -> dict[str, Any]:
    frame = (frame if frame is not None else generate()).copy()
    expected = len(COUNTIES) * 36
    required = {"synthetic_ndma_id", "dataset_id", "county_id", "year", "month", "source_status", "official_ndma_observation", "provenance_note"}
    if len(frame) != expected or not required.issubset(frame.columns) or frame.duplicated(["county_id", "year", "month"]).any():
        raise ValueError("Synthetic NDMA must contain one unique row per county-month")
    if set(frame["source_status"]) != {SOURCE_STATUS} or frame["official_ndma_observation"].any() or frame["official_source_url"].notna().any() or frame["archive_guid"].notna().any():
        raise ValueError("Synthetic NDMA source classification is invalid")
    numeric = ["vegetation_condition_index", "water_availability_index", "livelihood_condition_index", "food_security_pressure_index"]
    if not np.isfinite(frame[numeric].dropna().to_numpy()).all():
        raise ValueError("Synthetic NDMA indicators must be finite")
    conn = conn or db.connect(); db.ensure_schema(conn)
    digest = hashlib.sha256(frame.to_csv(index=False).encode()).hexdigest()
    db.upsert_rows("dataset_source", [{"source_id": SOURCE_ID, "dataset_name": DATASET_ID, "organisation": "Project simulation (not an external source)", "access_url": "local://synthetic-ndma-generator", "license": "Internal prototype simulation", "accessed_at": datetime.now(timezone.utc), "sha256": digest, "row_count": len(frame), "open_status": SOURCE_STATUS}], conn=conn)
    records = frame.to_dict("records")
    # Pandas represents nullable values as float NaN; normalize them to SQL NULL
    # so intentional missingness is preserved and never mistaken for a value.
    for row in records:
        for key, value in list(row.items()):
            if pd.isna(value):
                row[key] = None
    db.upsert_rows("synthetic_ndma", records, conn=conn)
    output_path = Path(output_path); output_path.parent.mkdir(parents=True, exist_ok=True); frame.to_parquet(output_path, index=False)
    return {"rows_written": len(frame), "output_path": str(output_path), "source_id": SOURCE_ID, "warning": WARNING, "sha256": digest, "status": SOURCE_STATUS}


def run(*, conn=None, output_path: Path = OUTPUT_PATH) -> dict[str, Any]:
    return persist(generate(), conn=conn, output_path=output_path)


def export_csv(frame: pd.DataFrame) -> bytes:
    """Export rows with the demonstration warning carried in every row."""
    exported = frame.copy()
    exported.insert(0, "synthetic_warning", WARNING)
    return exported.to_csv(index=False).encode("utf-8")