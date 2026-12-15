from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from src.phase4.multihorizon import construct_target, fit_majority, load_config, load_features, sha256_file, split_target, validate_manifest
from src.phase4.pipeline import COUNTIES


@pytest.fixture(scope="module")
def source():
    return load_features(load_config())[0]


@pytest.mark.parametrize("horizon", [1, 2, 3])
def test_target_alignment_and_terminal_rows(source, horizon):
    target = construct_target(source, horizon)
    labelled = target[target.target_drought.notna()]
    assert (labelled.target_date == labelled.date + pd.offsets.MonthBegin(horizon)).all()
    assert target.target_drought.isna().sum() == 6 * horizon
    assert set(target[target.target_drought.isna()].county_id) == set(COUNTIES)


def test_splits_cover_all_counties_and_majority_is_training_only(source):
    cfg = load_config()
    splits = split_target(construct_target(source, 2), cfg)
    assert {k: len(v) for k, v in splits.items()} == {"train": 2520, "validation": 360, "test": 420}
    assert all(set(part.county_id) == set(COUNTIES) for part in splits.values())
    prevalence = fit_majority(splits["train"])
    assert prevalence == float(splits["train"].target_drought.mean())
    assert prevalence == fit_majority(splits["train"])


def test_predictors_are_original_allowlist_and_source_is_unchanged(source):
    cfg = load_config()
    assert cfg["predictor_policy"]["source"] == "config/phase4_ml.json"
    assert "target_drought_next_month" not in cfg["predictor_policy"]["columns"]
    assert hashlib.sha256(Path("data/processed/phase3/synthetic_v1/features.parquet").read_bytes()).hexdigest() == "165be1244c7c18d93beca6d14c62b5d5d8cf82a660f4846f5f982ed3a9741aaf"


@pytest.fixture(scope="module")
def generated_manifest():
    root = Path("data/processed/phase4_multihorizon")
    return root, json.loads((root / "manifest.json").read_text(encoding="utf-8"))


def test_manifest_covers_all_model_roles_and_outputs(generated_manifest):
    root, manifest = generated_manifest
    validate_manifest(manifest, root)
    assert set(manifest["models"]) == {"1", "2", "3"}
    for entries in manifest["models"].values():
        assert set(entries) == {"historical_selected", "development_refit"}
        for entry in entries.values():
            assert (root / entry["path"]).is_file()
            assert entry["sha256"] == sha256_file(root / entry["path"])
    assert manifest["outputs"]["latest"]["rows"] == 18
    assert manifest["outputs"]["historical_oos"]["rows"] == 1260


def test_manifest_rejects_model_hash_or_missing_artifact(generated_manifest):
    root, manifest = generated_manifest
    corrupted = json.loads(json.dumps(manifest))
    corrupted["models"]["1"]["historical_selected"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="model artifact mismatch"):
        validate_manifest(corrupted, root)
    missing = json.loads(json.dumps(manifest))
    missing["models"]["2"]["development_refit"]["path"] = "models/missing.joblib"
    with pytest.raises(ValueError, match="model artifact mismatch"):
        validate_manifest(missing, root)


def test_prediction_lineage_matches_manifest(generated_manifest):
    root, manifest = generated_manifest
    historical = pd.read_parquet(root / manifest["outputs"]["historical_oos"]["path"])
    latest = pd.read_parquet(root / manifest["outputs"]["latest"]["path"])
    for frame, output, role in ((historical, "historical_oos", "historical_selected"), (latest, "latest", "development_refit")):
        for horizon, group in frame.groupby("horizon_months"):
            entry = manifest["models"][str(horizon)][role]
            assert set(group.model_artifact_role) == {role}
            assert set(group.model_id) == {entry["model_id"]}
            assert set(group.training_cutoff) == {entry["training_cutoff"]}
            line = next(x for x in manifest["lineage"] if x["horizon_months"] == horizon and x["output"] == output)
            assert line["model_artifact_sha256"] == entry["sha256"]
            assert line["output_sha256"] == manifest["outputs"][output]["sha256"]