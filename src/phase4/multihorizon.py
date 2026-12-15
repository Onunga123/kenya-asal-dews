"""Backward-compatible one-, two- and three-month Phase 4 extension."""
from __future__ import annotations

import hashlib
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.phase3.common import PROJECT_ROOT, config_hash, load_json, write_json
from src.phase4.pipeline import COUNTIES, _metric_dict, select_threshold


def load_config(path: Path | None = None) -> dict[str, Any]:
    cfg = load_json(path or PROJECT_ROOT / "config/phase4_multihorizon.json")
    original = load_json(PROJECT_ROOT / "config/phase4_ml.json")
    cfg["predictor_policy"]["columns"] = original["predictor_policy"]["columns"]
    return cfg


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_features(cfg: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    root = PROJECT_ROOT / cfg["dataset_root"]
    feature_path, manifest_path = root / cfg["feature_file"], root / cfg["manifest_file"]
    manifest = load_json(manifest_path)
    if manifest["files"]["features"]["sha256"] != sha256_file(feature_path):
        raise ValueError("Phase 3 feature checksum does not match manifest")
    frame = pd.read_parquet(feature_path).sort_values(["county_id", "date"]).reset_index(drop=True)
    predictors = cfg["predictor_policy"]["columns"]
    required = set(predictors) | {"date", "county_id", "county_name", "drought_status"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"Required columns missing: {missing}")
    if set(frame.county_id) != set(COUNTIES) or len(frame) != 3312:
        raise ValueError("Phase 3 six-county/3,312-row contract failed")
    return frame, {"manifest": manifest, "feature_sha256": sha256_file(feature_path)}


def construct_target(frame: pd.DataFrame, horizon: int) -> pd.DataFrame:
    if horizon not in (1, 2, 3):
        raise ValueError("horizon must be 1, 2, or 3")
    result = frame.copy()
    result["horizon_months"] = horizon
    result["target_date"] = result.groupby("county_id")["date"].shift(-horizon)
    result["target_drought"] = result.groupby("county_id")["drought_status"].shift(-horizon).astype("boolean")
    expected = result["date"] + pd.offsets.MonthBegin(horizon)
    valid = result["target_date"].notna()
    if not result.loc[valid, "target_date"].reset_index(drop=True).equals(expected[valid].reset_index(drop=True)):
        raise ValueError(f"H{horizon} target alignment failed")
    return result


def split_target(frame: pd.DataFrame, cfg: dict[str, Any]) -> dict[str, pd.DataFrame]:
    labelled = frame[frame.target_drought.notna()].copy()
    s = cfg["splits"]
    masks = {
        "train": labelled.date <= pd.Timestamp(s["train_end"]),
        "validation": labelled.date.between(s["validation_start"], s["validation_end"]),
        "test": labelled.date >= pd.Timestamp(s["test_start"]),
    }
    result = {name: labelled.loc[mask].copy() for name, mask in masks.items()}
    if any(part.empty for part in result.values()) or any(set(part.county_id) != set(COUNTIES) for part in result.values()):
        raise ValueError("Each horizon split must contain all six counties")
    return result


def make_model(name: str, cfg: dict[str, Any]) -> Pipeline:
    params = dict(cfg["models"][name])
    if name == "logistic_regression":
        if "C" in params:
            params["alpha"] = 1.0 / params.pop("C")
        estimator = LogisticRegression(random_state=cfg["random_seed"], **params)
        steps = [("imputer", SimpleImputer(strategy="median", add_indicator=True)), ("scale", StandardScaler()), ("model", estimator)]
    elif name == "random_forest":
        estimator = RandomForestClassifier(random_state=cfg["random_seed"], **params)
        steps = [("imputer", SimpleImputer(strategy="median", add_indicator=True)), ("model", estimator)]
    elif name == "hist_gradient_boosting":
        estimator = HistGradientBoostingClassifier(random_state=cfg["random_seed"], **params)
        steps = [("imputer", SimpleImputer(strategy="median", add_indicator=True)), ("model", estimator)]
    else:
        raise ValueError(f"Unknown model: {name}")
    return Pipeline(steps)


def fit_majority(training: pd.DataFrame) -> float:
    labels = training.target_drought.astype(int)
    if labels.empty or not labels.isin([0, 1]).all():
        raise ValueError("Training target must be non-empty binary labels")
    return float(labels.mean())


def evaluate_baselines(frame: pd.DataFrame, train_prevalence: float) -> dict[str, dict[str, Any]]:
    majority = np.full(len(frame), train_prevalence)
    persistence = frame.drought_status.astype(float).to_numpy()
    y = frame.target_drought.astype(int)
    return {"majority_class": _metric_dict(y, majority, 0.5), "persistence": _metric_dict(y, persistence, 0.5)}


def _predict_rows(model: Pipeline, frame: pd.DataFrame, predictors: list[str], threshold: float, model_id: str, source: dict[str, Any], horizon: int, training_cutoff: str, artifact_role: str) -> pd.DataFrame:
    out = frame[["county_id", "county_name", "date"]].copy()
    out["issue_month"] = out.pop("date")
    out["target_month"] = out.issue_month + pd.offsets.MonthBegin(horizon)
    out["horizon_months"] = horizon
    out["predicted_drought_probability"] = model.predict_proba(frame[predictors])[:, 1]
    out["predicted_drought"] = out.predicted_drought_probability >= threshold
    out["threshold"] = threshold
    out["model_id"] = model_id
    out["model_artifact_role"] = artifact_role
    out["training_cutoff"] = training_cutoff
    out["dataset_id"] = source["manifest"]["dataset_id"]
    out["source_classification"] = "SYNTHETIC"
    out["synthetic_provenance"] = True
    return out


def validate_manifest(manifest: dict[str, Any], root: Path) -> None:
    """Validate recorded model/output lineage and checksums without writing."""
    required_roles = {"historical_selected", "development_refit"}
    models = manifest.get("models", {})
    expected_horizons = {str(entry["horizon_months"]) for entry in manifest.get("horizons", [])}
    if set(models) != expected_horizons:
        raise ValueError("Manifest model horizons are incomplete")
    for horizon, entries in models.items():
        if set(entries) != required_roles:
            raise ValueError(f"Manifest model roles incomplete for H{horizon}")
        for role, entry in entries.items():
            path = root / entry["path"]
            if not path.is_file() or sha256_file(path) != entry["sha256"]:
                raise ValueError(f"Manifest model artifact mismatch: H{horizon} {role}")
    for output_name, output in manifest.get("outputs", {}).items():
        path = root / output["path"]
        if not path.is_file() or sha256_file(path) != output["sha256"]:
            raise ValueError(f"Manifest output artifact mismatch: {output_name}")
        if output.get("rows") is not None:
            if path.suffix == ".parquet":
                actual = len(pd.read_parquet(path))
            elif path.suffix == ".json":
                payload = json.loads(path.read_text(encoding="utf-8"))
                actual = len(payload) if isinstance(payload, list) else None
            else:
                actual = None
            if actual != output["rows"]:
                raise ValueError(f"Manifest output row count mismatch: {output_name}")
    for lineage in manifest.get("lineage", []):
        model = models[str(lineage["horizon_months"])][lineage["model_role"]]
        output = manifest["outputs"][lineage["output"]]
        if lineage["model_artifact_sha256"] != model["sha256"] or lineage["output_sha256"] != output["sha256"]:
            raise ValueError("Manifest model-to-output lineage mismatch")


def run(output_root: Path | None = None, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or load_config()
    frame, source = load_features(cfg)
    out = Path(output_root or PROJECT_ROOT / cfg["output_root"])
    for folder in ("models", "predictions", "reports"):
        (out / folder).mkdir(parents=True, exist_ok=True)
    predictors = cfg["predictor_policy"]["columns"]
    metrics: list[dict[str, Any]] = []
    latest_rows: list[pd.DataFrame] = []
    historical_rows: list[pd.DataFrame] = []
    summaries: list[dict[str, Any]] = []
    for horizon in cfg["horizons_months"]:
        target = construct_target(frame, horizon)
        splits = split_target(target, cfg)
        prevalence = fit_majority(splits["train"])
        for split_name in ("validation", "test"):
            for model_name, probabilities in evaluate_baselines(splits[split_name], prevalence).items():
                metrics.append({"horizon_months": horizon, "model": model_name, "split": split_name, "scope": "pooled", **probabilities})
        fitted: dict[str, tuple[Pipeline, float]] = {}
        for model_name in cfg["models"]:
            model = make_model(model_name, cfg)
            model.fit(splits["train"][predictors], splits["train"].target_drought.astype(int))
            probability = model.predict_proba(splits["validation"][predictors])[:, 1]
            threshold = select_threshold(splits["validation"].target_drought.astype(int), probability, cfg)
            fitted[model_name] = (model, threshold)
            for split_name in ("validation", "test"):
                part = splits[split_name]
                metrics.append({"horizon_months": horizon, "model": model_name, "split": split_name, "scope": "pooled", **_metric_dict(part.target_drought.astype(int), model.predict_proba(part[predictors])[:, 1], threshold)})
        validation = [row for row in metrics if row["horizon_months"] == horizon and row["split"] == "validation" and row["model"] in cfg["models"]]
        selected = max(validation, key=lambda row: row["average_precision"])["model"]
        selected_model, threshold = fitted[selected]
        base_model_id = f"phase4-multihorizon-h{horizon}-{selected}-1.0.0"
        historical_model_id = f"{base_model_id}-historical"
        final_model_id = f"{base_model_id}-development-refit"
        joblib.dump(selected_model, out / "models" / f"horizon_{horizon}_model.joblib")
        development = pd.concat([splits["train"], splits["validation"]], ignore_index=True)
        final_model = make_model(selected, cfg)
        final_model.fit(development[predictors], development.target_drought.astype(int))
        joblib.dump(final_model, out / "models" / f"horizon_{horizon}_final_model.joblib")
        latest = target[target.date.eq(pd.Timestamp(cfg["splits"]["inference_issue_month"]))]
        latest_rows.append(_predict_rows(final_model, latest, predictors, threshold, final_model_id, source, horizon, cfg["splits"]["validation_end"], "development_refit"))
        historical_issue = target[(target.date >= pd.Timestamp(cfg["historical_oos"]["start_issue_month"])) & target.target_drought.notna()]
        historical_rows.append(_predict_rows(selected_model, historical_issue, predictors, threshold, historical_model_id, source, horizon, cfg["splits"]["train_end"], "historical_selected"))
        summaries.append({"horizon_months": horizon, "selected_model": selected, "threshold": threshold, "train_rows": len(splits["train"]), "validation_rows": len(splits["validation"]), "test_rows": len(splits["test"]), "historical_oos_rows": len(historical_issue), "terminal_unlabelled_rows": int(target.target_drought.isna().sum())})
    metrics_path = out / "reports" / "metrics.json"
    write_json(metrics_path, metrics)
    latest_frame = pd.concat(latest_rows, ignore_index=True)
    historical_frame = pd.concat(historical_rows, ignore_index=True)
    generated_at = datetime.now(timezone.utc).isoformat()
    latest_frame["prediction_generated_at_utc"] = generated_at
    historical_frame["prediction_generated_at_utc"] = generated_at
    latest_frame.to_parquet(out / "predictions" / "latest_all_horizons.parquet", index=False)
    historical_frame.to_parquet(out / "predictions" / "historical_oos.parquet", index=False)
    write_json(out / "reports" / "split_report.json", summaries)
    write_json(out / "reports" / "predictor_policy.json", cfg["predictor_policy"])
    model_entries = {
        str(h): {
            "historical_selected": {"path": f"models/horizon_{h}_model.joblib", "sha256": sha256_file(out / "models" / f"horizon_{h}_model.joblib"), "model_id": f"phase4-multihorizon-h{h}-{next(s['selected_model'] for s in summaries if s['horizon_months'] == h)}-1.0.0-historical", "training_cutoff": cfg["splits"]["train_end"]},
            "development_refit": {"path": f"models/horizon_{h}_final_model.joblib", "sha256": sha256_file(out / "models" / f"horizon_{h}_final_model.joblib"), "model_id": f"phase4-multihorizon-h{h}-{next(s['selected_model'] for s in summaries if s['horizon_months'] == h)}-1.0.0-development-refit", "training_cutoff": cfg["splits"]["validation_end"]},
        } for h in cfg["horizons_months"]
    }
    manifest = {"manifest_version": "1.1.0", "extension_version": "1.0.0", "config_hash": config_hash(cfg), "phase3_feature_sha256": source["feature_sha256"], "phase3_manifest_sha256": sha256_file(PROJECT_ROOT / cfg["dataset_root"] / cfg["manifest_file"]), "horizons": summaries, "models": model_entries, "outputs": {"latest": {"path": "predictions/latest_all_horizons.parquet", "sha256": sha256_file(out / "predictions/latest_all_horizons.parquet"), "rows": len(latest_frame)}, "historical_oos": {"path": "predictions/historical_oos.parquet", "sha256": sha256_file(out / "predictions/historical_oos.parquet"), "rows": len(historical_frame)}, "metrics": {"path": "reports/metrics.json", "sha256": sha256_file(metrics_path), "rows": len(metrics)}}, "row_counts": {"latest": len(latest_frame), "historical_oos": len(historical_frame)}, "lineage": [], "source_classification": "SYNTHETIC", "synthetic_provenance": True, "warning": cfg["provenance"]["warning"], "python": sys.version, "platform": platform.platform(), "created_at_utc": generated_at}
    manifest["lineage"] = [{"horizon_months": h, "output": output, "model_role": role, "model_artifact_sha256": model_entries[str(h)][role]["sha256"], "output_sha256": manifest["outputs"][output]["sha256"], "threshold": next(s["threshold"] for s in summaries if s["horizon_months"] == h), "training_cutoff": model_entries[str(h)][role]["training_cutoff"]} for h in cfg["horizons_months"] for output, role in (("historical_oos", "historical_selected"), ("latest", "development_refit"))]
    write_json(out / "manifest.json", manifest)
    write_json(out / "predictions/provenance.json", {"manifest": "data/processed/phase4_multihorizon/manifest.json", "phase3_feature_sha256": source["feature_sha256"], "synthetic_provenance": True, "horizons": cfg["horizons_months"], "lineage": manifest["lineage"]})
    validate_manifest(manifest, out)
    return {"output_root": out, "metrics": metrics, "latest": latest_frame, "historical_oos": historical_frame, "summaries": summaries}


if __name__ == "__main__":
    result = run()
    print(json.dumps({"output_root": str(result["output_root"]), "latest_predictions": len(result["latest"]), "historical_oos_predictions": len(result["historical_oos"])}, indent=2))