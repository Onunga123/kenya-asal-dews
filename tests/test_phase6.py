import hashlib
import pandas as pd
import plotly.io as pio
from pathlib import Path
from shapely.geometry import shape

from src.phase6.data import (COUNTIES, COUNTY_NAMES, COUNTY_ORDER, ARTIFACTS, boundary_geojson,
                             add_calendar_months, county_filter, csv_bytes,
                             excel_bytes,
                             forecast_period_filter, forecast_period_label, forecast_periods,
                             forecast_target_month, load_data,
                             latest_by_county, manifest_inventory, validate_frame)
from src.phase6.rules import advisories, alerts
from src.phase6.ui import RISK_COLORS, _forecast_summary, get_boundaries, map_figure, risk_figure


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


def test_county_filter_keeps_all_counties_as_all_counties():
    data = load_data()
    all_counties = county_filter(data["historical_dri"], None)
    assert set(all_counties.county_id) == set(COUNTIES)
    assert all_counties.county_id.nunique() == 6

    explicit = "KE-25"
    assert county_filter(data["historical_dri"], explicit).county_id.unique().tolist() == [explicit]


def test_county_forecast_period_selection_uses_actual_target_month():
    data = load_data()
    for horizon, expected_month in ((1, "2027-01-01"), (2, "2027-02-01"), (3, "2027-03-01")):
        target = forecast_target_month(data["forward_dri"], "KE-43", horizon)
        assert target == pd.Timestamp(expected_month)
        selected = forecast_period_filter(data["forward_dri"], "KE-43", target)
        assert len(selected) == 1
        assert selected.iloc[0].target_month.to_period("M") == target.to_period("M")
        assert selected.iloc[0].horizon_months == horizon

    target = forecast_target_month(data["forward_dri"], None, 2)
    selected = forecast_period_filter(data["forward_dri"], None, target)
    assert selected.county_id.nunique() == 6
    assert selected.horizon_months.eq(2).all()


def test_county_advisory_period_filter_keeps_only_applicable_period():
    data = load_data()
    county_forward = data["forward_dri"].query("county_id == 'KE-43'")
    county_historical = data["historical_dri"].query("county_id == 'KE-43'")
    all_periods = advisories(county_forward, county_historical)
    selected = advisories(
        county_forward,
        county_historical,
        target_month=pd.Timestamp("2027-03-01"),
    )
    assert len(selected) == len(all_periods)
    assert selected["county_id"].eq("KE-43").all()
    assert bool(selected.iloc[0]["persistent_elevated"]) is True

    unavailable = advisories(
        county_forward,
        county_historical,
        target_month=pd.Timestamp("2030-01-01"),
    )
    assert unavailable.empty

    routine_forward = data["forward_dri"].query("county_id == 'KE-25'")
    routine_historical = data["historical_dri"].query("county_id == 'KE-25'")
    routine = advisories(
        routine_forward,
        routine_historical,
        target_month=pd.Timestamp("2027-02-01"),
    )
    assert routine.iloc[0]["triggering_period"] == "Current conditions"
    assert routine.iloc[0]["triggering_horizon"] == "Current"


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
    figure = map_figure(get_boundaries(), values, "dri", "DRI", "DRI")
    assert len(figure.data) == 1
    locations = set(figure.data[0].locations)
    assert locations == set(COUNTIES)
    assert figure.data[0].hovertemplate == "%{text}<extra></extra>"
    assert list(figure.data[0].colorbar.ticktext) == list(RISK_COLORS)
    assert len(figure.data[0].geojson["features"]) == 6


def test_map_geometry_is_six_counties_valid_and_source_is_unchanged():
    source_path = ARTIFACTS["boundaries"]
    source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
    boundaries = get_boundaries()
    expected_ids = set(COUNTIES)
    features = boundaries["features"]

    assert len(features) == 6
    assert {feature["properties"]["shapeISO"] for feature in features} == expected_ids
    assert all(feature["geometry"]["type"] in {"Polygon", "MultiPolygon"} for feature in features)
    assert all(shape(feature["geometry"]).is_valid for feature in features)

    values = latest_by_county(load_data()["historical_dri"], "date")
    figure = map_figure(boundaries, values, "dri", "DRI", "DRI")
    rendered_ids = {
        feature["properties"]["county_id"]
        for feature in figure.data[0].geojson["features"]
    }
    assert rendered_ids == expected_ids
    assert hashlib.sha256(source_path.read_bytes()).hexdigest() == source_hash


def test_map_figure_preserves_categories_hover_and_payload_budget_for_forecast():
    data = load_data()
    values = data["forward_dri"].query("horizon_months == 1")
    figure = map_figure(get_boundaries(), values, "dri", "Forecast DRI", "Overall risk score")
    trace = figure.data[0]

    assert len(figure.data) == 1
    assert set(trace.locations) == set(COUNTIES)
    assert all("County:" in text and "Risk level:" in text for text in trace.text)
    assert all("Forecast period: January 2027" in text for text in trace.text)
    assert list(trace.colorbar.ticktext) == list(RISK_COLORS)
    assert len(pio.to_json(figure, engine="json").encode("utf-8")) < 5 * 1024 * 1024


def test_map_cache_key_changes_for_forecast_values_and_titles():
    data = load_data()
    boundaries = get_boundaries()
    historical = latest_by_county(data["historical_dri"], "date")
    forecast_h1 = data["forward_dri"].query("horizon_months == 1")

    historical_figure = map_figure(boundaries, historical, "dri", "Historical", "DRI")
    forecast_figure = map_figure(boundaries, forecast_h1, "dri", "Forecast", "DRI")
    renamed_figure = map_figure(boundaries, forecast_h1, "dri", "Renamed", "DRI")

    assert historical_figure.layout.title.text == "Historical"
    assert forecast_figure.layout.title.text == "Forecast"
    assert renamed_figure.layout.title.text == "Renamed"
    assert list(historical_figure.data[0].text) != list(forecast_figure.data[0].text)


def test_risk_figure_is_horizontal_and_contains_all_counties():
    data = load_data()
    figure = risk_figure(latest_by_county(data["historical_dri"], "date"))
    assert figure.data[0].orientation == "h"
    counties = {county for trace in figure.data for county in trace.y}
    assert counties == set(COUNTY_NAMES)


def test_dashboard_navigation_has_exactly_six_primary_pages():
    app_source = Path("app.py").read_text(encoding="utf-8")
    primary_titles = [
        "Overview", "County Monitor", "Forecasts", "Risk Map",
        "Food Security", "Decision Support",
    ]
    assert all(f'title="{title}"' in app_source for title in primary_titles)
    assert 'title="Downloads & Data"' not in app_source
    assert 'title="About & Data Sources"' not in app_source
    assert 'title="Drought Risk Index"' not in app_source
    assert 'title="Risk monitoring and advisories"' not in app_source


def test_advisories_expose_triggering_outputs_for_decision_support():
    data = load_data()
    result = advisories(data["forward_dri"], data["historical_dri"])
    assert {
        "triggering_horizon", "triggering_period", "triggering_dri", "triggering_classification",
        "issue_date", "rationale", "persistent_elevated",
    }.issubset(result.columns)
    assert set(result.triggering_horizon).issubset({"Current", "H1", "H2", "H3"})


def test_forecast_period_labels_cover_all_months_and_year_boundaries():
    expected = {
        1: ["February 2027", "March 2027", "April 2027"],
        2: ["March 2027", "April 2027", "May 2027"],
        3: ["April 2027", "May 2027", "June 2027"],
        4: ["May 2027", "June 2027", "July 2027"],
        5: ["June 2027", "July 2027", "August 2027"],
        6: ["July 2027", "August 2027", "September 2027"],
        7: ["August 2027", "September 2027", "October 2027"],
        8: ["September 2027", "October 2027", "November 2027"],
        9: ["October 2027", "November 2027", "December 2027"],
        10: ["November 2027", "December 2027", "January 2028"],
        11: ["December 2027", "January 2028", "February 2028"],
        12: ["January 2028", "February 2028", "March 2028"],
    }
    for month, labels in expected.items():
        issue = f"2027-{month:02d}-01"
        assert [forecast_period_label(issue, horizon) for horizon in (1, 2, 3)] == labels


def test_calendar_month_end_and_leap_year_arithmetic():
    assert add_calendar_months("2027-01-31", 1) == pd.Timestamp("2027-02-28")
    assert add_calendar_months("2028-01-31", 1) == pd.Timestamp("2028-02-29")
    assert add_calendar_months("2027-12-01", 3) == pd.Timestamp("2028-03-01")


def test_forecast_period_labels_derive_from_loaded_issue_date_and_preserve_records():
    data = load_data()
    view = forecast_periods(data["forecasts"])
    issue = data["forecasts"]["issue_month"].max()
    assert set(view["forecast_period"]) == {"January 2027", "February 2027", "March 2027"}
    for horizon in (1, 2, 3):
        rows = view[view["horizon_months"] == horizon]
        assert rows["forecast_period"].eq(forecast_period_label(issue, horizon)).all()
        assert rows["target_month"].eq(rows["target_month"].iloc[0]).all()
    assert len(view) == 18
    assert set(view["county_name"]) == set(COUNTY_NAMES)


def test_overview_forecast_summary_keeps_probability_and_forward_score_separate():
    data = load_data()
    summary = _forecast_summary(data)
    assert list(summary["Forecast period"]) == ["January 2027", "February 2027", "March 2027"]
    assert list(summary.columns) == ["Forecast period", "Likelihood of drought", "Overall risk score"]
    assert all(summary["Likelihood of drought"].str.endswith("%"))
    assert all(summary["Overall risk score"].str.endswith(" / 100"))


def test_forecast_elevated_count_is_distinct_counties():
    data = load_data()
    h1 = data["forward_dri"].query("horizon_months == 1")
    expected = h1.loc[h1["dri_risk_category"].isin({"High", "Very High"}), "county_id"].nunique()
    assert expected == 4


def test_shared_table_usage_has_no_streamlit_dataframe_grids():
    page_sources = "\n".join(
        Path(path).read_text(encoding="utf-8")
        for path in [
            "pages/01_Overview.py", "pages/02_County.py", "pages/03_Forecast.py",
            "pages/04_RiskIndex.py", "pages/05_FoodSecurity.py", "pages/06_Data.py",
            "pages/08_Map.py", "pages/09_Alerts.py",
        ]
    )
    assert "st.dataframe(" not in page_sources
    ui_source = Path("src/phase6/ui.py").read_text(encoding="utf-8")
    assert "table-layout: fixed" in ui_source
    assert "data-label" in ui_source


def test_visible_page_sources_use_clean_labels_and_no_prototype_language():
    page_sources = "\n".join(Path(path).read_text(encoding="utf-8") for path in [
        "pages/01_Overview.py", "pages/02_County.py", "pages/03_Forecast.py",
        "pages/05_FoodSecurity.py", "pages/08_Map.py", "pages/09_Alerts.py",
    ])
    assert "Synthetic-data disclosure" not in page_sources
    assert "prototype" not in page_sources.lower()
    assert "({code})" not in page_sources


def test_forecast_display_sorting_keeps_internal_horizon_out_of_visible_columns():
    data = load_data()
    county_forward = data["forward_dri"].query("county_id == 'KE-43'")
    county_view = forecast_periods(county_forward).sort_values("horizon_months")
    county_display = county_view[["forecast_period", "lead_time", "dri", "dri_risk_category"]]
    assert county_display["forecast_period"].tolist() == ["January 2027", "February 2027", "March 2027"]
    assert "horizon_months" not in county_display.columns

    elevated = data["forward_dri"][data["forward_dri"]["dri_risk_category"].isin({"High", "Very High"})]
    signal_view = forecast_periods(elevated).sort_values(["county_name", "horizon_months"])
    signal_display = signal_view[["county_name", "forecast_period", "dri"]]
    period_order = {"January 2027": 1, "February 2027": 2, "March 2027": 3}
    for _, county_rows in signal_display.groupby("county_name", sort=False):
        assert county_rows["forecast_period"].map(period_order).is_monotonic_increasing
    assert "horizon_months" not in signal_display.columns