from __future__ import annotations

import json

import pandas as pd
import pytest

from src.phase5.dri import (
    build_forward,
    calculate_dri,
    classify_dri,
    food_score,
    load_config,
    load_inputs,
    run,
    spi_score,
    vulnerability_score,
)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def test_component_direction_and_weighting(cfg):
    assert spi_score(-2) == 100
    assert spi_score(0) == 0
    assert spi_score(-1) > spi_score(0)
    assert food_score("Minimal", cfg) == (0.0, "complete")
    assert food_score("Crisis", cfg) == (100.0, "complete")
    assert vulnerability_score(0.75) == (75.0, "complete")
    assert calculate_dri(100, 50, 20, cfg["weights"]) == pytest.approx(65.0)


def test_missing_inputs_are_not_zeroed(cfg):
    assert pd.isna(food_score("Unknown", cfg)[0])
    assert pd.isna(vulnerability_score(None)[0])
    assert pd.isna(calculate_dri(10, None, 20, cfg["weights"]))


def test_classification_boundaries(cfg):
    assert classify_dri(20, cfg) == "Very Low"
    assert classify_dri(20.01, cfg) == "Low"
    assert classify_dri(40, cfg) == "Low"
    assert classify_dri(60, cfg) == "Moderate"
    assert classify_dri(60.01, cfg) == "High"
    assert classify_dri(80, cfg) == "High"
    assert classify_dri(100, cfg) == "Very High"


def test_inputs_and_forward_lineage(cfg):
    history, predictions, provenance = load_inputs(cfg)
    expected = {"KE-43", "KE-25", "KE-24", "KE-46", "KE-07", "KE-09"}
    assert len(history) == 3312
    assert set(history.county_id) == expected
    assert len(predictions) == 18
    assert set(predictions.horizon_months) == {1, 2, 3}
    forward = build_forward(history, predictions, cfg, provenance)
    assert len(forward) == 18
    assert all(len(group) == 6 for _, group in forward.groupby("horizon_months"))
    assert set(forward.phase4_model_artifact_role) == {"development_refit"}
    assert all("food_security_persistence" in value for value in forward.assumption_flags)
    assert all("model_artifact_sha256" in value for value in forward.source_prediction_lineage)


def test_run_manifest_and_outputs(tmp_path):
    result = run(tmp_path)
    manifest = result["manifest"]
    assert manifest["weights"] == {"hazard": 0.45, "food_security": 0.3, "vulnerability": 0.25}
    assert manifest["validation"]["status"] == "PASS"
    assert manifest["outputs"]["historical_dri"]["rows"] == 3312
    assert manifest["outputs"]["latest_all_horizons"]["rows"] == 18
    assert json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))