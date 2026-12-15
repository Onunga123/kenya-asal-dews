"""Validated Phase 4 training, evaluation and inference workflow."""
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
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, average_precision_score, balanced_accuracy_score,
                             brier_score_loss, confusion_matrix, f1_score, log_loss,
                             matthews_corrcoef, precision_score, recall_score, roc_auc_score)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.phase3.common import PROJECT_ROOT, config_hash, load_json, write_json

COUNTIES = {"KE-43": "Turkana", "KE-25": "Marsabit", "KE-24": "Mandera", "KE-46": "Wajir", "KE-07": "Garissa", "KE-09": "Isiolo"}
PHASE3_VERSION_DISCREPANCY = {
    "status": "documented",
    "config_declared": {"generator": "phase3-synthetic-generator-1.0.0", "analysis": "phase3-analysis-1.0.0"},
    "manifest_and_code": {"generator": "phase3-synthetic-generator-1.1.0", "analysis": "phase3-analysis-1.1.0"},
    "impact": "No source bytes were changed; the manifest and committed implementation are treated as authoritative.",
}


def load_config(path: Path | None = None) -> dict[str, Any]:
    return load_json(path or PROJECT_ROOT / "config/phase4_ml.json")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _phase3_source(cfg: dict[str, Any]) -> tuple[Path, Path]:
    root = PROJECT_ROOT / cfg["dataset_root"]
    return root / cfg["feature_file"], root / cfg["manifest_file"]


def ingest(cfg: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load and fail-fast validate the authoritative Phase 3 feature artifact."""
    root = PROJECT_ROOT / cfg["dataset_root"]
    feature_path, manifest_path = root / cfg["feature_file"], root / cfg["manifest_file"]
    if not feature_path.is_file() or not manifest_path.is_file():
        raise FileNotFoundError(f"Missing Phase 3 source: {feature_path} or {manifest_path}")
    manifest = load_json(manifest_path)
    entry = manifest.get("files", {}).get("features", {})
    if entry.get("path") != feature_path.relative_to(PROJECT_ROOT).as_posix() or entry.get("sha256") != sha256_file(feature_path):
        raise ValueError("Phase 3 feature checksum/path does not match manifest")
    for filename, key in (("phase3_analysis.json", "analysis_config_hash"), ("phase3_synthetic.json", "synthetic_config_hash")):
        if manifest.get(key) != config_hash(load_json(PROJECT_ROOT / "config" / filename)):
            raise ValueError(f"Phase 3 configuration hash mismatch: {filename}")
    df = pd.read_parquet(feature_path)
    predictors = cfg["predictor_policy"]["columns"]
    required = set(predictors) | {"date", "county_id", "county_name", cfg["target"], cfg["target_date"]}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"Required Phase 4 columns missing: {missing}")
    if set(df["county_id"]) != set(COUNTIES):
        raise ValueError("Required six-county set is not present")
    if df.duplicated(["county_id", "date"]).any():
        raise ValueError("Duplicate county-month records detected")
    ordered = df.sort_values(["county_id", "date"]).reset_index(drop=True)
    if len(ordered) != 3312 or ordered.date.min() != pd.Timestamp("1981-01-01") or ordered.date.max() != pd.Timestamp("2026-12-01"):
        raise ValueError("Phase 3 3,312-row/date-range contract failed")
    for _, group in ordered.groupby("county_id"):
        expected = pd.date_range(group.date.min(), group.date.max(), freq="MS")
        if not group.date.reset_index(drop=True).equals(pd.Series(expected)):
            raise ValueError("Monthly continuity failed")
    next_date = ordered.groupby("county_id")["date"].shift(-1)
    if not (ordered[cfg["target_date"]].eq(next_date) | ordered[cfg["target_date"]].isna()).all():
        raise ValueError("One-month target alignment failed")
    quality = {
        "rows": len(ordered),
        "labelled_rows": int(ordered[cfg["target"]].notna().sum()),
        "terminal_unlabelled_rows": int(ordered[cfg["target_date"]].isna().sum()),
        "spi_out_of_range_counts": {c: int((ordered[c].abs() > 4).sum()) for c in ("spi_1m", "spi_3m", "spi_6m")},
        "missingness_by_predictor": {c: int(ordered[c].isna().sum()) for c in predictors},
        "county_counts": ordered.groupby("county_id").size().astype(int).to_dict(),
    }
    return ordered, {"manifest": manifest, "feature_sha256": sha256_file(feature_path), "quality": quality}


def split_data(df: pd.DataFrame, cfg: dict[str, Any]) -> dict[str, pd.DataFrame]:
    """Create labelled chronological splits; terminal rows remain available in df for inference."""
    labelled = df[df[cfg["target"]].notna()].copy()
    s = cfg["splits"]
    masks = {"train": labelled.date <= pd.Timestamp(s["train_end"]),
             "validation": labelled.date.between(s["validation_start"], s["validation_end"]),
             "test": labelled.date.between(s["test_start"], s["test_end"])}
    result = {name: labelled.loc[mask].copy() for name, mask in masks.items()}
    if any(frame.empty for frame in result.values()) or any(set(frame.county_id) != set(COUNTIES) for frame in result.values()):
        raise ValueError("Each chronological split must contain all six counties")
    return result


def make_model(name: str, cfg: dict[str, Any]) -> Pipeline:
    params = dict(cfg["models"][name])
    if name == "logistic_regression":
        # scikit-learn 1.10 deprecates C in favor of alpha; preserve the
        # configured regularization exactly as alpha = 1 / C.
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


def _metric_dict(y: pd.Series, probability: np.ndarray, threshold: float) -> dict[str, Any]:
    y_array = np.asarray(y, dtype=int)
    prediction = (probability >= threshold).astype(int)
    matrix = confusion_matrix(y_array, prediction, labels=[0, 1])
    tn, fp, fn, tp = matrix.ravel()
    both_classes = len(np.unique(y_array)) == 2
    return {
        "n": int(len(y_array)), "positive": int(y_array.sum()), "threshold": float(threshold),
        "accuracy": float(accuracy_score(y_array, prediction)), "precision": float(precision_score(y_array, prediction, zero_division=0)),
        "recall": float(recall_score(y_array, prediction, zero_division=0)), "specificity": float(tn / (tn + fp)) if tn + fp else None,
        "f1": float(f1_score(y_array, prediction, zero_division=0)), "balanced_accuracy": float(balanced_accuracy_score(y_array, prediction)) if both_classes else None,
        "mcc": float(matthews_corrcoef(y_array, prediction)) if both_classes else None, "roc_auc": float(roc_auc_score(y_array, probability)) if both_classes else None,
        "average_precision": float(average_precision_score(y_array, probability)), "brier": float(brier_score_loss(y_array, probability)),
        "log_loss": float(log_loss(y_array, np.column_stack([1 - probability, probability]), labels=[0, 1])),
        "confusion_matrix": [[int(tn), int(fp)], [int(fn), int(tp)]],
    }


def _fit_majority_prevalence(training: pd.DataFrame, target: str) -> float:
    """Fit the majority baseline once using training labels only."""
    if training.empty or target not in training:
        raise ValueError("Majority baseline requires a non-empty training partition")
    labels = training[target]
    if labels.isna().any() or not labels.isin([0, 1]).all():
        raise ValueError("Majority baseline training labels must be non-null binary values")
    return float(labels.mean())


def _baseline_probability(frame: pd.DataFrame, name: str, target: str, majority_prevalence: float | None = None) -> np.ndarray:
    """Return baseline probabilities without using evaluation labels."""
    if name == "majority_class":
        if majority_prevalence is None or not 0 <= majority_prevalence <= 1:
            raise ValueError("Majority baseline requires a valid training-derived prevalence")
        return np.full(len(frame), majority_prevalence)
    if name == "persistence":
        # Phase 3 drought_status at t is available by the prediction cutoff and
        # is the closest operational persistence comparator for target t+1.
        return frame["drought_status"].astype(float).to_numpy()
    raise ValueError(f"Unknown baseline: {name}")


def select_threshold(y: pd.Series, probability: np.ndarray, cfg: dict[str, Any]) -> float:
    selection = cfg["selection"]
    grid = np.arange(selection["threshold_grid_start"], selection["threshold_grid_stop"], selection["threshold_grid_step"])
    return float(max(grid, key=lambda threshold: f1_score(y, probability >= threshold, zero_division=0)))


def _write_reports(out: Path, df: pd.DataFrame, splits: dict[str, pd.DataFrame], cfg: dict[str, Any], source: dict[str, Any]) -> None:
    reports = out / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    cols = cfg["predictor_policy"]["columns"]
    pd.DataFrame([{"feature": c, "missing_total": int(df[c].isna().sum()), "missing_fraction": float(df[c].isna().mean()), "policy": "allowlisted; median fitted on training only"} for c in cols]).to_csv(reports / "feature_missingness.csv", index=False)
    split_rows = []
    for split, frame in splits.items():
        split_rows.append({"split": split, "rows": len(frame), "min_date": str(frame.date.min().date()), "max_date": str(frame.date.max().date()), "counties": sorted(frame.county_id.unique()), "positive": int(frame[cfg["target"]].sum())})
    write_json(reports / "split_report.json", split_rows)
    write_json(reports / "ingestion_quality.json", source["quality"])
    write_json(reports / "predictor_policy.json", cfg["predictor_policy"])
    pd.DataFrame([{"county_id": c, "county_name": COUNTIES[c], "labelled_rows": int((df.county_id == c).sum()), "positive_rows": int(df.loc[df.county_id == c, cfg["target"]].fillna(False).sum())} for c in COUNTIES]).to_csv(reports / "class_distribution.csv", index=False)


def run(output_root: Path | None = None, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or load_config()
    df, source = ingest(cfg)
    splits = split_data(df, cfg)
    cols = cfg["predictor_policy"]["columns"]
    out = Path(output_root or PROJECT_ROOT / cfg["output_root"])
    out.mkdir(parents=True, exist_ok=True)
    (out / "models").mkdir(exist_ok=True)
    (out / "predictions").mkdir(exist_ok=True)
    _write_reports(out, df, splits, cfg, source)
    metric_rows: list[dict[str, Any]] = []
    fitted: dict[str, Pipeline] = {}
    majority_prevalence = _fit_majority_prevalence(splits["train"], cfg["target"])
    thresholds: dict[str, float] = {}
    for name in ("majority_class", "persistence"):
        threshold = 0.5
        thresholds[name] = threshold
        for split_name in ("validation", "test"):
            frame = splits[split_name]
            probability = _baseline_probability(frame, name, cfg["target"], majority_prevalence)
            metric_rows.append({"model": name, "split": split_name, "scope": "pooled", **_metric_dict(frame[cfg["target"]], probability, threshold)})
            for county_id, group in frame.groupby("county_id"):
                group_probability = _baseline_probability(group, name, cfg["target"], majority_prevalence)
                metric_rows.append({"model": name, "split": split_name, "scope": "county", "county_id": county_id, "county_name": COUNTIES[county_id], **_metric_dict(group[cfg["target"]], group_probability, threshold)})
    for name in cfg["models"]:
        model = make_model(name, cfg)
        model.fit(splits["train"][cols], splits["train"][cfg["target"]].astype(int))
        fitted[name] = model
        validation_probability = model.predict_proba(splits["validation"][cols])[:, 1]
        threshold = select_threshold(splits["validation"][cfg["target"]].astype(int), validation_probability, cfg)
        thresholds[name] = threshold
        for split_name in ("validation", "test"):
            frame = splits[split_name]
            metric_rows.append({"model": name, "split": split_name, "scope": "pooled", **_metric_dict(frame[cfg["target"]], model.predict_proba(frame[cols])[:, 1], threshold)})
            for county_id, group in frame.groupby("county_id"):
                metric_rows.append({"model": name, "split": split_name, "scope": "county", "county_id": county_id, "county_name": COUNTIES[county_id], **_metric_dict(group[cfg["target"]], model.predict_proba(group[cols])[:, 1], threshold)})
    metrics = pd.DataFrame(metric_rows)
    metrics.to_json(out / "reports/metrics.json", orient="records", indent=2)
    validation = metrics[(metrics.split == "validation") & (metrics.scope == "pooled")]
    selected = str(validation.sort_values("average_precision", ascending=False).iloc[0].model)
    threshold = thresholds[selected]
    if selected in fitted:
        development = pd.concat([splits["train"], splits["validation"]], ignore_index=True)
        final_model = make_model(selected, cfg)
        final_model.fit(development[cols], development[cfg["target"]].astype(int))
    else:
        final_model = None
    joblib.dump(final_model, out / "models/final_model.joblib")
    test = splits["test"]
    if final_model is not None:
        importance = permutation_importance(final_model, test[cols], test[cfg["target"]].astype(int), n_repeats=5, random_state=cfg["random_seed"], scoring="average_precision")
        pd.DataFrame({"feature": cols, "importance_mean": importance.importances_mean, "importance_std": importance.importances_std}).sort_values("importance_mean", ascending=False).to_csv(out / "reports/permutation_importance.csv", index=False)
    latest = df[df.date.eq(pd.Timestamp(cfg["splits"]["inference_reference_date"]))].copy()
    if final_model is None:
        raise ValueError("A supervised model must be selected; baseline-only selection cannot produce a persisted ML artifact")
    latest["predicted_drought_probability"] = final_model.predict_proba(latest[cols])[:, 1]
    latest["predicted_drought"] = latest.predicted_drought_probability >= threshold
    latest["forecast_month"] = latest.date + pd.offsets.MonthBegin(1)
    latest["threshold"] = threshold
    latest["model_id"] = "phase4-" + selected
    latest["dataset_id"] = source["manifest"]["dataset_id"]
    latest["synthetic_provenance"] = True
    prediction_columns = ["county_id", "county_name", "date", "forecast_month", "predicted_drought_probability", "predicted_drought", "threshold", "model_id", "dataset_id", "synthetic_provenance"]
    predictions = latest[prediction_columns]
    predictions.to_parquet(out / "predictions/latest_predictions.parquet", index=False)
    generated_at = datetime.now(timezone.utc).isoformat()
    metadata = {"phase4_version": "1.0.0", "model": selected, "threshold": threshold, "predictor_policy_version": cfg["predictor_policy"]["version"], "predictors": cols, "source": source, "source_manifest_sha256": sha256_file(_phase3_source(cfg)[1]), "phase4_config_hash": config_hash(cfg), "phase3_version_discrepancy": PHASE3_VERSION_DISCREPANCY, "model_artifact_sha256": sha256_file(out / "models/final_model.joblib"), "training_period": {"train": [cfg["splits"]["train_end"]], "development": [cfg["splits"]["train_end"], cfg["splits"]["validation_end"]], "test": [cfg["splits"]["test_start"], cfg["splits"]["test_end"]]}, "python": sys.version, "platform": platform.platform(), "created_at_utc": generated_at, "synthetic_data_warning": "Metrics and predictions are synthetic-data demonstrations, not real-world validated forecasts."}
    predictions["prediction_generated_at_utc"] = generated_at
    predictions["training_period"] = f"1981-01 through {cfg['splits']['validation_end']}"
    predictions.to_parquet(out / "predictions/latest_predictions.parquet", index=False)
    write_json(out / "predictions/provenance.json", {"model_manifest": "data/processed/phase4/manifest.json", "model_artifact_sha256": metadata["model_artifact_sha256"], "dataset_id": source["manifest"]["dataset_id"], "dataset_feature_sha256": source["feature_sha256"], "forecast_month": str(predictions["forecast_month"].iloc[0].date()), "synthetic_provenance": True})
    write_json(out / "manifest.json", metadata)
    return {"output_root": out, "model": selected, "metrics": metrics, "predictions": predictions}


if __name__ == "__main__":
    result = run()
    print(json.dumps({"output_root": str(result["output_root"]), "model": result["model"], "predictions": len(result["predictions"])}, indent=2))