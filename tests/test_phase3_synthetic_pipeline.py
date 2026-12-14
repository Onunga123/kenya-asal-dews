from __future__ import annotations
import pandas as pd
from src.phase3.common import load_analysis_config
from src.phase3.synthetic_pipeline import build_features, compute_indices, generate_panel, validate

def test_complete_reproducible_six_county_panel():
    cfg = load_analysis_config()
    first, second = generate_panel(cfg), generate_panel(cfg)
    pd.testing.assert_frame_equal(first, second)
    assert len(first) == 3312
    assert first.groupby("county_id").size().eq(552).all()
    assert first["county_id"].nunique() == 6
    assert not first.duplicated(["county_id", "date"]).any()

def test_spi_and_target_contract():
    cfg = load_analysis_config()
    panel = generate_panel(cfg)
    indices = compute_indices(panel, cfg)
    features = build_features(indices, cfg)
    assert indices["spi_3m"].notna().sum() > 0
    assert features["target_drought_next_month"].notna().sum() == 3306
    assert validate(panel, features, cfg)["status"] == "PASS"

def test_rolling_features_are_backward_looking():
    cfg = load_analysis_config()
    features = build_features(compute_indices(generate_panel(cfg), cfg), cfg)
    current = features[(features.county_id == "KE-43") & (features.date == pd.Timestamp("2000-01-01"))].iloc[0]
    previous = features[(features.county_id == "KE-43") & (features.date < pd.Timestamp("2000-01-01"))].iloc[-1]
    assert current["severity_roll1m"] == previous["latent_drought_severity"]
