"""Reusable Streamlit presentation helpers for the integrated DEWS application.

The helpers in this module deliberately stay at the presentation boundary.  The
Phase 3--5 artifacts remain the source of truth; this module only selects,
labels and visualises validated records for policymaker-facing pages.
"""
from __future__ import annotations

import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import pandas as pd

from .data import (COUNTIES, COUNTY_NAMES, COUNTY_ORDER, ARTIFACTS, boundary_geojson,
                   csv_bytes, excel_bytes, forecast_period_label, forecast_periods,
                   forecast_lead_label, load_data, latest_by_county)
from .rules import alerts, advisories

RISK_COLORS = {
    "Very Low": "#2e7d32", "Low": "#66a61e", "Moderate": "#d9a441",
    "High": "#e67e22", "Very High": "#b71c1c", "Unavailable": "#9aa4ad",
}
NAVY = "#102a43"
TEAL = "#237c86"
MUTED = "#5c6b76"

@st.cache_data(show_spinner=False)
def _cached_data():
    return load_data()


@st.cache_data(show_spinner=False)
def _cached_boundaries():
    return boundary_geojson()


def get_boundaries():
    """Load boundaries without hiding an unavailable map artifact."""
    try:
        return _cached_boundaries()
    except Exception as error:
        st.error(
            "The county boundary artifact is unavailable or invalid. "
            "The map cannot be rendered until the accepted GeoJSON is restored."
        )
        st.caption(f"Boundary detail: {type(error).__name__}: {error}")
        st.stop()


def get_data():
    """Load Phase 6 data with an application-level failure message.

    The loader remains strict: missing files, invalid manifests and schema
    mismatches are never replaced with zeroes or fabricated records.  This
    boundary keeps those failures understandable to a policymaker using the
    Streamlit application instead of exposing an unhandled traceback.
    """
    try:
        return _cached_data()
    except Exception as error:
        st.error(
            "Phase 6 analytical artifacts are unavailable or invalid. "
            "No substitute values were loaded; regenerate the accepted "
            "Phase 3–5 artifacts and manifests, then reload the application."
        )
        st.caption(f"Loader detail: {type(error).__name__}: {error}")
        st.stop()


def page(title: str, subtitle: str = "") -> None:
    st.set_page_config(page_title=f"{title} | Kenya ASAL DEWS", page_icon="🌍", layout="wide")
    st.markdown(f"""<style>
    :root {{ --dews-navy: {NAVY}; --dews-teal: {TEAL}; --dews-muted: {MUTED}; }}
    .block-container {{max-width: 1450px; padding-top: 1.2rem; padding-bottom: 3rem;}}
    [data-testid="stSidebar"] {{background: var(--dews-navy); border-right: 0;}}
    [data-testid="stSidebar"] * {{color: #f4f8fb;}}
    [data-testid="stSidebar"] [data-baseweb="select"] * {{color: #102a43;}}
    [data-testid="stSidebar"] hr {{border-color: rgba(255,255,255,.18);}}
    [data-testid="stMetricValue"] {{font-size: 1.55rem; color: var(--dews-navy);}}
    [data-testid="stMetricLabel"] {{color: var(--dews-muted);}}
    .dews-kicker {{color: var(--dews-teal); font-size: .76rem; font-weight: 700;
                    letter-spacing: .1em; text-transform: uppercase; margin-bottom: .2rem;}}
    .dews-summary {{background: #f3f8fa; border: 1px solid #dce8ed; border-left: 4px solid var(--dews-teal);
                    border-radius: 12px; padding: .85rem 1rem; margin: .5rem 0 1rem;}}
    .dews-card {{background: #fff; border: 1px solid #e1e8ed; border-radius: 14px;
                 padding: 1rem 1.1rem; box-shadow: 0 3px 12px rgba(16,42,67,.06);}}
    .dews-card h3 {{margin: 0 0 .4rem; color: var(--dews-navy); font-size: 1.05rem;}}
    .dews-card .value {{font-size: 1.55rem; font-weight: 700; color: var(--dews-navy);}}
    .dews-card .detail {{color: var(--dews-muted); font-size: .83rem; margin-top: .3rem;}}
    .dews-muted {{color: var(--dews-muted); font-size: .88rem;}}
    </style>""", unsafe_allow_html=True)
    st.markdown('<div class="dews-kicker">Kenya ASAL drought early warning system</div>', unsafe_allow_html=True)
    st.title(title)
    if subtitle:
        st.caption(subtitle)
    st.caption("Monitor • Understand • Act")

def disclosure() -> None:
    """Retained as a compatibility no-op; limitations are handled separately."""
    return None

def metric_row(values: list[tuple[str, object, str | None]]) -> None:
    cols = st.columns(len(values))
    for col, (label, value, help_text) in zip(cols, values):
        col.metric(label, value, help=help_text)

def risk_table(frame, value_columns=None):
    value_columns = value_columns or ["county_name", "dri_risk_category", "dri"]
    view = frame[value_columns].copy()
    if "dri" in view:
        view["dri"] = view["dri"].round(1)
    view = view.rename(columns={
        "county_name": "County", "dri_risk_category": "Overall drought risk",
        "dri": "Overall risk score", "component_availability": "Data availability",
    })
    st.dataframe(view, use_container_width=True, hide_index=True)

def risk_figure(frame, category_column="dri_risk_category", value_column="dri", title="Risk by county"):
    chart = frame.copy()
    chart[value_column] = chart[value_column].round(2)
    fig = px.bar(chart, x="county_name", y=value_column, color=category_column,
                 color_discrete_map=RISK_COLORS, title=title,
                 labels={value_column: "Overall drought risk score", "county_name": "County", category_column: "Risk class"})
    fig.update_layout(
        legend_title_text="Risk class", margin=dict(l=10, r=10, t=55, b=10),
        height=360, plot_bgcolor="white", paper_bgcolor="white",
    )
    return fig

def forecast_probability_figure(frame, title="Drought probability by forecast horizon"):
    chart = frame.copy()
    chart = forecast_periods(chart)
    fig = px.bar(chart, x="county_name", y="predicted_drought_probability", color="forecast_period",
                 barmode="group", range_y=[0, 1], title=title,
                 color_discrete_sequence=["#197c86", "#4d9eaa", "#9bcbd0"],
                 labels={"predicted_drought_probability": "Likelihood of drought", "county_name": "County", "forecast_period": "Forecast period"})
    fig.update_layout(height=390, plot_bgcolor="white", paper_bgcolor="white", margin=dict(l=10, r=10, t=55, b=10))
    return fig

def forward_dri_figure(frame, title="Forward DRI by forecast horizon"):
    chart = frame.copy()
    chart = forecast_periods(chart)
    fig = px.line(chart.sort_values("horizon_months"), x="forecast_period", y="dri", color="county_name",
                  markers=True, title=title, labels={"forecast_period": "Forecast period", "dri": "Overall drought risk"})
    fig.update_layout(height=360, plot_bgcolor="white", paper_bgcolor="white", margin=dict(l=10, r=10, t=55, b=10))
    return fig

def historical_figure(frame, title="Historical drought indicators"):
    long = frame.melt(id_vars=["date"], value_vars=["spi_3m", "spi_6m"],
                      var_name="indicator", value_name="SPI")
    long["indicator"] = long["indicator"].map({"spi_3m": "Rainfall conditions over 3 months", "spi_6m": "Rainfall conditions over 6 months"})
    fig = px.line(long, x="date", y="SPI", color="indicator", title=title,
                  labels={"date": "Month", "SPI": "Rainfall condition", "indicator": "Measure"})
    fig.update_layout(height=390, plot_bgcolor="white", paper_bgcolor="white", margin=dict(l=10, r=10, t=55, b=10))
    return fig

def county_history_figure(features, historical, title="Historical SPI and DRI"):
    """Show historical SPI and DRI with separate axes so scores are not conflated."""
    spi = features[["date", "spi_3m", "spi_6m"]].sort_values("date")
    dri = historical[["date", "dri"]].sort_values("date")
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=spi.date, y=spi.spi_3m, name="Rainfall conditions over 3 months", mode="lines", line=dict(color="#197c86"), connectgaps=False))
    fig.add_trace(go.Scatter(x=spi.date, y=spi.spi_6m, name="Rainfall conditions over 6 months", mode="lines", line=dict(color="#77b7bf"), connectgaps=False))
    fig.add_trace(go.Scatter(x=dri.date, y=dri.dri, name="Overall drought risk", mode="lines", yaxis="y2", line=dict(color="#b71c1c", width=2), connectgaps=False))
    fig.update_layout(title=title, height=400, plot_bgcolor="white", paper_bgcolor="white",
                      margin=dict(l=10, r=10, t=55, b=10), yaxis=dict(title="Rainfall conditions"),
                      yaxis2=dict(title="Overall drought risk", overlaying="y", side="right", range=[0, 100]),
                      legend=dict(orientation="h", y=1.08))
    return fig

def map_figure(boundaries, values, value_column, title, legend_title):
    geo = boundaries.copy()
    for feature in geo.get("features", []):
        props = feature.setdefault("properties", {})
        props["county_id"] = props.get("shapeISO") or props.get("county_id")
    display_values = forecast_periods(values) if "horizon_months" in values.columns else values.copy()
    optional_columns = [column for column in ("dri_risk_category", "forecast_period", "target_month") if column in display_values.columns]
    chart = display_values[["county_id", "county_name", value_column] + optional_columns].copy()
    # Plotly 6 renamed the Mapbox helper to ``choropleth_map``.  Keep the
    # Mapbox fallback for older environments without changing the visual
    # contract of the application.
    map_function = getattr(px, "choropleth_map", None) or px.choropleth_mapbox
    map_options = {
        "geojson": geo, "locations": "county_id",
        "featureidkey": "properties.county_id", "color": value_column,
        "hover_name": "county_name",
        "hover_data": {value_column: ":.2f", **{column: True for column in optional_columns}},
        "center": {"lat": 1.2, "lon": 38.0}, "zoom": 4.5,
        "title": title, "labels": {value_column: legend_title},
    }
    if map_function is px.choropleth_map:
        map_options["map_style"] = "carto-positron"
    else:
        map_options["mapbox_style"] = "carto-positron"
    fig = map_function(chart, **map_options)
    fig.update_layout(margin=dict(l=0, r=0, t=55, b=0), height=520)
    return fig

def download_pair(label: str, frame, filename: str) -> None:
    left, right = st.columns(2)
    left.download_button(f"Download {label} CSV", csv_bytes(frame), f"{filename}.csv", "text/csv", use_container_width=True)
    right.download_button(f"Download {label} Excel", excel_bytes(frame), f"{filename}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True)

def sidebar_filters(data):
    st.sidebar.header("Explore the system")
    county_options = ["All counties"] + COUNTY_NAMES
    stored_county = st.session_state.get("selected_county_id")
    default_county = COUNTIES.get(stored_county, "All counties")
    county = st.sidebar.selectbox("County", county_options, index=county_options.index(default_county), key="global_county_filter")
    county_id = None if county == "All counties" else next(code for code, name in COUNTIES.items() if name == county)
    if county_id:
        st.session_state.selected_county_id = county_id
    issue = data["forecasts"]["issue_month"].max()
    horizon = st.sidebar.selectbox(
        "Forecast period", [1, 2, 3],
        format_func=lambda n: f"{forecast_period_label(issue, n)} — {forecast_lead_label(n)}",
        key="global_horizon_filter",
    )
    return county_id, horizon

def data_status(data):
    latest = data["forecasts"]["issue_month"].max().strftime("%Y-%m")
    st.sidebar.caption(f"Forecast updated: {latest}")

def issue_dates(data) -> tuple[str, str]:
    issue = data["forecasts"]["issue_month"].max().strftime("%d %b %Y")
    reference = data["historical_dri"]["date"].max().strftime("%d %b %Y")
    return issue, reference

def status_summary(data) -> str:
    latest = latest_by_county(data["historical_dri"], "date")
    elevated = int(latest.dri_risk_category.isin({"High", "Very High"}).sum())
    unavailable = int(latest.dri.isna().sum())
    if unavailable:
        return f"{elevated} of {len(COUNTIES)} counties currently have elevated overall risk. {unavailable} latest risk record(s) are unavailable and are not treated as zero."
    return f"{elevated} of {len(COUNTIES)} counties currently have elevated overall risk based on the latest historical record."


def rainfall_trend_figure(data, title="Rainfall conditions over time"):
    """Show national rainfall-condition signals without replacing missing values."""
    frame = data["features"][["date", "spi_3m", "spi_6m"]].groupby("date", as_index=False).mean(numeric_only=True)
    return historical_figure(frame, title)


def forecast_cards(data, county_id: str | None = None) -> None:
    """Render three independent forecast cards using actual issue dates."""
    forecasts = data["forecasts"] if county_id is None else data["forecasts"].query("county_id == @county_id")
    forward = data["forward_dri"] if county_id is None else data["forward_dri"].query("county_id == @county_id")
    issue = forecasts["issue_month"].max()
    cols = st.columns(3)
    for col, horizon in zip(cols, (1, 2, 3)):
        probability = forecasts.loc[forecasts.horizon_months == horizon, "predicted_drought_probability"].mean()
        dri = forward.loc[forward.horizon_months == horizon, "dri"].mean()
        classifications = forward.loc[forward.horizon_months == horizon, "dri_risk_category"].dropna()
        classification = classifications.iloc[0] if len(classifications) == 1 else "Multiple county risks"
        period = forecast_period_label(issue, horizon)
        with col:
            st.markdown(
                f'<div class="dews-card"><h3>{period}</h3>'
                f'<div class="detail">{forecast_lead_label(horizon)}</div>'
                f'<div class="value">{probability:.0%}</div>'
                f'<div class="detail">Likelihood of drought</div>'
                f'<div class="detail"><strong>{classification}</strong> overall risk'
                f' • Forward score {"Unavailable" if pd.isna(dri) else f"{dri:.1f}"}</div></div>',
                unsafe_allow_html=True,
            )

def render_overview(data) -> None:
    """Render a concise, decision-oriented national landing page."""
    historical = latest_by_county(data["historical_dri"], "date")
    forward = data["forward_dri"]
    alert_rows = alerts(forward, data["historical_dri"])
    issue, reference = issue_dates(data)
    st.markdown(f'<div class="dews-summary"><strong>National risk position</strong><br>{status_summary(data)} Review the forward outlook before allocating preparedness support.</div>', unsafe_allow_html=True)
    metric_row([
        ("Counties covered", len(COUNTIES), "Configured ASAL counties"),
        ("Current elevated risk", int(historical.dri_risk_category.isin({"High", "Very High"}).sum()), "Latest overall drought risk"),
        (forecast_period_label(forward.forecast_issue_month.max(), 1) + " elevated risk", int(forward[forward.horizon_months == 1].dri_risk_category.isin({"High", "Very High"}).sum()), "Forward overall drought risk"),
        ("Priority / watch signals", len(alert_rows), "Current decision-support signals"),
    ])
    left, right = st.columns([1.05, 1.35])
    with left:
        st.subheader("Current county risk")
        risk_table(historical, ["county_name", "dri_risk_category", "dri", "component_availability"])
    with right:
        st.subheader("ASAL risk map")
        st.plotly_chart(map_figure(get_boundaries(), historical, "dri", "Latest overall drought risk", "Overall drought risk"), use_container_width=True)
    st.subheader("Rainfall conditions")
    st.plotly_chart(rainfall_trend_figure(data), use_container_width=True)
    st.subheader("National forecast summary")
    forecast_cards(data)
    st.plotly_chart(forecast_probability_figure(data["forecasts"]), use_container_width=True)
    st.caption("Likelihood of drought and overall drought risk are separate measures; neither is a rainfall-condition forecast.")
    st.subheader("Key signals and advisories")
    rows = alert_rows if not alert_rows.empty else advisories(forward, data["historical_dri"])
    st.dataframe(rows[["county_name", "priority", "advisory", "issue_date"]].rename(columns={"county_name": "County", "priority": "Priority", "advisory": "Recommended action", "issue_date": "Forecast updated"}), use_container_width=True, hide_index=True)
    st.subheader("Recommended actions")
    st.markdown("Review priority counties first, compare the forecast periods above, and use County Monitor for the underlying rainfall, food-security and vulnerability context.")
    download_pair("national summary", historical.merge(forward, on="county_id", suffixes=("_current", "_forecast")), "dews_national_summary")
    st.caption(f"Historical reference: {reference} • Forecast issue date: {issue}")
