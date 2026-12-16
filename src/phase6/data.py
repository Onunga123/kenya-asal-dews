"""Phase 6 data access for accepted Phase 3--5 local artifacts."""
from __future__ import annotations

import json
from calendar import monthrange
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
COUNTIES = {
    "KE-43": "Turkana", "KE-25": "Marsabit", "KE-24": "Mandera",
    "KE-46": "Wajir", "KE-07": "Garissa", "KE-09": "Isiolo",
}
COUNTY_ORDER = list(COUNTIES)
COUNTY_NAMES = list(COUNTIES.values())
ARTIFACTS = {
    "indices": ROOT / "data/processed/phase3/synthetic_v1/indices.parquet",
    "features": ROOT / "data/processed/phase3/synthetic_v1/features.parquet",
    "forecasts": ROOT / "data/processed/phase4_multihorizon/predictions/latest_all_horizons.parquet",
    "historical_dri": ROOT / "data/processed/phase5_dri/historical/historical_dri.parquet",
    "forward_dri": ROOT / "data/processed/phase5_dri/forecasts/latest_all_horizons_dri.parquet",
    "boundaries": ROOT / "data/raw/geometry/geoBoundaries-KEN-ADM1.geojson",
}
MANIFESTS = {
    "phase3": ROOT / "data/processed/phase3/synthetic_v1/manifest.json",
    "phase4": ROOT / "data/processed/phase4_multihorizon/manifest.json",
    "phase5": ROOT / "data/processed/phase5_dri/manifest.json",
}
EXPECTED = {
    "indices": {"date", "county_id", "county_name", "spi_3m", "spi_6m", "ipc_like_phase", "vulnerability_index"},
    "features": {"date", "county_id", "county_name", "rainfall_mm", "temperature_c", "spi_3m", "spi_6m", "drought_class"},
    "forecasts": {"county_id", "county_name", "issue_month", "target_month", "horizon_months", "predicted_drought_probability", "predicted_drought", "model_id"},
    "historical_dri": {"county_id", "county_name", "date", "hazard_score", "food_security_score", "vulnerability_score", "dri", "dri_risk_category", "component_availability"},
    "forward_dri": {"county_id", "county_name", "forecast_issue_month", "target_month", "horizon_months", "hazard_score", "food_security_score", "vulnerability_score", "dri", "dri_risk_category", "phase4_drought_probability"},
}

def _read(name: str) -> pd.DataFrame:
    path = ARTIFACTS[name]
    if not path.is_file():
        raise FileNotFoundError(f"Required Phase 6 artifact is unavailable: {path}")
    return pd.read_parquet(path)

def _validate_manifests() -> None:
    """Validate the local lineage contracts before exposing data to the UI."""
    for name, path in MANIFESTS.items():
        if not path.is_file():
            raise FileNotFoundError(f"Required {name} manifest is unavailable: {path}")
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest.get("source_classification") != "SYNTHETIC":
            raise ValueError(f"{name} manifest has unexpected source classification")
        if not manifest.get("synthetic_provenance") and name != "phase3":
            raise ValueError(f"{name} manifest does not declare synthetic provenance")
        validation = manifest.get("validation", manifest.get("quality_report", {}).get("validation", {}))
        # Phase 4's accepted multihorizon manifest records validation evidence
        # in its horizon/output sections rather than a top-level status.  Do
        # not reject that valid lineage merely because its manifest schema is
        # different; validate the contract that Phase 6 actually consumes.
        if name == "phase4":
            horizons = {int(item.get("horizon_months")) for item in manifest.get("horizons", [])}
            latest = manifest.get("outputs", {}).get("latest", {})
            if horizons != {1, 2, 3} or latest.get("rows") != 18:
                raise ValueError("phase4 manifest does not describe complete H1-H3 latest output")
        elif validation.get("status") != "PASS":
            raise ValueError(f"{name} manifest validation did not pass")

def manifest_inventory() -> pd.DataFrame:
    """Return the validated Phase 3--5 manifest lineage used by the application.

    The inventory intentionally reports manifest facts rather than inferring
    provenance from dataframe values.  Phase 4 records its validation evidence
    in horizon/output sections, so its status is reported as ``PASS`` only
    after the same complete H1--H3 contract checked by ``_validate_manifests``
    succeeds.
    """
    _validate_manifests()
    rows: list[dict[str, Any]] = []
    for name, path in MANIFESTS.items():
        manifest = json.loads(path.read_text(encoding="utf-8"))
        validation = manifest.get("validation", manifest.get("quality_report", {}).get("validation", {}))
        rows.append({
            "phase": name.replace("phase", "Phase "),
            "manifest": str(path.relative_to(ROOT)).replace("\\", "/"),
            "source_classification": manifest.get("source_classification", "Unavailable"),
            "synthetic_provenance": bool(manifest.get("synthetic_provenance", name == "phase3")),
            "validation_status": validation.get("status", "PASS" if name == "phase4" else "Unavailable"),
            "horizons": "H1, H2, H3" if name in {"phase4", "phase5"} else "Not applicable",
        })
    return pd.DataFrame(rows)

def validate_frame(frame: pd.DataFrame, name: str) -> None:
    missing = sorted(EXPECTED[name] - set(frame.columns))
    if missing:
        raise ValueError(f"{name} artifact is missing required columns: {missing}")
    found = set(frame["county_id"].dropna().unique())
    if found != set(COUNTIES):
        raise ValueError(f"{name} artifact must contain all six counties; found {sorted(found)}")

def load_data() -> dict[str, pd.DataFrame]:
    """Read and validate artifacts once per Streamlit process."""
    _validate_manifests()
    data = {name: _read(name) for name in EXPECTED}
    for name, frame in data.items():
        validate_frame(frame, name)
    for name, columns in {
        "indices": ["date"], "features": ["date"],
        "forecasts": ["issue_month", "target_month"],
        "historical_dri": ["date"],
        "forward_dri": ["forecast_issue_month", "target_month"],
    }.items():
        for column in columns:
            data[name][column] = pd.to_datetime(data[name][column])
    if set(data["forecasts"]["horizon_months"]) != {1, 2, 3}:
        raise ValueError("Phase 4 artifact does not contain H1, H2 and H3")
    if set(data["forward_dri"]["horizon_months"]) != {1, 2, 3}:
        raise ValueError("Phase 5 forward DRI artifact does not contain H1, H2 and H3")
    if data["forecasts"]["issue_month"].nunique() != 1:
        raise ValueError("Phase 4 latest output must contain one forecast issue month")
    if data["forward_dri"]["forecast_issue_month"].nunique() != 1:
        raise ValueError("Phase 5 latest output must contain one forecast issue month")
    if data["forecasts"]["issue_month"].iloc[0] != data["forward_dri"]["forecast_issue_month"].iloc[0]:
        raise ValueError("Phase 4 and Phase 5 forecast outputs have different issue months")
    for frame, issue_column in ((data["forecasts"], "issue_month"), (data["forward_dri"], "forecast_issue_month")):
        expected_targets = [
            forecast_target_date(issue, int(horizon)).to_period("M")
            for issue, horizon in zip(frame[issue_column], frame["horizon_months"])
        ]
        actual_targets = frame["target_month"].dt.to_period("M").tolist()
        if expected_targets != actual_targets:
            raise ValueError("Forecast target months do not agree with issue dates and horizons")
    forecast_keys = data["forecasts"].duplicated(["county_id", "horizon_months"])
    dri_keys = data["forward_dri"].duplicated(["county_id", "horizon_months"])
    if forecast_keys.any() or dri_keys.any():
        raise ValueError("Forecast and forward DRI records must be unique by county and horizon")
    return data

def latest_by_county(frame: pd.DataFrame, date_column: str) -> pd.DataFrame:
    latest_date = frame[date_column].max()
    return (frame[frame[date_column] == latest_date]
            .set_index("county_id").reindex(COUNTY_ORDER).reset_index())

def county_filter(frame: pd.DataFrame, county_id: str | None = None) -> pd.DataFrame:
    if county_id is None:
        return frame.copy()
    return frame[frame["county_id"] == county_id].copy()


def county_name(county_id: str) -> str:
    """Return a clean user-facing name while retaining IDs internally."""
    return COUNTIES[county_id]


def add_calendar_months(date, months: int) -> pd.Timestamp:
    """Add calendar months with year rollover and month-end handling."""
    source = pd.Timestamp(date)
    month_index = source.year * 12 + source.month - 1 + months
    year, month_zero_based = divmod(month_index, 12)
    month = month_zero_based + 1
    day = min(source.day, monthrange(year, month)[1])
    return pd.Timestamp(datetime(year, month, day))


def forecast_target_date(issue_date, horizon_months: int) -> pd.Timestamp:
    """Calculate a target date from the actual forecast issue date."""
    if horizon_months not in {1, 2, 3}:
        raise ValueError("Forecast horizon must be 1, 2 or 3 months")
    return add_calendar_months(issue_date, horizon_months)


def forecast_period_label(issue_date, horizon_months: int) -> str:
    """Return the prominent target period label, such as ``January 2027``."""
    return forecast_target_date(issue_date, horizon_months).strftime("%B %Y")


def forecast_lead_label(horizon_months: int) -> str:
    if horizon_months not in {1, 2, 3}:
        raise ValueError("Forecast horizon must be 1, 2 or 3 months")
    return f"{horizon_months} month{'s' if horizon_months != 1 else ''} ahead"


def forecast_periods(frame: pd.DataFrame) -> pd.DataFrame:
    """Add issue-date-derived labels to forecast or forward-DRI records."""
    result = frame.copy()
    issue_column = "forecast_issue_month" if "forecast_issue_month" in result else "issue_month"
    result["forecast_period"] = [
        forecast_period_label(issue, int(horizon))
        for issue, horizon in zip(result[issue_column], result["horizon_months"])
    ]
    result["lead_time"] = result["horizon_months"].map(forecast_lead_label)
    return result


def forecast_target_month(frame: pd.DataFrame, county_id: str | None, horizon_months: int) -> pd.Timestamp | None:
    """Resolve a county scope and horizon to its actual forecast target month."""
    matches = frame[
        frame["horizon_months"].eq(horizon_months)
    ]
    if county_id is not None:
        matches = matches[matches["county_id"].eq(county_id)]
    targets = matches["target_month"].dropna().dt.to_period("M").unique()
    if len(targets) != 1:
        return None
    return targets[0].to_timestamp()


def forecast_period_filter(frame: pd.DataFrame, county_id: str | None, target_month) -> pd.DataFrame:
    """Select records for one county or all counties and a target calendar month."""
    if target_month is None:
        return frame.iloc[0:0].copy()
    target_period = pd.Timestamp(target_month).to_period("M")
    selected = frame[frame["target_month"].dt.to_period("M").eq(target_period)]
    if county_id is not None:
        selected = selected[selected["county_id"].eq(county_id)]
    return selected.copy()

def boundary_geojson() -> dict[str, Any]:
    path = ARTIFACTS["boundaries"]
    if not path.is_file():
        raise FileNotFoundError(f"Boundary artifact is unavailable: {path}")
    geojson = json.loads(path.read_text(encoding="utf-8"))
    if geojson.get("type") != "FeatureCollection":
        raise ValueError("Boundary artifact must be a GeoJSON FeatureCollection")
    ids = {feature.get("properties", {}).get("shapeISO") for feature in geojson.get("features", [])}
    if not set(COUNTIES).issubset(ids):
        raise ValueError("Boundary artifact does not cover all six configured counties")
    return geojson

def csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8")

def excel_bytes(frame: pd.DataFrame) -> bytes:
    from io import BytesIO
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        frame.to_excel(writer, index=False, sheet_name="phase6_export")
    return output.getvalue()
