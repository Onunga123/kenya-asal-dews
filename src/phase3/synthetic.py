"""Phase 3 deterministic six-county synthetic generator.

One shared, county-aware generator produces a coherent monthly history for
all six counties from January 1981 to December 2026. The process is:

1. A regional moisture driver shared by every county: a fast AR(1) plus a
   slow multi-year AR(1).
2. A county moisture anomaly: the regional driver weighted by the county's
   regional_coherence plus a local AR(1) anomaly.
3. Monthly rainfall: county climatology x seasonal weights x a lognormal
   anomaly multiplier, drawn from a Gamma distribution with an explicit
   zero-rain probability that rises in dry months.
4. Temperature and an atmospheric-demand (PET) proxy with seasonality, a
   warming trend and a dry-anomaly heat response.
5. A decaying cumulative rainfall deficit and a smoothed water-availability
   store driven by six-month rainfall.
6. A persistent latent drought severity that moves towards a stress-driven
   target, building faster than it recovers. Onset, persistence, partial
   recovery and full recovery come from this process; no month's drought
   status is drawn independently.
7. Observed indicators drawn from the latent state with noise: NDMA-like
   monitoring phase, vegetation condition, livestock condition, water
   trekking distance and a twice-yearly IPC-like phase.

Every record is SYNTHETIC. Nothing here reads, imitates the identity of, or
replaces a Phase 2 source. Columns whose names start with ``latent_`` are
generator truth and are never available to a prediction made at month t.
"""

from __future__ import annotations

import argparse
import calendar
import os
import platform
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.phase3.common import (
    PROJECT_ROOT,
    config_hash,
    display_path,
    load_analysis_config,
    load_json,
    month_count,
    sha256_file,
    sha256_text,
    utc_now_iso,
    write_json,
    atomic_write_text,
)

GENERATOR_VERSION = "phase3-synthetic-1.0.0"
SYNTHETIC_CONFIG_PATH = PROJECT_ROOT / "config" / "phase3_synthetic.json"
SOURCE_CLASSIFICATION = "SYNTHETIC"
WARNING = ("SYNTHETIC DATA - GENERATED FOR PROTOTYPE DEMONSTRATION ONLY. NOT OFFICIAL CHIRPS, NDMA, "
           "IPC, ERA5 OR OTHER INSTITUTIONAL OBSERVATIONS.")

# Independent random streams. A stream is keyed by (seed, county number,
# component), so adding a component or a county never shifts another stream.
_STREAMS = {
    "shared_fast": 1, "shared_slow": 2, "local": 11, "rain": 12, "zero": 13,
    "temperature": 14, "water": 15, "severity": 16, "monitoring": 17,
    "vci": 18, "vci_gap": 19, "livestock": 20, "distance": 21, "ipc": 22,
    "vulnerability": 23,
}

# name, dtype, unit, group, available_at_month_t, description
VARIABLES: list[tuple[str, str, str, str, bool, str]] = [
    ("admin_id", "string", "-", "key", True, "County code from the verified six-county registry"),
    ("county_name", "string", "-", "key", True, "County name from the verified registry"),
    ("year", "int64", "year", "key", True, "Calendar year"),
    ("month", "int64", "month", "key", True, "Calendar month 1-12"),
    ("period", "string", "YYYY-MM", "key", True, "Year-month label"),
    ("rainfall_mm", "float64", "mm/month", "climate", True,
     "Synthetic monthly rainfall total; zero is a generated dry month, never a missing value"),
    ("temperature_mean_c", "float64", "degC", "climate", True,
     "Synthetic monthly mean temperature with seasonality, warming trend and dry-anomaly heat"),
    ("pet_proxy_mm", "float64", "mm/month", "climate", True,
     "Atmospheric-demand proxy, linear in temperature and month length; not a Penman-Monteith PET"),
    ("water_availability_index", "float64", "0-1", "water", True,
     "Observed water availability (latent store plus observation noise); 1 is plentiful"),
    ("water_trekking_distance_km", "float64", "km", "water", True,
     "Synthetic household trekking distance to water; rises as water availability falls"),
    ("vegetation_condition_index", "float64", "0-100", "monitoring", True,
     "NDMA-like vegetation condition responding to the previous three months of rainfall; null on gap months"),
    ("vci_missing_reason", "string", "-", "monitoring", True,
     "Reason the vegetation condition value is null (synthetic_cloud_cover_gap) or null when present"),
    ("livestock_body_condition_score", "float64", "1-5", "monitoring", True,
     "NDMA-like livestock body condition responding to the previous month's drought severity"),
    ("monitoring_drought_phase", "string", "phase", "monitoring", True,
     "NDMA-like drought phase observed with noise from the latent severity (Normal, Alert, Alarm, Emergency)"),
    ("monitoring_drought_status", "int64", "0/1", "monitoring", True,
     "1 when the observed monitoring phase is Alarm or Emergency; source of the Phase 4 binary target"),
    ("ipc_like_phase", "int64", "phase 1-5", "reference", True,
     "IPC-like food-security phase, assessed in February and August and carried forward until the next assessment"),
    ("ipc_like_assessment_period", "string", "YYYY-MM", "reference", True,
     "Assessment month that produced the current IPC-like phase"),
    ("vulnerability_index", "float64", "0-1", "vulnerability", True,
     "Synthetic county vulnerability: base, slow trend and scarring from the past 12 months of drought"),
    ("pastoral_dependence_index", "float64", "0-1", "vulnerability", True,
     "Synthetic share of livelihoods dependent on pastoralism (static county setting)"),
    ("exposure_population_index", "float64", "relative", "exposure", True,
     "Synthetic relative population exposure (1981 Turkana = 1.0) growing at the configured annual rate"),
    ("latent_moisture_anomaly", "float64", "sd", "latent", False,
     "Generator truth: county moisture anomaly in standard-deviation units"),
    ("latent_expected_rainfall_mm", "float64", "mm/month", "latent", False,
     "Generator truth: county climatological rainfall for the calendar month"),
    ("latent_cumulative_deficit_mm", "float64", "mm", "latent", False,
     "Generator truth: decaying cumulative rainfall deficit (positive is drier than expected)"),
    ("latent_water_availability", "float64", "0-1", "latent", False,
     "Generator truth: water store before observation noise"),
    ("latent_drought_severity", "float64", "0-4.5", "latent", False,
     "Generator truth: persistent drought severity; Alarm from 2.0, Emergency from 3.0"),
    ("latent_drought_phase", "string", "phase", "latent", False,
     "Generator truth: phase from the latent severity without observation noise"),
    ("latent_drought_active", "bool", "-", "latent", False,
     "Generator truth: latent phase is Alarm or Emergency"),
    ("latent_drought_stage", "string", "-", "latent", False,
     "Generator truth: normal, stressed, drought_onset, drought_persisting, partial_recovery or full_recovery"),
    ("latent_episode_id", "string", "-", "latent", False,
     "Generator truth: identifier of the latent drought episode for active months; null otherwise"),
    ("source_classification", "string", "-", "provenance", True, "Always SYNTHETIC"),
    ("dataset_id", "string", "-", "provenance", True, "Synthetic dataset identifier"),
    ("generator_version", "string", "-", "provenance", True, "Version of this generator module"),
    ("random_seed", "int64", "-", "provenance", True, "Root random seed from the synthetic configuration"),
    ("synthetic_config_hash", "string", "sha256", "provenance", True, "SHA-256 of the synthetic configuration"),
]
COLUMNS = [v[0] for v in VARIABLES]
DTYPES = {v[0]: v[1] for v in VARIABLES}


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

def load_synthetic_config(path: Path | None = None) -> dict[str, Any]:
    cfg = load_json(Path(path) if path else SYNTHETIC_CONFIG_PATH)
    if not isinstance(cfg, dict) or cfg.get("config_name") != "phase3_synthetic":
        raise ValueError("Not a phase3_synthetic configuration")
    return cfg


def validate_configs(syn: dict[str, Any], analysis: dict[str, Any]) -> None:
    """Raise ValueError on any structural problem; never silently repair."""
    ids = [c["admin_id"] for c in analysis["counties"]]
    names = {c["admin_id"]: c["county_name"] for c in analysis["counties"]}
    profiles = syn.get("county_profiles", {})
    if set(profiles) != set(ids):
        raise ValueError(f"County profiles {sorted(profiles)} do not match registry {sorted(ids)}")
    for admin_id in ids:
        p = profiles[admin_id]
        if p.get("county_name") != names[admin_id]:
            raise ValueError(f"{admin_id}: profile name {p.get('county_name')!r} != registry {names[admin_id]!r}")
        w = np.asarray(p["season_weights"], dtype=float)
        if w.shape != (12,) or (w < 0).any() or abs(w.sum() - 1.0) > 1e-6:
            raise ValueError(f"{admin_id}: season_weights must be 12 non-negative values summing to 1")
        if p["annual_rain_mm"] <= 0 or p["rain_gamma_shape"] <= 0:
            raise ValueError(f"{admin_id}: annual_rain_mm and rain_gamma_shape must be positive")
        if not 0 < p["regional_coherence"] < 1:
            raise ValueError(f"{admin_id}: regional_coherence must be between 0 and 1")
        for key in ("vulnerability_base", "pastoral_dependence"):
            if not 0 <= p[key] <= 1:
                raise ValueError(f"{admin_id}: {key} must be between 0 and 1")
    proc = syn["process"]
    thresholds = proc["phase_thresholds"]
    if list(thresholds) != sorted(thresholds) or len(proc["phase_labels"]) != len(thresholds) + 1:
        raise ValueError("phase_thresholds must increase and phase_labels must have one more entry")
    if not set(proc["drought_phases"]) <= set(proc["phase_labels"]):
        raise ValueError("drought_phases must be a subset of phase_labels")
    if not int(syn["burn_in_months"]) >= 24:
        raise ValueError("burn_in_months must be at least 24")


def dataset_version(syn: dict[str, Any]) -> str:
    return f"{GENERATOR_VERSION}_cfg-{syn['config_version']}"


def registry_fingerprint(analysis: dict[str, Any]) -> str:
    return config_hash({k: analysis[k] for k in ("counties", "period", "admin_level")})


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------

def _rng(seed: int, county_number: int, stream: str) -> np.random.Generator:
    return np.random.default_rng([int(seed), int(county_number), _STREAMS[stream]])


def _ar1(rng: np.random.Generator, n: int, phi: float) -> np.ndarray:
    eps = rng.standard_normal(n)
    out = np.empty(n)
    out[0] = eps[0]
    scale = np.sqrt(1.0 - phi * phi)
    for t in range(1, n):
        out[t] = phi * out[t - 1] + scale * eps[t]
    return out


def _rolling_sum(values: np.ndarray, window: int) -> np.ndarray:
    csum = np.concatenate([[0.0], np.cumsum(values)])
    idx = np.arange(1, len(values) + 1)
    return csum[idx] - csum[np.maximum(idx - window, 0)]


def _zscore(values: np.ndarray) -> np.ndarray:
    sd = values.std()
    return (values - values.mean()) / sd if sd > 0 else values * 0.0


def _simulate_county(admin_id: str, profile: dict[str, Any], syn: dict[str, Any], shared: np.ndarray,
                     years: np.ndarray, months: np.ndarray, years_since_start: np.ndarray,
                     days: np.ndarray) -> dict[str, np.ndarray]:
    proc = syn["process"]
    seed = int(syn["random_seed"])
    cnum = int(admin_id.split("-")[1])
    n = len(months)

    # County moisture anomaly (unit variance).
    local = _ar1(_rng(seed, cnum, "local"), n, proc["local_ar1"])
    coh = profile["regional_coherence"]
    moisture = coh * shared + np.sqrt(1.0 - coh * coh) * local

    # Rainfall: Gamma draw around an anomaly-scaled climatology, with a
    # zero-rain probability that rises as the expected amount falls. The
    # positive part is rescaled so the expected total stays at mu_eff.
    weights = np.asarray(profile["season_weights"], dtype=float)
    expected = profile["annual_rain_mm"] * weights[months - 1]
    beta = proc["rain_anomaly_sensitivity"]
    mu_eff = expected * np.exp(beta * moisture - 0.5 * beta * beta)
    p_zero = np.minimum(proc["zero_rain_max_probability"],
                        proc["zero_rain_base_probability"] * np.exp(-mu_eff / proc["zero_rain_scale_mm"]))
    shape = profile["rain_gamma_shape"]
    positive = _rng(seed, cnum, "rain").gamma(shape, mu_eff / ((1.0 - p_zero) * shape))
    is_zero = _rng(seed, cnum, "zero").random(n) < p_zero
    rainfall = np.round(np.where(is_zero, 0.0, positive), 2)

    # Temperature and atmospheric-demand proxy.
    seasonal = profile["temperature_amplitude_c"] * np.cos(2.0 * np.pi * (months - 3) / 12.0)
    expected_temp = profile["temperature_base_c"] + seasonal + proc["temperature_trend_c_per_year"] * years_since_start
    temperature = (expected_temp - proc["temperature_anomaly_per_moisture_sd"] * moisture
                   + _rng(seed, cnum, "temperature").normal(0.0, proc["temperature_noise_sd"], n))
    temperature = np.round(temperature, 2)
    pet = np.round(proc["pet_mm_per_degree"] * (temperature + proc["pet_temperature_offset_c"]) * days / 30.4375, 2)

    # Decaying cumulative deficit and water store.
    deficit = np.empty(n)
    acc = 0.0
    for t in range(n):
        acc = proc["deficit_memory"] * acc + (expected[t] - rainfall[t])
        deficit[t] = acc
    ratio6 = _rolling_sum(rainfall, 6) / np.maximum(_rolling_sum(expected, 6), 1e-9)
    water_target = 1.0 / (1.0 + np.exp(-proc["water_response"] * (ratio6 - 1.0)))
    water = np.empty(n)
    water[0] = water_target[0]
    for t in range(1, n):
        water[t] = proc["water_memory"] * water[t - 1] + (1.0 - proc["water_memory"]) * water_target[t]
    water_obs = np.clip(water + _rng(seed, cnum, "water").normal(0.0, proc["water_observation_sd"], n), 0.0, 1.0)

    # Persistent latent drought severity.
    sw = proc["stress_weights"]
    stress = (sw["cumulative_deficit"] * _zscore(deficit) + sw["water_shortfall"] * _zscore(1.0 - water)
              + sw["heat"] * _zscore(temperature - expected_temp))
    amp_a, amp_b = proc["vulnerability_amplifier"]
    target = np.maximum(0.0, proc["severity_intercept"] + proc["severity_slope"] * stress) * (
        amp_a + amp_b * profile["vulnerability_base"])
    noise = _rng(seed, cnum, "severity").normal(0.0, proc["severity_noise_sd"], n)
    severity = np.empty(n)
    prev = target[0]
    for t in range(n):
        rate = proc["onset_rate"] if target[t] > prev else proc["recovery_rate"]
        prev = min(proc["severity_cap"], max(0.0, prev + rate * (target[t] - prev) + noise[t]))
        severity[t] = prev

    thresholds = np.asarray(proc["phase_thresholds"], dtype=float)
    labels = np.asarray(proc["phase_labels"], dtype=object)
    drought_set = set(proc["drought_phases"])
    latent_phase = labels[np.digitize(severity, thresholds)]
    active = np.array([p in drought_set for p in latent_phase])

    stage = np.empty(n, dtype=object)
    in_recovery = False
    for t in range(n):
        if active[t]:
            stage[t] = "drought_onset" if (t == 0 or not active[t - 1]) else "drought_persisting"
            in_recovery = False
            continue
        if t > 0 and active[t - 1]:
            in_recovery = True
        if in_recovery:
            if severity[t] < proc["full_recovery_threshold"]:
                stage[t] = "full_recovery"
                in_recovery = False
            else:
                stage[t] = "partial_recovery"
        else:
            stage[t] = "stressed" if severity[t] >= thresholds[0] else "normal"

    # Vulnerability and exposure.
    severity12 = _rolling_sum(severity, 12) / np.minimum(np.arange(1, n + 1), 12)
    vulnerability = np.clip(profile["vulnerability_base"]
                            + profile["vulnerability_trend_per_year"] * years_since_start
                            + 0.04 * (severity12 - 1.0)
                            + _rng(seed, cnum, "vulnerability").normal(0.0, 0.005, n), 0.0, 1.0)
    exposure = profile["exposure_base_index"] * (1.0 + profile["exposure_growth_per_year"]) ** years_since_start

    # Observed NDMA-like monitoring.
    observed = severity + _rng(seed, cnum, "monitoring").normal(0.0, proc["monitoring_observation_sd"], n)
    monitoring_phase = labels[np.digitize(observed, thresholds)]
    monitoring_status = np.array([1 if p in drought_set else 0 for p in monitoring_phase], dtype=np.int64)

    rain3_prev = np.concatenate([[np.nan], _rolling_sum(rainfall, 3)[:-1]])
    exp3_prev = np.concatenate([[np.nan], _rolling_sum(expected, 3)[:-1]])
    ratio3_prev = np.where(np.isnan(rain3_prev), 1.0, rain3_prev / np.maximum(exp3_prev, 1e-9))
    vci = np.clip(50.0 + 30.0 * np.tanh(ratio3_prev - 1.0) + 20.0 * (water - 0.5)
                  + _rng(seed, cnum, "vci").normal(0.0, 6.0, n), 0.0, 100.0)
    vci_gap = _rng(seed, cnum, "vci_gap").random(n) < proc["vci_missing_probability"]
    vci = np.where(vci_gap, np.nan, np.round(vci, 1))
    vci_reason = np.where(vci_gap, "synthetic_cloud_cover_gap", None)

    severity_prev = np.concatenate([[severity[0]], severity[:-1]])
    livestock = np.round(np.clip(4.3 - 0.7 * severity_prev
                                 + _rng(seed, cnum, "livestock").normal(0.0, 0.25, n), 1.0, 5.0), 1)
    distance = np.round(profile["water_distance_base_km"] * (1.0 + 1.2 * (1.0 - water))
                        * np.exp(_rng(seed, cnum, "distance").normal(0.0, 0.08, n)), 2)

    # IPC-like phase: assessed in configured months, carried forward.
    ipc_noise = _rng(seed, cnum, "ipc").normal(0.0, proc["ipc_observation_sd"], n)
    assessment_months = set(proc["ipc_assessment_months"])
    ipc_phase = np.full(n, -1, dtype=np.int64)
    ipc_source = np.full(n, -1, dtype=np.int64)
    current, current_src = -1, -1
    for t in range(n):
        if months[t] in assessment_months:
            recent = severity[max(0, t - 2): t + 1].mean()
            value = 1.2 + 0.55 * recent + 1.5 * (vulnerability[t] - 0.5) + ipc_noise[t]
            current, current_src = int(np.clip(np.rint(value), 1, 5)), t
        ipc_phase[t], ipc_source[t] = current, current_src

    return {
        "rainfall_mm": rainfall, "temperature_mean_c": temperature, "pet_proxy_mm": pet,
        "water_availability_index": np.round(water_obs, 4), "water_trekking_distance_km": distance,
        "vegetation_condition_index": vci, "vci_missing_reason": vci_reason,
        "livestock_body_condition_score": livestock,
        "monitoring_drought_phase": monitoring_phase, "monitoring_drought_status": monitoring_status,
        "ipc_phase": ipc_phase, "ipc_source": ipc_source,
        "vulnerability_index": np.round(vulnerability, 4),
        "pastoral_dependence_index": np.full(n, float(profile["pastoral_dependence"])),
        "exposure_population_index": np.round(exposure, 4),
        "latent_moisture_anomaly": np.round(moisture, 4),
        "latent_expected_rainfall_mm": np.round(expected, 2),
        "latent_cumulative_deficit_mm": np.round(deficit, 2),
        "latent_water_availability": np.round(water, 4),
        "latent_drought_severity": np.round(severity, 4),
        "latent_drought_phase": latent_phase, "latent_drought_active": active, "latent_drought_stage": stage,
    }


def generate(syn: dict[str, Any] | None = None, analysis: dict[str, Any] | None = None) -> pd.DataFrame:
    """Return the complete synthetic panel; identical for identical configuration."""
    syn = syn if syn is not None else load_synthetic_config()
    analysis = analysis if analysis is not None else load_analysis_config()
    validate_configs(syn, analysis)

    start, end = analysis["period"]["start"], analysis["period"]["end"]
    burn = int(syn["burn_in_months"])
    n_out = month_count(start, end)
    n = n_out + burn
    sy, sm = (int(x) for x in start.split("-"))
    absolute = sy * 12 + (sm - 1) - burn + np.arange(n)
    years = absolute // 12
    months = absolute % 12 + 1
    years_since_start = (absolute - (sy * 12 + sm - 1)) / 12.0
    days = np.array([calendar.monthrange(int(y), int(m))[1] for y, m in zip(years, months)], dtype=float)

    seed = int(syn["random_seed"])
    shared_cfg = syn["shared_climate"]
    w = shared_cfg["slow_weight"]
    shared = (np.sqrt(1.0 - w * w) * _ar1(_rng(seed, 0, "shared_fast"), n, shared_cfg["fast_ar1"])
              + w * _ar1(_rng(seed, 0, "shared_slow"), n, shared_cfg["slow_ar1"]))
    if shared_cfg.get("standardise_over_window", False):
        # A single slow-driver realisation can sit well away from zero for decades,
        # which would shift every county's realised climate away from its profile.
        # Standardising keeps the multi-decade swings but anchors the long-run mean.
        shared = _zscore(shared)

    cfg_hash = config_hash(syn)
    keep = slice(burn, n)
    periods = np.array([f"{y:04d}-{m:02d}" for y, m in zip(years, months)], dtype=object)
    frames = []
    for county in analysis["counties"]:
        admin_id = county["admin_id"]
        sim = _simulate_county(admin_id, syn["county_profiles"][admin_id], syn, shared,
                               years, months, years_since_start, days)
        episode = np.full(n_out, None, dtype=object)
        active = sim["latent_drought_active"][keep]
        counter = 0
        for t in range(n_out):
            if active[t]:
                if t == 0 or not active[t - 1]:
                    counter += 1
                episode[t] = f"{admin_id}-EP{counter:03d}"
        ipc_src = sim["ipc_source"][keep]
        frame = {
            "admin_id": admin_id, "county_name": county["county_name"],
            "year": years[keep], "month": months[keep], "period": periods[keep],
        }
        for name in COLUMNS:
            if name in sim:
                frame[name] = sim[name][keep]
        frame["ipc_like_phase"] = sim["ipc_phase"][keep]
        frame["ipc_like_assessment_period"] = periods[ipc_src]
        frame["latent_episode_id"] = episode
        frame.update({"source_classification": SOURCE_CLASSIFICATION, "dataset_id": syn["dataset_id"],
                      "generator_version": GENERATOR_VERSION, "random_seed": seed,
                      "synthetic_config_hash": cfg_hash})
        frames.append(pd.DataFrame(frame))

    df = pd.concat(frames, ignore_index=True)
    if (df["ipc_like_phase"] < 1).any():
        raise RuntimeError("IPC-like phase missing in output window; increase burn_in_months")
    df = df[COLUMNS]
    for name, dtype in DTYPES.items():
        df[name] = df[name].astype("string") if dtype == "string" else df[name].astype(dtype)
    return df


# ---------------------------------------------------------------------------
# Checks, summaries and persistence
# ---------------------------------------------------------------------------

def content_hash(df: pd.DataFrame) -> str:
    """Hash of the canonical CSV rendering; stable across Parquet writer versions."""
    ordered = df[COLUMNS].sort_values(["admin_id", "year", "month"]).reset_index(drop=True)
    return sha256_text(ordered.to_csv(index=False, lineterminator="\n", float_format="%.6f"))


def _episode_table(df: pd.DataFrame) -> pd.DataFrame:
    ep = df.dropna(subset=["latent_episode_id"])
    return ep.groupby(["admin_id", "latent_episode_id"]).size().rename("months").reset_index()


def county_summary(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    episodes = _episode_table(df)
    for admin_id, g in df.groupby("admin_id", sort=False):
        years = g["year"].nunique()
        total = g["rainfall_mm"].sum()
        mam = g.loc[g["month"].isin([3, 4, 5]), "rainfall_mm"].sum()
        ond = g.loc[g["month"].isin([10, 11, 12]), "rainfall_mm"].sum()
        sev = g["latent_drought_severity"].to_numpy()
        e = episodes[episodes["admin_id"] == admin_id]["months"]
        rows.append({
            "admin_id": admin_id, "county_name": g["county_name"].iloc[0], "rows": len(g),
            "mean_annual_rain_mm": round(total / years, 1),
            "mam_share": round(mam / total, 3), "ond_share": round(ond / total, 3),
            "zero_rain_share": round(float((g["rainfall_mm"] == 0).mean()), 3),
            "monitoring_drought_share": round(float(g["monitoring_drought_status"].mean()), 3),
            "latent_drought_share": round(float(g["latent_drought_active"].mean()), 3),
            "episodes": int(len(e)), "mean_episode_months": round(float(e.mean()), 1) if len(e) else 0.0,
            "longest_episode_months": int(e.max()) if len(e) else 0,
            "full_recoveries": int((g["latent_drought_stage"] == "full_recovery").sum()),
            "max_severity": round(float(sev.max()), 2),
            "severity_lag1_autocorr": round(float(np.corrcoef(sev[:-1], sev[1:])[0, 1]), 3),
            "monitoring_latent_agreement": round(float(
                (g["monitoring_drought_status"].astype(bool) == g["latent_drought_active"]).mean()), 3),
            "vci_missing_share": round(float(g["vegetation_condition_index"].isna().mean()), 3),
            "mean_temperature_c": round(float(g["temperature_mean_c"].mean()), 2),
        })
    return pd.DataFrame(rows)


def _rank_corr(a: pd.Series, b: pd.Series) -> float:
    return float(a.rank().corr(b.rank()))


def plausibility_report(df: pd.DataFrame, syn: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    plaus = syn["plausibility"]
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: Any) -> None:
        checks.append({"check": name, "status": "PASS" if ok else "FAIL", "detail": detail})

    ids = [c["admin_id"] for c in analysis["counties"]]
    n_months = analysis["expected_months_per_county"]
    add("six_counties_present", sorted(df["admin_id"].unique()) == sorted(ids), sorted(df["admin_id"].unique()))
    add("expected_panel_rows", len(df) == analysis["expected_panel_rows"], len(df))
    add("unique_county_month_keys", not df.duplicated(["admin_id", "year", "month"]).any(), None)
    counts = df.groupby("admin_id").size().to_dict()
    add("months_per_county", all(v == n_months for v in counts.values()), counts)
    span = df.groupby("admin_id")["period"].agg(["min", "max"])
    add("period_span", bool(((span["min"] == analysis["period"]["start"]) & (span["max"] == analysis["period"]["end"])).all()),
        span.to_dict("index"))
    add("rainfall_finite_non_negative", bool(np.isfinite(df["rainfall_mm"]).all() and (df["rainfall_mm"] >= 0).all()), None)
    tmin, tmax = plaus["temperature_range_c"]
    add("temperature_in_range", bool(df["temperature_mean_c"].between(tmin, tmax).all()),
        [float(df["temperature_mean_c"].min()), float(df["temperature_mean_c"].max())])
    required_complete = [c for c in COLUMNS if c not in ("vegetation_condition_index", "vci_missing_reason", "latent_episode_id")]
    nulls = {c: int(df[c].isna().sum()) for c in required_complete if df[c].isna().any()}
    add("no_unexpected_nulls", not nulls, nulls)
    add("source_classification_synthetic", set(df["source_classification"].unique()) == {SOURCE_CLASSIFICATION}, None)

    summary = county_summary(df).set_index("admin_id")
    lo, hi = plaus["drought_share_range"]
    for admin_id in ids:
        s = summary.loc[admin_id]
        add(f"{admin_id}_drought_share_plausible", lo <= s["monitoring_drought_share"] <= hi, float(s["monitoring_drought_share"]))
        add(f"{admin_id}_episodes", s["episodes"] >= plaus["min_episodes_per_county"], int(s["episodes"]))
        add(f"{admin_id}_episode_persistence", s["mean_episode_months"] >= plaus["min_mean_episode_months"], float(s["mean_episode_months"]))
        add(f"{admin_id}_full_recovery_observed", s["full_recoveries"] >= 1, int(s["full_recoveries"]))
        add(f"{admin_id}_severity_autocorrelation", s["severity_lag1_autocorr"] >= plaus["min_severity_lag1_autocorrelation"],
            float(s["severity_lag1_autocorr"]))
        add(f"{admin_id}_monitoring_latent_agreement", s["monitoring_latent_agreement"] >= plaus["min_monitoring_latent_agreement"],
            float(s["monitoring_latent_agreement"]))
        add(f"{admin_id}_vci_missing_share", s["vci_missing_share"] <= plaus["max_vci_missing_share"], float(s["vci_missing_share"]))
        profile = syn["county_profiles"][admin_id]
        expected_annual = profile["annual_rain_mm"]
        add(f"{admin_id}_annual_rain_near_profile", abs(s["mean_annual_rain_mm"] / expected_annual - 1) <= 0.2,
            {"realised": float(s["mean_annual_rain_mm"]), "profile": expected_annual})
        weights = np.asarray(profile["season_weights"])
        p_mam, p_ond = weights[2:5].sum(), weights[9:12].sum()
        if abs(p_mam - p_ond) > 0.05:
            ok = (s["mam_share"] > s["ond_share"]) == (p_mam > p_ond)
            add(f"{admin_id}_dominant_season_matches_profile", bool(ok),
                {"mam": float(s["mam_share"]), "ond": float(s["ond_share"])})

    # Coherence across variables.
    add("deficit_drives_severity", _rank_corr(df["latent_cumulative_deficit_mm"], df["latent_drought_severity"]) > 0.4,
        round(_rank_corr(df["latent_cumulative_deficit_mm"], df["latent_drought_severity"]), 3))
    add("water_falls_with_severity", _rank_corr(df["water_availability_index"], df["latent_drought_severity"]) < -0.4,
        round(_rank_corr(df["water_availability_index"], df["latent_drought_severity"]), 3))
    vci_ok = df.dropna(subset=["vegetation_condition_index"])
    add("vegetation_falls_with_severity", _rank_corr(vci_ok["vegetation_condition_index"], vci_ok["latent_drought_severity"]) < -0.3,
        round(_rank_corr(vci_ok["vegetation_condition_index"], vci_ok["latent_drought_severity"]), 3))

    # Counties must not share identical histories.
    wide = df.pivot(index="period", columns="admin_id", values="latent_drought_severity")
    corr = wide.corr().to_numpy()
    off = corr[~np.eye(len(corr), dtype=bool)]
    add("county_histories_distinct", float(off.max()) < 0.98,
        {"max_pairwise_severity_corr": round(float(off.max()), 3), "min": round(float(off.min()), 3)})

    status = "PASS" if all(c["status"] == "PASS" for c in checks) else "FAIL"
    return {"status": status, "checks": checks}


def variable_dictionary() -> pd.DataFrame:
    return pd.DataFrame(VARIABLES, columns=["name", "dtype", "unit", "group", "available_at_month_t", "description"]).assign(
        source_classification=SOURCE_CLASSIFICATION)


def output_dir(syn: dict[str, Any], analysis: dict[str, Any]) -> Path:
    return PROJECT_ROOT / analysis["paths"]["derived_root"] / "synthetic" / dataset_version(syn)


def persist(df: pd.DataFrame, syn: dict[str, Any], analysis: dict[str, Any], *, out_dir: Path | None = None,
            plausibility: dict[str, Any] | None = None) -> dict[str, Any]:
    """Write the versioned artefact set. Identical content is never rewritten;
    different content for an existing version is refused."""
    out_dir = Path(out_dir) if out_dir else output_dir(syn, analysis)
    data_path = out_dir / "synthetic_observations.parquet"
    manifest_path = out_dir / "manifest.json"
    digest = content_hash(df)

    if manifest_path.exists():
        existing = load_json(manifest_path)
        if existing.get("content_sha256") != digest:
            raise RuntimeError(
                f"{display_path(out_dir)} already holds different synthetic content for this version. "
                "Change config_version or GENERATOR_VERSION instead of overwriting.")
        reloaded = pd.read_parquet(data_path)
        if content_hash(reloaded) != digest:
            raise RuntimeError(f"Stored artefact {display_path(data_path)} no longer matches its manifest")
        return {"action": "UNCHANGED", "output_dir": display_path(out_dir), "content_sha256": digest,
                "rows": len(reloaded)}

    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = data_path.with_name(data_path.name + ".tmp")
    df.to_parquet(tmp, index=False, engine="pyarrow")
    os.replace(tmp, data_path)
    reloaded = pd.read_parquet(data_path)
    if content_hash(reloaded) != digest or list(reloaded.columns) != COLUMNS:
        raise RuntimeError("Reloaded Parquet does not match the generated frame")

    dictionary = variable_dictionary()
    atomic_write_text(out_dir / "variable_dictionary.csv", dictionary.to_csv(index=False, lineterminator="\n"))
    atomic_write_text(out_dir / "county_summary.csv", county_summary(df).to_csv(index=False, lineterminator="\n"))
    if plausibility is not None:
        write_json(out_dir / "plausibility_report.json", plausibility)

    import pyarrow
    manifest = {
        "dataset_id": syn["dataset_id"],
        "dataset_version": dataset_version(syn),
        "source_classification": SOURCE_CLASSIFICATION,
        "warning": WARNING,
        "generator_version": GENERATOR_VERSION,
        "generator_code_sha256": sha256_file(Path(__file__)),
        "synthetic_config_version": syn["config_version"],
        "synthetic_config_hash": config_hash(syn),
        "registry_and_period_hash": registry_fingerprint(analysis),
        "random_seed": int(syn["random_seed"]),
        "burn_in_months": int(syn["burn_in_months"]),
        "period": analysis["period"],
        "rows": int(len(df)),
        "county_rows": {k: int(v) for k, v in df.groupby("admin_id").size().items()},
        "columns": [{"name": c, "dtype": DTYPES[c]} for c in COLUMNS],
        "content_sha256": digest,
        "parquet_sha256": sha256_file(data_path),
        "parquet_bytes": data_path.stat().st_size,
        "plausibility_status": plausibility["status"] if plausibility else None,
        "created_at_utc": utc_now_iso(),
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "pandas": pd.__version__, "pyarrow": pyarrow.__version__},
    }
    write_json(manifest_path, manifest)
    return {"action": "WRITTEN", "output_dir": display_path(out_dir), "content_sha256": digest, "rows": len(df)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate the Phase 3 six-county synthetic dataset.")
    parser.add_argument("--check-only", action="store_true", help="Generate and check without writing files")
    args = parser.parse_args(argv)

    syn, analysis = load_synthetic_config(), load_analysis_config()
    df = generate(syn, analysis)
    again = generate(syn, analysis)
    deterministic = content_hash(df) == content_hash(again)
    report = plausibility_report(df, syn, analysis)
    report["checks"].insert(0, {"check": "in_process_regeneration_identical",
                                "status": "PASS" if deterministic else "FAIL", "detail": content_hash(df)})
    if not deterministic:
        report["status"] = "FAIL"

    print(f"Dataset version: {dataset_version(syn)}   rows={len(df)}   seed={syn['random_seed']}")
    with pd.option_context("display.width", 300, "display.max_columns", 50):
        print(county_summary(df).drop(columns=["admin_id"]).to_string(index=False))
    failed = [c for c in report["checks"] if c["status"] != "PASS"]
    print(f"Plausibility checks: {len(report['checks']) - len(failed)} passed, {len(failed)} failed")
    for c in failed:
        print(f"  [FAIL] {c['check']}: {c['detail']}")
    if report["status"] != "PASS":
        print("SYNTHETIC GENERATION FAIL - nothing written")
        return 1
    if args.check_only:
        print("SYNTHETIC GENERATION PASS (check only, nothing written)")
        return 0
    result = persist(df, syn, analysis, plausibility=report)
    print(f"SYNTHETIC GENERATION PASS - {result['action']} -> {result['output_dir']}")
    print(f"  content_sha256={result['content_sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
