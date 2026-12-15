from __future__ import annotations

import json
from pathlib import Path

import pytest
import pandas as pd

from src.phase4.pipeline import COUNTIES, _baseline_probability, _fit_majority_prevalence, ingest, load_config, split_data


def test_authoritative_ingestion_and_splits():
    cfg = load_config()
    frame, source = ingest(cfg)
    assert len(frame) == 3312
    assert set(frame.county_id) == set(COUNTIES)
    assert source["quality"]["labelled_rows"] == 3306
    assert source["quality"]["terminal_unlabelled_rows"] == 6
    splits = split_data(frame, cfg)
    assert {name: len(value) for name, value in splits.items()} == {"train": 2520, "validation": 360, "test": 426}
    assert max(splits["train"].date) < min(splits["validation"].date) < min(splits["test"].date)
    assert all(set(part.county_id) == set(COUNTIES) for part in splits.values())


def test_predictor_policy_excludes_target_and_outcomes():
    cfg = load_config()
    predictors = set(cfg["predictor_policy"]["columns"])
    forbidden = {cfg["target"], cfg["target_date"], "drought_status", "drought_class", "monitoring_status", "ipc_like_phase", "official_observation"}
    assert not predictors & forbidden


def test_checksum_mismatch_is_rejected():
    cfg = load_config()
    root = Path(cfg["dataset_root"])
    manifest_path = root / cfg["manifest_file"]
    original = manifest_path.read_bytes()
    manifest = json.loads(original)
    manifest["files"]["features"]["sha256"] = "0" * 64
    try:
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with pytest.raises(ValueError, match="checksum/path"):
            ingest(cfg)
    finally:
        manifest_path.write_bytes(original)


def test_terminal_rows_remain_inference_only():
    frame, _ = ingest(load_config())
    terminal = frame[frame.target_date.isna()]
    assert len(terminal) == 6
    assert set(terminal.county_id) == set(COUNTIES)
    assert terminal.date.dt.month.eq(12).all()

def test_majority_baseline_is_independent_of_evaluation_labels():
    training = pd.DataFrame({"target": [1, 1, 0, 1]})
    evaluation = pd.DataFrame({"target": [1, 0, 1], "drought_status": [1, 0, 1]})
    prevalence = _fit_majority_prevalence(training, "target")
    original = _baseline_probability(evaluation, "majority_class", "target", prevalence)
    changed = evaluation.assign(target=[0, 0, 0])
    changed_predictions = _baseline_probability(changed, "majority_class", "target", prevalence) >= 0.5
    assert prevalence == 0.75
    assert (original == 0.75).all()
    assert (changed_predictions == (original >= 0.5)).all()
