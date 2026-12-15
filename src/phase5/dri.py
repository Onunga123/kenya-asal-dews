"""Reproducible county-level Drought Risk Index pipeline."""
from __future__ import annotations

import argparse
import json
import platform
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.phase3.common import PROJECT_ROOT, config_hash, load_json, sha256_file, utc_now_iso, write_json
from src.phase4.multihorizon import validate_manifest as validate_phase4_manifest

VERSION = "1.0.0"
CONFIG_PATH = PROJECT_ROOT / "config" / "phase5_dri.json"
COUNTY_CONFIG = PROJECT_ROOT / "config" / "phase3_analysis.json"
COUNTIES = {x["admin_id"]: x["county_name"] for x in load_json(COUNTY_CONFIG)["counties"]}


def load_config(path: Path | None = None) -> dict[str, Any]:
    cfg = load_json(path or CONFIG_PATH)
    if cfg.get("config_name") != "phase5_dri":
        raise ValueError("Not a phase5_dri configuration")
    weights = cfg["weights"]
    if set(weights) != {"hazard", "food_security", "vulnerability"}:
        raise ValueError("DRI weights must define all three components")
    if not np.isclose(sum(float(x) for x in weights.values()), 1.0) or any(float(x) < 0 for x in weights.values()):
        raise ValueError("DRI weights must be non-negative and sum to 1")
    return cfg


def _assert_hash(path: Path, expected: str, label: str) -> None:
    if not path.is_file():
        raise ValueError(f"Missing {label}: {path}")
    actual = sha256_file(path)
    if actual != expected:
        raise ValueError(f"{label} checksum mismatch: expected {expected}, got {actual}")


def _validate_counties(frame: pd.DataFrame, date_col: str, label: str, unique_date: bool = True) -> None:
    if set(frame["county_id"]) != set(COUNTIES):
        raise ValueError(f"{label} must contain exactly the six configured counties")
    if frame["county_name"].isna().any() or not frame["county_name"].eq(frame["county_id"].map(COUNTIES)).all():
        raise ValueError(f"{label} county identifiers and names disagree")
    if unique_date and frame.duplicated(["county_id", date_col]).any():
        raise ValueError(f"{label} contains duplicate county/date records")


def load_inputs(cfg: dict[str, Any]) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    p3 = PROJECT_ROOT / cfg["phase3_root"]
    p3_manifest_path = p3 / cfg["phase3_manifest"]
    p3_manifest = load_json(p3_manifest_path)
    p3_path = p3 / cfg["phase3_input"]
    entry = p3_manifest.get("files", {}).get("indices")
    if not entry:
        raise ValueError("Phase 3 manifest has no indices entry")
    _assert_hash(p3_path, entry["sha256"], "Phase 3 indices")
    history = pd.read_parquet(p3_path).sort_values(["county_id", "date"]).reset_index(drop=True)
    required = {"date", "county_id", "county_name", "spi_3m", "spi_6m", "ipc_like_phase", "vulnerability_index", "source_classification", "official_observation", "dataset_id"}
    missing = sorted(required - set(history.columns))
    if missing:
        raise ValueError(f"Phase 3 indices missing columns: {missing}")
    history["date"] = pd.to_datetime(history["date"])
    _validate_counties(history, "date", "Phase 3 indices")
    if len(history) != 3312 or not (history.source_classification == "SYNTHETIC").all() or history.official_observation.any():
        raise ValueError("Phase 3 row count or synthetic provenance contract failed")
    if not history.vulnerability_index.dropna().between(0, 1).all():
        raise ValueError("Phase 3 vulnerability_index is outside [0, 1]")

    p4 = PROJECT_ROOT / cfg["phase4_root"]
    p4_manifest_path = p4 / cfg["phase4_manifest"]
    p4_manifest = load_json(p4_manifest_path)
    validate_phase4_manifest(p4_manifest, p4)
    pred_path = p4 / cfg["phase4_prediction"]
    p4_entry = p4_manifest.get("outputs", {}).get("latest")
    if not p4_entry:
        raise ValueError("Phase 4 manifest has no latest prediction entry")
    _assert_hash(pred_path, p4_entry["sha256"], "Phase 4 latest predictions")
    predictions = pd.read_parquet(pred_path).sort_values(["horizon_months", "county_id"]).reset_index(drop=True)
    required_p4 = {"county_id", "county_name", "issue_month", "target_month", "horizon_months", "predicted_drought_probability", "model_id", "model_artifact_role", "training_cutoff", "dataset_id", "source_classification", "synthetic_provenance"}
    missing = sorted(required_p4 - set(predictions.columns))
    if missing:
        raise ValueError(f"Phase 4 predictions missing columns: {missing}")
    predictions["issue_month"] = pd.to_datetime(predictions["issue_month"])
    predictions["target_month"] = pd.to_datetime(predictions["target_month"])
    _validate_counties(predictions, "issue_month", "Phase 4 predictions", unique_date=False)
    if len(predictions) != 18 or set(predictions.horizon_months) != {1, 2, 3}:
        raise ValueError("Phase 4 latest predictions must contain six records for H1, H2 and H3")
    if predictions.duplicated(["county_id", "horizon_months"]).any():
        raise ValueError("Phase 4 latest predictions contain duplicate county/horizon records")
    if not predictions.predicted_drought_probability.between(0, 1).all():
        raise ValueError("Phase 4 probabilities must be in [0, 1]")
    if not (predictions.source_classification == "SYNTHETIC").all() or not predictions.synthetic_provenance.all():
        raise ValueError("Phase 4 synthetic provenance contract failed")
    for horizon, part in predictions.groupby("horizon_months"):
        if not (part.target_month == part.issue_month + pd.offsets.MonthBegin(int(horizon))).all():
            raise ValueError(f"H{horizon} issue/target alignment failed")
        if set(part.model_artifact_role) != {"development_refit"}:
            raise ValueError(f"H{horizon} must use development_refit predictions")
        model = p4_manifest["models"][str(int(horizon))]["development_refit"]
        if set(part.model_id) != {model["model_id"]}:
            raise ValueError(f"H{horizon} model ID does not match Phase 4 manifest")
    return history, predictions, {"phase3_manifest": p3_manifest, "phase4_manifest": p4_manifest, "phase3_manifest_sha256": sha256_file(p3_manifest_path), "phase4_manifest_sha256": sha256_file(p4_manifest_path), "phase3_input_sha256": sha256_file(p3_path), "phase4_prediction_sha256": sha256_file(pred_path)}


def spi_score(value: Any, minimum: float = -2.0, maximum: float = 0.0) -> float:
    """Map SPI deficit to 0-100 hazard; -2 or lower is 100 and >=0 is 0."""
    value = float(value)
    if not np.isfinite(value):
        raise ValueError("SPI must be finite")
    return float(np.clip((maximum - value) / (maximum - minimum), 0, 1) * 100)


def hazard_score(row: pd.Series, cfg: dict[str, Any]) -> tuple[float, str]:
    scores = [spi_score(row[col], cfg["hazard"]["spi_clip_min"], cfg["hazard"]["spi_clip_max"]) for col in cfg["hazard"]["historical_inputs"] if pd.notna(row[col])]
    if not scores:
        return np.nan, "unavailable_no_spi"
    return float(np.mean(scores)), "complete" if len(scores) == 2 else "partial_one_spi"


def food_score(value: Any, cfg: dict[str, Any]) -> tuple[float, str]:
    if pd.isna(value) or value not in cfg["food_security"]["mapping"]:
        return np.nan, "missing_or_invalid_phase"
    return float(cfg["food_security"]["mapping"][value]), "complete"


def vulnerability_score(value: Any) -> tuple[float, str]:
    if pd.isna(value) or not np.isfinite(float(value)) or not 0 <= float(value) <= 1:
        return np.nan, "missing_or_invalid_index"
    return float(value) * 100, "complete"


def calculate_dri(hazard: Any, food: Any, vulnerability: Any, weights: dict[str, float]) -> float:
    if any(pd.isna(x) for x in (hazard, food, vulnerability)):
        return np.nan
    return float(weights["hazard"] * hazard + weights["food_security"] * food + weights["vulnerability"] * vulnerability)


def classify_dri(value: Any, cfg: dict[str, Any]) -> str:
    if pd.isna(value):
        return "Unavailable"
    value = float(value)
    if not 0 <= value <= 100:
        raise ValueError("DRI must be in [0, 100]")
    t = cfg["classification"]["thresholds"]
    if value <= t["very_low_max"]: return "Very Low"
    if value <= t["low_max"]: return "Low"
    if value <= t["moderate_max"]: return "Moderate"
    if value <= t["high_max"]: return "High"
    return "Very High"


def build_historical(history: pd.DataFrame, cfg: dict[str, Any]) -> pd.DataFrame:
    records: list[dict[str, Any]] = []
    for _, row in history.iterrows():
        hazard, hq = hazard_score(row, cfg)
        food, fq = food_score(row.ipc_like_phase, cfg)
        vulnerability, vq = vulnerability_score(row.vulnerability_index)
        dri = calculate_dri(hazard, food, vulnerability, cfg["weights"])
        records.append({
            "county_id": row.county_id, "county_name": row.county_name,
            "date": row.date, "reference_month": row.date,
            "hazard_score": hazard, "food_security_score": food,
            "vulnerability_score": vulnerability, "dri": dri,
            "dri_risk_category": classify_dri(dri, cfg),
            "component_availability": "complete" if {hq, fq, vq} == {"complete"} else "partial_or_missing",
            "hazard_quality": hq, "food_security_quality": fq, "vulnerability_quality": vq,
            "record_type": "historical", "source_dataset_id": row.dataset_id,
            "source_variables": "spi_3m,spi_6m,ipc_like_phase,vulnerability_index",
            "assumption_flags": "none", "phase3_source_date": row.date,
            "source_classification": "SYNTHETIC", "synthetic_provenance": True,
            "official_ipc_observation": False,
        })
    return pd.DataFrame(records).sort_values(["county_id", "date"]).reset_index(drop=True)


def build_forward(history: pd.DataFrame, predictions: pd.DataFrame, cfg: dict[str, Any], provenance: dict[str, Any]) -> pd.DataFrame:
    issue = predictions.issue_month.max()
    latest = history[history.date == issue].set_index("county_id")
    if len(latest) != 6:
        raise ValueError("Forward persistence requires six issue-month observations")
    records: list[dict[str, Any]] = []
    for _, pred in predictions.iterrows():
        base = latest.loc[pred.county_id]
        food, fq = food_score(base.ipc_like_phase, cfg)
        vulnerability, vq = vulnerability_score(base.vulnerability_index)
        hazard = float(pred.predicted_drought_probability) * 100
        dri = calculate_dri(hazard, food, vulnerability, cfg["weights"])
        horizon = int(pred.horizon_months)
        lineage = {
            "prediction_path": cfg["phase4_root"] + "/" + cfg["phase4_prediction"],
            "phase4_manifest_sha256": provenance["phase4_manifest_sha256"],
            "model_artifact_sha256": provenance["phase4_manifest"]["models"][str(horizon)]["development_refit"]["sha256"],
        }
        records.append({
            "county_id": pred.county_id, "county_name": pred.county_name,
            "forecast_issue_month": pred.issue_month, "target_month": pred.target_month,
            "reference_month": pred.target_month, "horizon": f"H{horizon}",
            "horizon_months": horizon, "hazard_score": hazard,
            "food_security_score": food, "vulnerability_score": vulnerability,
            "dri": dri, "dri_risk_category": classify_dri(dri, cfg),
            "component_availability": "complete" if fq == vq == "complete" else "partial_or_missing",
            "hazard_quality": "phase4_probability", "food_security_quality": fq,
            "vulnerability_quality": vq, "record_type": "forecast",
            "phase4_drought_probability": float(pred.predicted_drought_probability),
            "phase4_threshold": float(pred.threshold),
            "phase4_model_id": pred.model_id, "phase4_model_artifact_role": pred.model_artifact_role,
            "phase4_training_cutoff": pred.training_cutoff, "phase4_dataset_id": pred.dataset_id,
            "phase4_prediction_generated_at_utc": pred.get("prediction_generated_at_utc"),
            "food_security_source": "phase3_ipc_like_phase_synthetic_persistence",
            "food_security_reference_date": issue,
            "vulnerability_source": "phase3_vulnerability_index_synthetic_persistence",
            "vulnerability_reference_date": issue,
            "assumption_flags": "food_security_persistence;vulnerability_persistence;hazard_is_probability_not_spi",
            "source_prediction_lineage": json.dumps(lineage, sort_keys=True),
            "source_classification": "SYNTHETIC", "synthetic_provenance": True,
            "official_ipc_observation": False,
        })
    return pd.DataFrame(records).sort_values(["horizon_months", "county_id"]).reset_index(drop=True)


def _write_frame(frame: pd.DataFrame, path: Path) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path, index=False)
    try:
        recorded_path = path.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        recorded_path = str(path)
    return {"path": recorded_path, "rows": len(frame), "sha256": sha256_file(path)}


def validate_outputs(historical: pd.DataFrame, forward: pd.DataFrame) -> dict[str, Any]:
    combined = pd.concat([historical, forward], ignore_index=True)
    checks = {
        "historical_six_counties": set(historical.county_id) == set(COUNTIES),
        "historical_unique_keys": not historical.duplicated(["county_id", "date"]).any(),
        "forecast_six_each_horizon": all(len(part) == 6 and set(part.county_id) == set(COUNTIES) for _, part in forward.groupby("horizon_months")),
        "forecast_horizons": set(forward.horizon_months) == {1, 2, 3},
        "forecast_unique_keys": not forward.duplicated(["county_id", "horizon_months"]).any(),
        "scores_in_range": bool(combined[["hazard_score", "food_security_score", "vulnerability_score", "dri"]].stack().dropna().between(0, 100).all()),
        "forecast_target_alignment": bool(all(row.target_month == row.forecast_issue_month + pd.offsets.MonthBegin(int(row.horizon_months)) for row in forward.itertuples())),
    }
    return {"status": "PASS" if all(checks.values()) else "FAIL", "checks": checks, "historical_rows": len(historical), "forecast_rows": len(forward), "historical_missing_dri": int(historical.dri.isna().sum())}


def run(output_root: Path | None = None, config_path: Path | None = None) -> dict[str, Any]:
    cfg = load_config(config_path)
    history, predictions, provenance = load_inputs(cfg)
    historical = build_historical(history, cfg)
    forward = build_forward(history, predictions, cfg, provenance)
    validation = validate_outputs(historical, forward)
    if validation["status"] != "PASS":
        raise ValueError(validation)
    root = Path(output_root or PROJECT_ROOT / cfg["output_root"]).resolve()
    outputs: dict[str, dict[str, Any]] = {}
    outputs["historical_dri"] = _write_frame(historical, root / "historical/historical_dri.parquet")
    component_cols = ["county_id", "county_name", "date", "hazard_score", "food_security_score", "vulnerability_score", "dri", "dri_risk_category", "component_availability", "hazard_quality", "food_security_quality", "vulnerability_quality"]
    outputs["historical_components"] = _write_frame(historical[component_cols], root / "historical/historical_components.parquet")
    outputs["latest_all_horizons"] = _write_frame(forward, root / "forecasts/latest_all_horizons_dri.parquet")
    for horizon in (1, 2, 3):
        outputs[f"h{horizon}"] = _write_frame(forward[forward.horizon_months == horizon], root / f"forecasts/h{horizon}_dri.parquet")
    outputs["county_summary"] = _write_frame(historical.groupby(["county_id", "county_name"], as_index=False).agg(records=("date", "size"), valid_dri_records=("dri", "count"), mean_dri=("dri", "mean"), max_dri=("dri", "max")), root / "summaries/historical_county_summary.parquet")
    outputs["monthly_summary"] = _write_frame(historical.groupby("date", as_index=False).agg(mean_dri=("dri", "mean"), counties_with_valid_dri=("dri", "count")), root / "summaries/historical_monthly_summary.parquet")
    outputs["forecast_summary"] = _write_frame(forward[["county_id", "county_name", "horizon", "target_month", "dri", "dri_risk_category", "phase4_drought_probability", "assumption_flags"]], root / "summaries/forecast_summary.parquet")
    quality = {"validation": validation, "historical_missingness": {c: int(historical[c].isna().sum()) for c in ["hazard_score", "food_security_score", "vulnerability_score", "dri"]}, "county_counts": {k: int(v) for k, v in historical.groupby("county_id").size().items()}, "forecast_counts": {str(k): int(v) for k, v in forward.groupby("horizon_months").size().items()}}
    write_json(root / "governance/quality_report.json", quality)
    write_json(root / "governance/component_dictionary.json", {"hazard_score": "Historical mean of SPI-3 and SPI-6 deficit scores; forward Phase 4 drought probability times 100.", "food_security_score": "Minimal=0, Stressed=50, Crisis=100 from synthetic ipc_like_phase; forward issue-date persistence.", "vulnerability_score": "vulnerability_index times 100; forward issue-date persistence.", "dri": "0.45*hazard_score + 0.30*food_security_score + 0.25*vulnerability_score."})
    write_json(root / "governance/provenance.json", {"phase3_manifest_sha256": provenance["phase3_manifest_sha256"], "phase4_manifest_sha256": provenance["phase4_manifest_sha256"], "phase3_input_sha256": provenance["phase3_input_sha256"], "phase4_prediction_sha256": provenance["phase4_prediction_sha256"], "assumptions": ["Food security is carried forward, not trained forecast.", "Vulnerability is carried forward, not trained forecast.", "Phase 4 probability is not an SPI forecast."]})
    manifest = {"manifest_version": "1.0.0", "phase5_version": VERSION, "config_hash": config_hash(cfg), "source": {k: v for k, v in provenance.items() if k.endswith("sha256")}, "weights": cfg["weights"], "classification": cfg["classification"], "outputs": outputs, "validation": validation, "quality_report": quality, "phase4_lineage": [{"horizon_months": int(h), "model_id": provenance["phase4_manifest"]["models"][str(int(h))]["development_refit"]["model_id"], "model_artifact_sha256": provenance["phase4_manifest"]["models"][str(int(h))]["development_refit"]["sha256"], "prediction_sha256": provenance["phase4_prediction_sha256"], "threshold": next(float(x["threshold"]) for x in provenance["phase4_manifest"]["horizons"] if int(x["horizon_months"]) == int(h)), "training_cutoff": provenance["phase4_manifest"]["models"][str(int(h))]["development_refit"]["training_cutoff"], "artifact_role": "development_refit"} for h in (1, 2, 3)], "source_classification": "SYNTHETIC", "synthetic_provenance": True, "limitations": cfg["provenance"]["warning"], "python": sys.version, "platform": platform.platform(), "created_at_utc": utc_now_iso()}
    write_json(root / "manifest.json", manifest)
    for name, entry in outputs.items():
        path = Path(entry["path"])
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        _assert_hash(path, entry["sha256"], f"Phase 5 output {name}")
        if len(pd.read_parquet(path)) != entry["rows"]:
            raise ValueError(f"Phase 5 output row count mismatch: {name}")
    return {"output_root": root, "manifest": manifest}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Phase 5 county-level DRI outputs")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--output-root", type=Path, default=None)
    args = parser.parse_args()
    result = run(args.output_root, args.config)
    validation = result["manifest"]["validation"]
    print(json.dumps({"status": validation["status"], "output_root": str(result["output_root"]), "historical_rows": validation["historical_rows"], "forecast_rows": validation["forecast_rows"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())