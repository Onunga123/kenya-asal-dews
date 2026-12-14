"""Phase 3 synthetic generator tests.

Acceptance mapping: T-31 (six-county alignment), T-33 (county/month
completeness), T-37 (corrupted configuration is rejected), T-39 (deterministic
generation), T-42 (Parquet reload integrity), T-45 (no dependency on Phase 2
sources). Statistical checks use the plausibility bounds recorded in
config/phase3_synthetic.json; they are not tuned per test.
"""

from __future__ import annotations

import ast
import copy
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.phase3 import synthetic as syn_mod
from src.phase3.common import load_analysis_config, load_json

EXPECTED_IDS = {"KE-43", "KE-25", "KE-24", "KE-46", "KE-07", "KE-09"}


@pytest.fixture(scope="module")
def configs():
    return syn_mod.load_synthetic_config(), load_analysis_config()


@pytest.fixture(scope="module")
def panel(configs):
    return syn_mod.generate(*configs)


def test_complete_six_county_monthly_grid(panel):
    assert len(panel) == 3312
    assert set(panel["admin_id"]) == EXPECTED_IDS
    assert not panel.duplicated(["admin_id", "year", "month"]).any()
    for admin_id, g in panel.groupby("admin_id"):
        assert len(g) == 552, admin_id
        assert g["period"].min() == "1981-01" and g["period"].max() == "2026-12"
        expected = pd.period_range("1981-01", "2026-12", freq="M").strftime("%Y-%m").tolist()
        assert g.sort_values(["year", "month"])["period"].tolist() == expected


def test_schema_matches_variable_dictionary(panel):
    assert list(panel.columns) == syn_mod.COLUMNS
    dictionary = syn_mod.variable_dictionary()
    assert dictionary["name"].tolist() == syn_mod.COLUMNS
    latent = dictionary.loc[~dictionary["available_at_month_t"], "name"].tolist()
    assert latent and all(name.startswith("latent_") for name in latent)
    assert all(not n.startswith("latent_") for n in dictionary.loc[dictionary["available_at_month_t"], "name"])


def test_every_row_is_explicitly_synthetic(panel, configs):
    syn, _ = configs
    assert set(panel["source_classification"]) == {"SYNTHETIC"}
    assert set(panel["generator_version"]) == {syn_mod.GENERATOR_VERSION}
    assert set(panel["random_seed"]) == {syn["random_seed"]}


def test_value_ranges(panel):
    assert np.isfinite(panel["rainfall_mm"]).all() and (panel["rainfall_mm"] >= 0).all()
    assert (panel["rainfall_mm"] == 0).any(), "zero-rain months are needed to exercise the SPI zero adjustment"
    assert panel["water_availability_index"].between(0, 1).all()
    assert panel["vulnerability_index"].between(0, 1).all()
    assert panel["livestock_body_condition_score"].between(1, 5).all()
    assert panel["vegetation_condition_index"].dropna().between(0, 100).all()
    assert set(panel["monitoring_drought_phase"]) <= {"Normal", "Alert", "Alarm", "Emergency"}
    assert set(panel["ipc_like_phase"]) <= {1, 2, 3, 4, 5}
    assert (panel["latent_drought_severity"] >= 0).all()


def test_missing_values_are_only_the_documented_vci_gaps(panel):
    gaps = panel["vegetation_condition_index"].isna()
    assert gaps.any()
    assert (panel.loc[gaps, "vci_missing_reason"] == "synthetic_cloud_cover_gap").all()
    assert panel.loc[~gaps, "vci_missing_reason"].isna().all()
    others = [c for c in syn_mod.COLUMNS if c not in ("vegetation_condition_index", "vci_missing_reason", "latent_episode_id")]
    assert not panel[others].isna().any().any()


def test_monitoring_status_matches_its_phase(panel):
    expected = panel["monitoring_drought_phase"].isin(["Alarm", "Emergency"]).astype("int64")
    assert (panel["monitoring_drought_status"] == expected).all()


def test_plausibility_report_passes(panel, configs):
    report = syn_mod.plausibility_report(panel, *configs)
    failed = [c for c in report["checks"] if c["status"] != "PASS"]
    assert report["status"] == "PASS", failed


def test_drought_episodes_have_onset_persistence_and_recovery(panel):
    for admin_id, g in panel.sort_values(["admin_id", "year", "month"]).groupby("admin_id"):
        active = g["latent_drought_active"].to_numpy()
        stage = g["latent_drought_stage"].to_numpy()
        starts = active & ~np.concatenate([[False], active[:-1]])
        # Within the window an onset is exactly an inactive-to-active transition.
        # The first month's stage legitimately reflects burn-in history.
        assert ((stage[1:] == "drought_onset") == starts[1:]).all(), admin_id
        if active[0]:
            assert stage[0] in ("drought_onset", "drought_persisting")
        assert "drought_persisting" in stage and "partial_recovery" in stage and "full_recovery" in stage, admin_id
        assert not active[stage == "full_recovery"].any()
        assert not active[stage == "partial_recovery"].any()
        episodes = g["latent_episode_id"].dropna()
        assert episodes.nunique() == int(starts.sum()), admin_id
        assert (g["latent_episode_id"].notna().to_numpy() == active).all(), admin_id


def test_monthly_drought_status_is_persistent_not_independent(panel):
    status = panel.sort_values(["admin_id", "year", "month"]).groupby("admin_id")["monitoring_drought_status"]
    same = []
    for _, s in status:
        values = s.to_numpy()
        same.append((values[1:] == values[:-1]).mean())
    base = panel["monitoring_drought_status"].mean()
    independent_agreement = base ** 2 + (1 - base) ** 2
    assert min(same) > independent_agreement + 0.1


def test_counties_are_distinguishable(panel):
    rain = panel.groupby("admin_id")["rainfall_mm"].mean()
    assert rain["KE-09"] > rain["KE-43"], "Isiolo profile is wetter than Turkana"
    wide = panel.pivot(index="period", columns="admin_id", values="rainfall_mm")
    corr = wide.corr().to_numpy()
    assert corr[~np.eye(6, dtype=bool)].max() < 0.95
    for a in EXPECTED_IDS:
        for b in EXPECTED_IDS - {a}:
            assert not np.array_equal(wide[a].to_numpy(), wide[b].to_numpy())


def test_regeneration_is_identical_and_seed_sensitive(configs):
    syn, analysis = configs
    first = syn_mod.content_hash(syn_mod.generate(syn, analysis))
    second = syn_mod.content_hash(syn_mod.generate(copy.deepcopy(syn), analysis))
    assert first == second
    other = copy.deepcopy(syn)
    other["random_seed"] = syn["random_seed"] + 1
    assert syn_mod.content_hash(syn_mod.generate(other, analysis)) != first


def test_county_streams_are_independent_of_registry_order(configs):
    syn, analysis = configs
    reordered = copy.deepcopy(analysis)
    reordered["counties"] = list(reversed(analysis["counties"]))
    a = syn_mod.generate(syn, analysis).set_index(["admin_id", "period"]).sort_index()
    b = syn_mod.generate(syn, reordered).set_index(["admin_id", "period"]).sort_index()
    pd.testing.assert_frame_equal(a, b)


@pytest.mark.parametrize("corruption", ["missing_profile", "bad_weights", "renamed", "bad_thresholds", "bad_coherence"])
def test_corrupted_configuration_is_rejected(configs, corruption):
    syn, analysis = copy.deepcopy(configs[0]), configs[1]
    if corruption == "missing_profile":
        del syn["county_profiles"]["KE-46"]
    elif corruption == "bad_weights":
        syn["county_profiles"]["KE-43"]["season_weights"][0] += 0.2
    elif corruption == "renamed":
        syn["county_profiles"]["KE-07"]["county_name"] = "Garissa North"
    elif corruption == "bad_thresholds":
        syn["process"]["phase_thresholds"] = [2.0, 1.0, 3.0]
    elif corruption == "bad_coherence":
        syn["county_profiles"]["KE-09"]["regional_coherence"] = 1.2
    with pytest.raises(ValueError):
        syn_mod.generate(syn, analysis)


def test_persist_reload_and_refuse_conflicting_overwrite(tmp_path, configs, panel):
    syn, analysis = configs
    first = syn_mod.persist(panel, syn, analysis, out_dir=tmp_path / "v")
    assert first["action"] == "WRITTEN"
    reloaded = pd.read_parquet(tmp_path / "v" / "synthetic_observations.parquet")
    assert len(reloaded) == 3312 and list(reloaded.columns) == syn_mod.COLUMNS
    assert syn_mod.content_hash(reloaded) == first["content_sha256"]
    manifest = load_json(tmp_path / "v" / "manifest.json")
    assert manifest["content_sha256"] == first["content_sha256"]
    assert manifest["county_rows"] == {k: 552 for k in EXPECTED_IDS}
    assert manifest["source_classification"] == "SYNTHETIC"
    assert syn_mod.persist(panel, syn, analysis, out_dir=tmp_path / "v")["action"] == "UNCHANGED"
    altered = panel.copy()
    altered.loc[0, "rainfall_mm"] = altered.loc[0, "rainfall_mm"] + 1.0
    with pytest.raises(RuntimeError):
        syn_mod.persist(altered, syn, analysis, out_dir=tmp_path / "v")


def test_generator_does_not_depend_on_phase2_modules():
    tree = ast.parse(Path(syn_mod.__file__).read_text(encoding="utf-8-sig"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    forbidden = {m for m in imported if m.startswith(("src.db", "src.ingestion", "src.preprocessing", "config.settings", "duckdb"))}
    assert not forbidden, forbidden
