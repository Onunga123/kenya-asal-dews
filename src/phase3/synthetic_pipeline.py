"""Phase 3 deterministic synthetic generator and analytical processor."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.special import gammainc, ndtri
from scipy.stats import gamma

from src.phase3.common import PROJECT_ROOT, config_hash, load_analysis_config, load_json, sha256_file, write_json

GENERATOR_VERSION = "phase3-synthetic-generator-1.1.0"
ANALYSIS_VERSION = "phase3-analysis-1.1.0"
SYNTHETIC_CONFIG_PATH = PROJECT_ROOT / "config" / "phase3_synthetic.json"


def load_synthetic_config() -> dict[str, Any]:
    return load_json(SYNTHETIC_CONFIG_PATH)


def generate_panel(cfg: dict[str, Any] | None = None) -> pd.DataFrame:
    """Generate the complete six-county synthetic observation panel."""
    cfg = cfg or load_analysis_config()
    syn = load_synthetic_config()
    process = syn["process"]
    seed = int(syn["random_seed"])
    periods = pd.period_range(cfg["period"]["start"], cfg["period"]["end"], freq="M")
    shared_rng = np.random.default_rng(seed)
    rows: list[dict[str, Any]] = []
    for county_index, item in enumerate(cfg["counties"]):
        cid, county_name = item["admin_id"], item["county_name"]
        profile = syn["county_profiles"][cid]
        rng = np.random.default_rng(seed + (county_index + 1) * 1009)
        severity = 0.0
        deficit_memory = 0.0
        previous_status = False
        for period in periods:
            month = period.month
            shock = float(rng.normal(0, 0.15) + shared_rng.normal(0, 0.05))
            moisture = float(np.clip(0.9 * shock + rng.normal(0, 0.10), -1.5, 1.5))
            deficit_memory = float(process["deficit_memory"] * deficit_memory + max(0.0, -moisture))
            stress = deficit_memory + max(0.0, -moisture)
            severity = float(np.clip(
                severity * (1 - process["recovery_rate"] if moisture > 0 else 1 - process["onset_rate"] * 0.08)
                + process["onset_rate"] * stress + rng.normal(0, process["severity_noise_sd"]),
                0.0, process["severity_cap"],
            ))
            seasonal = profile["season_weights"][month - 1]
            climatology = profile["annual_rain_mm"] * seasonal
            rain = max(0.0, float(climatology * np.exp(shared_rng.normal(0, 0.10)) * (1 - 0.22 * severity) * rng.lognormal(0, 0.18)))
            anomaly = rain / max(climatology, 1e-9) - 1.0
            temperature = float(profile["temperature_base_c"] + profile["temperature_amplitude_c"] * np.sin((month - 1) / 12 * 2 * np.pi) + process["temperature_anomaly_per_moisture_sd"] * max(0, -moisture) + rng.normal(0, process["temperature_noise_sd"]))
            pet = max(0.0, (temperature - process["pet_temperature_offset_c"]) * process["pet_mm_per_degree"])
            water_distance = max(0.1, profile["water_distance_base_km"] * (1 + 0.10 * severity) + rng.normal(0, 0.3))
            water = float(np.clip(1 - water_distance / 15 + rain / 1000 - 0.08 * severity + rng.normal(0, process["water_observation_sd"]), 0, 1))
            vulnerability = float(np.clip(profile["vulnerability_base"] + profile["vulnerability_trend_per_year"] * (period.year - 1981), 0, 1))
            exposure = float(max(0, profile["exposure_base_index"] + profile["exposure_growth_per_year"] * (period.year - 1981) + rng.normal(0, 0.03)))
            drought = bool(severity >= process["phase_thresholds"][0])
            status = "Emergency" if severity >= process["phase_thresholds"][2] else "Alarm" if severity >= process["phase_thresholds"][1] else "Alert" if drought else "Normal"
            monitoring = float(np.clip(severity + rng.normal(0, process["monitoring_observation_sd"]), 0, process["severity_cap"]))
            ipc = "Crisis" if monitoring >= 3 else "Stressed" if monitoring >= 1.5 else "Minimal"
            rows.append({
                "date": period.to_timestamp(), "year": period.year, "month": month,
                "county_id": cid, "county_name": county_name, "rainfall_mm": rain,
                "rainfall_anomaly": anomaly, "rainfall_variability": abs(anomaly),
                "temperature_c": temperature, "potential_evapotranspiration_mm": pet,
                "water_distance_km": water_distance, "water_availability_index": water,
                "vulnerability_index": vulnerability, "exposure_index": exposure,
                "latent_drought_severity": severity, "drought_status": drought,
                "drought_class": status, "drought_onset": int(drought and not previous_status),
                "drought_recovery": int(previous_status and not drought),
                "monitoring_drought_index": monitoring,
                "monitoring_status": "Alarm" if monitoring >= 2 else "Alert" if monitoring >= 1 else "Normal",
                "ipc_like_phase": ipc, "source_classification": "SYNTHETIC",
                "official_observation": False, "dataset_id": syn["dataset_id"],
                "generator_version": GENERATOR_VERSION, "random_seed": seed,
            })
            previous_status = drought
    out = pd.DataFrame(rows).sort_values(["county_id", "date"]).reset_index(drop=True)
    out["drought_persistence"] = out.groupby("county_id")["drought_status"].transform(lambda x: x.astype(int).groupby((x != x.shift()).cumsum()).cumcount() + 1)
    out.loc[~out["drought_status"], "drought_persistence"] = 0
    return out


def _spi(values: pd.Series, calibration: pd.Series, minimum: int) -> pd.Series:
    valid = calibration[np.isfinite(calibration) & (calibration >= 0)]
    result = pd.Series(np.nan, index=values.index, dtype=float)
    if len(valid) < minimum or valid[valid > 0].nunique() < 2:
        return result
    zero_probability = float((valid == 0).mean())
    positive = valid[valid > 0]
    shape, _, scale = gamma.fit(positive.to_numpy(), floc=0)
    clean = values.clip(lower=0).to_numpy(dtype=float)
    cdf = zero_probability + (1 - zero_probability) * gammainc(shape, clean / scale)
    return pd.Series(ndtri(np.clip(cdf, 1e-6, 1 - 1e-6)), index=values.index)


def compute_indices(panel: pd.DataFrame, cfg: dict[str, Any] | None = None) -> pd.DataFrame:
    cfg = cfg or load_analysis_config()
    out = panel.sort_values(["county_id", "date"]).copy()
    grouped = out.groupby("county_id", sort=False)
    out["rainfall_deficit_mm"] = grouped["rainfall_mm"].transform(lambda x: x.rolling(12, min_periods=1).mean()) - out["rainfall_mm"]
    out["cumulative_rainfall_deficit_mm"] = grouped["rainfall_deficit_mm"].transform(lambda x: x.clip(lower=0).rolling(12, min_periods=1).sum())
    for window in cfg["spi"]["scales_months"]:
        rain_col, spi_col = f"rainfall_{window}m", f"spi_{window}m"
        out[rain_col] = grouped["rainfall_mm"].transform(lambda x, w=window: x.rolling(w, min_periods=w).sum())
        out[spi_col] = np.nan
        for _, county in out.groupby("county_id", sort=False):
            for _, month_group in county.groupby("month", sort=False):
                calibration = month_group.loc[month_group["date"].between("1981-01-01", "2020-12-31"), rain_col]
                out.loc[month_group.index, spi_col] = _spi(month_group[rain_col], calibration, cfg["spi"]["min_valid_per_fit"])
    out["water_stress_index"] = 1 - out["water_availability_index"]
    out["rainfall_pet_balance_mm"] = out["rainfall_mm"] - out["potential_evapotranspiration_mm"]
    return out


def build_features(indices: pd.DataFrame, cfg: dict[str, Any] | None = None) -> pd.DataFrame:
    cfg = cfg or load_analysis_config()
    out = indices.sort_values(["county_id", "date"]).copy()
    grouped = out.groupby("county_id", sort=False)
    for col in ["rainfall_anomaly", "temperature_c", "water_availability_index", "latent_drought_severity", "drought_persistence", "spi_1m", "spi_3m", "spi_6m"]:
        for lag in cfg["features"]["lags_months"]:
            out[f"{col}_lag{lag}"] = grouped[col].shift(lag)
    for window in cfg["features"]["rolling_windows_months"]:
        out[f"severity_roll{window}m"] = grouped["latent_drought_severity"].transform(lambda x, w=window: x.shift(1).rolling(w, min_periods=w).mean())
        out[f"rainfall_anomaly_roll{window}m"] = grouped["rainfall_anomaly"].transform(lambda x, w=window: x.shift(1).rolling(w, min_periods=w).mean())
    out["month_sin"] = np.sin(2 * np.pi * out["month"] / 12)
    out["month_cos"] = np.cos(2 * np.pi * out["month"] / 12)
    out["season_long_rains"] = out["month"].isin([3, 4, 5]).astype(int)
    out["season_short_rains"] = out["month"].isin([10, 11, 12]).astype(int)
    out["target_drought_next_month"] = grouped["drought_status"].shift(-1).astype("boolean")
    out["target_date"] = grouped["date"].shift(-1)
    return out


def validate(panel: pd.DataFrame, features: pd.DataFrame, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or load_analysis_config()
    expected = {x["admin_id"] for x in cfg["counties"]}
    counts = panel.groupby("county_id").size().to_dict()
    target_rows = features["target_date"].notna()
    checks = {
        "six_counties": set(counts) == expected,
        "rows": len(panel) == cfg["expected_panel_rows"],
        "months_per_county": all(v == cfg["expected_months_per_county"] for v in counts.values()),
        "unique_keys": not panel.duplicated(["county_id", "date"]).any(),
        "date_range": panel["date"].min() == pd.Timestamp("1981-01-01") and panel["date"].max() == pd.Timestamp("2026-12-01"),
        "finite_rainfall": bool(np.isfinite(panel["rainfall_mm"]).all()) and bool((panel["rainfall_mm"] >= 0).all()),
        "source_is_synthetic": set(panel["source_classification"]) == {"SYNTHETIC"} and not panel["official_observation"].any(),
        "drought_presence": bool(panel.groupby("county_id")["drought_status"].sum().min() > 0),
        "episodes_have_transitions": bool(panel["drought_onset"].sum() > 0 and panel["drought_recovery"].sum() > 0),
        "target_alignment": bool((features.loc[target_rows, "target_date"].to_numpy() == features.groupby("county_id")["date"].shift(-1).loc[target_rows].to_numpy()).all()),
    }
    return {"status": "PASS" if all(checks.values()) else "FAIL", "checks": checks, "county_rows": counts, "missing_values": {k: int(v) for k, v in panel.isna().sum().items() if v}}


def run(output_root: Path | None = None, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or load_analysis_config()
    syn = load_synthetic_config()
    root = Path(output_root or PROJECT_ROOT / cfg["paths"]["derived_root"]) / "synthetic_v1"
    root.mkdir(parents=True, exist_ok=True)
    panel = generate_panel(cfg)
    indices = compute_indices(panel, cfg)
    features = build_features(indices, cfg)
    validation = validate(panel, features, cfg)
    if validation["status"] != "PASS":
        raise ValueError(validation)
    frames = {
        "panel": panel, "indices": indices, "features": features,
        "county_summary": indices.groupby(["county_id", "county_name"], as_index=False).agg(records=("date", "size"), drought_rate=("drought_status", "mean"), mean_spi_3m=("spi_3m", "mean"), mean_water=("water_availability_index", "mean")),
        "monthly_summary": indices.groupby("month", as_index=False).agg(mean_rainfall_mm=("rainfall_mm", "mean"), drought_rate=("drought_status", "mean")),
        "national_summary": indices.groupby("year", as_index=False).agg(mean_rainfall_mm=("rainfall_mm", "mean"), drought_rate=("drought_status", "mean"), mean_spi_3m=("spi_3m", "mean")),
        "episodes": indices.loc[indices["drought_status"]].groupby(["county_id", "drought_class"], as_index=False).agg(months=("date", "size"), first_month=("date", "min"), last_month=("date", "max")),
        "quality_summary": pd.DataFrame([{"metric": "rows", "value": len(panel)}, {"metric": "missing_values", "value": int(panel.isna().sum().sum())}, {"metric": "duplicate_keys", "value": int(panel.duplicated(["county_id", "date"]).sum())}]),
    }
    files: dict[str, Any] = {}
    for name, frame in frames.items():
        path = root / f"{name}.parquet"
        frame.to_parquet(path, index=False)
        files[name] = {"path": path.relative_to(PROJECT_ROOT).as_posix(), "rows": len(frame), "sha256": sha256_file(path)}
    manifest = {"manifest_version": "1.1.0", "dataset_id": syn["dataset_id"], "generator_version": GENERATOR_VERSION, "analysis_version": ANALYSIS_VERSION, "analysis_config_hash": config_hash(cfg), "synthetic_config_hash": config_hash(syn), "seed": int(syn["random_seed"]), "source_classification": "SYNTHETIC", "calibration_period": "1981-01 through 2020-12", "files": files, "validation": validation, "limitations": ["Synthetic observations are not official historical records.", "Synthetic model performance must not be interpreted as real-world forecast accuracy."]}
    write_json(root / "manifest.json", manifest)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-root", default=None)
    args = parser.parse_args()
    result = run(Path(args.output_root) if args.output_root else None)
    print(json.dumps({"status": result["validation"]["status"], "files": result["files"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
