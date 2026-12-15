import pandas as pd
from pathlib import Path

from src.phase6.data import (COUNTIES, COUNTY_ORDER, ARTIFACTS, boundary_geojson,
                             county_filter, csv_bytes, excel_bytes, load_data,
                             latest_by_county, manifest_inventory, validate_frame)
from src.phase6.rules import advisories, alerts
from src.phase6.ui import map_figure


def test_phase6_artifacts_cover_six_counties_and_three_horizons():
    data = load_data()
    assert set(COUNTIES) == set(data["forecasts"].county_id)
    assert set(data["forecasts"].horizon_months) == {1, 2, 3}
    assert set(data["forward_dri"].horizon_months) == {1, 2, 3}
    assert len(data["forecasts"]) == 18
    assert len(data["forward_dri"]) == 18


def test_filter_and_latest_preserve_county_order_and_missing_values():
    data = load_data()
    latest = latest_by_county(data["historical_dri"], "date")
    assert list(latest.county_id) == COUNTY_ORDER
    assert len(county_filter(data["forward_dri"], "KE-43")) == 3
    assert data["historical_dri"].dri.isna().any()


def test_loader_validation_rejects_missing_columns_or_counties():
    data = load_data()["forecasts"].drop(columns=["model_id"])
    try:
        validate_frame(data, "forecasts")
    except ValueError as error:
        assert "model_id" in str(error)
    else:
        raise AssertionError("missing schema column was not rejected")


def test_advisories_and_alerts_are_deterministic_and_traceable():
    data = load_data()
    first = advisories(data["forward_dri"], data["historical_dri"])
    second = advisories(data["forward_dri"], data["historical_dri"])
    pd.testing.assert_frame_equal(first, second)
    assert set(first.county_id) == set(COUNTIES)
    assert set(alerts(data["forward_dri"], data["historical_dri"]).priority).issubset({"Watch", "Priority"})
    assert {"advisory", "rationale", "issue_date"}.issubset(first.columns)


def test_downloads_and_boundary_artifact_are_real_outputs():
    data = load_data()
    assert b"county_id" in csv_bytes(data["forward_dri"])
    assert excel_bytes(data["forward_dri"]).startswith(b"PK")
    geojson = boundary_geojson()
    assert geojson["type"] == "FeatureCollection"
    ids = {feature["properties"].get("shapeISO") for feature in geojson["features"]}
    assert set(COUNTIES).issubset(ids)

def test_manifest_inventory_reports_validated_phase_lineage():
    inventory = manifest_inventory()
    assert list(inventory.phase) == ["Phase 3", "Phase 4", "Phase 5"]
    assert set(inventory.source_classification) == {"SYNTHETIC"}
    assert inventory.synthetic_provenance.all()
    assert set(inventory.validation_status) == {"PASS"}

def test_map_figure_supports_installed_plotly_map_api():
    data = load_data()
    values = latest_by_county(data["historical_dri"], "date")
    figure = map_figure(boundary_geojson(), values, "dri", "DRI", "DRI")
    assert len(figure.data) == 1
    assert set(figure.data[0].locations) == set(COUNTIES)


def test_dashboard_navigation_has_six_primary_pages_and_secondary_reference_pages():
    app_source = Path("app.py").read_text(encoding="utf-8")
    primary_titles = [
        "Overview", "County Monitor", "Forecasts", "Risk Map",
        "Food Security", "Decision Support",
    ]
    secondary_titles = ["Downloads & Data", "About & Data Sources"]
    assert all(f'title="{title}"' in app_source for title in primary_titles)
    assert all(f'title="{title}"' in app_source for title in secondary_titles)
    assert 'title="Drought Risk Index"' not in app_source
    assert 'title="Risk monitoring and advisories"' not in app_source


def test_advisories_expose_triggering_outputs_for_decision_support():
    data = load_data()
    result = advisories(data["forward_dri"], data["historical_dri"])
    assert {
        "triggering_horizon", "triggering_dri", "triggering_classification",
        "issue_date", "rationale", "persistent_elevated",
    }.issubset(result.columns)
    assert set(result.triggering_horizon).issubset({"Current", "H1", "H2", "H3"})