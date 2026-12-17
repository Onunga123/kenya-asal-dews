"""Reusable Streamlit presentation helpers for the integrated DEWS application.

The helpers in this module deliberately stay at the presentation boundary.  The
Phase 3--5 artifacts remain the source of truth; this module only selects,
labels and visualises validated records for policymaker-facing pages.
"""
from __future__ import annotations

from html import escape

import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import pandas as pd

from .data import (COUNTIES, COUNTY_NAMES, COUNTY_ORDER, ARTIFACTS, boundary_geojson,
                   csv_bytes, excel_bytes, forecast_period_label, forecast_periods,
                   load_data, latest_by_county)
from .rules import ELEVATED, alerts, advisories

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
    boundaries = boundary_geojson()
    county_ids = set(COUNTIES)
    return {
        **boundaries,
        "features": [
            feature for feature in boundaries.get("features", [])
            if feature.get("properties", {}).get("shapeISO") in county_ids
        ],
    }


def get_boundaries():
    """Load boundaries without hiding an unavailable map artifact."""
    try:
        return _cached_boundaries()
    except Exception as error:
        st.error("County boundaries are unavailable, so the map cannot be displayed. Please contact the system administrator.")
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
        st.error("Dashboard data is unavailable or invalid. No substitute values were loaded; please contact the system administrator.")
        st.stop()


def page(title: str, subtitle: str = "", tagline: str = "MONITOR • UNDERSTAND • ACT") -> None:
    st.set_page_config(page_title=f"{title} | Kenya ASAL DEWS", page_icon="🌍", layout="wide")
    st.markdown(f"""<style>
    :root {{ --dews-navy: {NAVY}; --dews-teal: {TEAL}; --dews-muted: {MUTED}; }}
    .block-container {{max-width: 1450px; padding-top: 1.1rem; padding-bottom: 3rem;}}
    [data-testid="stSidebar"] {{background: var(--dews-navy); border-right: 0;}}
    [data-testid="stSidebar"] * {{color: #f4f8fb;}}
    [data-testid="stSidebar"] [data-baseweb="select"] * {{color: #102a43;}}
    [data-testid="stSidebar"] hr {{border-color: rgba(255,255,255,.18);}}
    [data-testid="stSidebar"] label {{font-size: .82rem; font-weight: 700;}}
    [data-baseweb="select"] > div, [data-baseweb="input"] > div,
    [data-testid="stDateInput"] input {{background: #fff; color: #102a43; border-color: #b8c8d1;}}
    [data-testid="stSidebar"] [data-testid="stSelectbox"] [data-baseweb="select"] > div {{
        min-height: 2.5rem; background: #fff !important; border: 1px solid #b8c8d1 !important;
        border-radius: 8px; color: #102a43 !important; padding: 0 .15rem;
    }}
    [data-testid="stSidebar"] [data-testid="stSelectbox"] [data-baseweb="select"] * {{
        color: #102a43 !important;
    }}
    [data-testid="stSidebar"] [data-testid="stSelectbox"] [data-baseweb="select"] > div > div:first-child > div,
    [data-testid="stSidebar"] [data-testid="stSelectbox"] [data-baseweb="select"] [role="combobox"],
    [data-testid="stSidebar"] [data-testid="stSelectbox"] [data-baseweb="select"] [class*="singleValue"],
    [data-testid="stSidebar"] [data-testid="stSelectbox"] [data-baseweb="select"] [class*="ValueContainer"] {{
        color: #102a43 !important;
        opacity: 1 !important;
        -webkit-text-fill-color: #102a43 !important;
    }}
    [data-testid="stSidebar"] [data-testid="stSelectbox"] button[aria-label="Open"] svg {{
        color: #38566b !important;
        fill: #38566b !important;
    }}
    [data-testid="stSidebar"] [data-testid="stSelectbox"] input[role="combobox"] {{
        color: #102a43 !important;
        opacity: 1 !important;
        -webkit-text-fill-color: #102a43 !important;
    }}
    [data-testid="stSidebar"] [data-testid="stSelectbox"] [data-baseweb="select"] > div:hover {{
        border-color: #6d8b9b !important; background: #f8fbfc !important;
    }}
    [data-testid="stSidebar"] [data-testid="stSelectbox"] [data-baseweb="select"] > div:focus-within,
    [data-testid="stSidebar"] [data-testid="stSelectbox"] [data-baseweb="select"] [aria-haspopup="listbox"]:focus {{
        border-color: var(--dews-teal) !important; box-shadow: 0 0 0 2px rgba(35,124,134,.22) !important;
    }}
    [data-baseweb="select"] > div:focus-within, [data-baseweb="input"] > div:focus-within,
    [data-testid="stDateInput"] input:focus {{border-color: var(--dews-teal); box-shadow: 0 0 0 2px rgba(35,124,134,.18);}}
    [data-baseweb="select"] svg {{fill: #38566b;}}
    [data-baseweb="popover"] [role="option"], [data-baseweb="menu"] li {{color: #102a43 !important; background: #fff;}}
    [data-baseweb="popover"] [role="option"]:hover, [data-baseweb="menu"] li:hover {{background: #e8f3f5 !important; color: #102a43 !important;}}
    [data-testid="stSelectbox"] label, [data-testid="stMultiSelect"] label,
    [data-testid="stRadio"] label {{color: var(--dews-navy); font-weight: 700;}}
    [data-testid="stMetricValue"] {{font-size: 1.55rem; color: var(--dews-navy);}}
    [data-testid="stMetricLabel"] {{color: var(--dews-muted);}}
    .dews-kicker {{color: var(--dews-teal); font-size: .76rem; font-weight: 700;
                    letter-spacing: .1em; text-transform: uppercase; margin-bottom: .2rem;}}
    .dews-summary {{background: #f3f8fa; border: 1px solid #dce8ed; border-left: 4px solid var(--dews-teal);
                    border-radius: 12px; padding: .85rem 1rem; margin: .5rem 0 1rem;}}
    .dews-card {{background: #fff; border: 1px solid #e1e8ed; border-radius: 12px;
                 padding: 1rem 1.1rem; box-shadow: 0 2px 8px rgba(16,42,67,.05);}}
    .dews-card h3 {{margin: 0 0 .4rem; color: var(--dews-navy); font-size: 1.05rem;}}
    .dews-card .value {{font-size: 1.55rem; font-weight: 700; color: var(--dews-navy);}}
    .dews-card .detail {{color: var(--dews-muted); font-size: .83rem; margin-top: .3rem;}}
    .dews-muted {{color: var(--dews-muted); font-size: .88rem;}}
    .dews-table-wrap {{width: 100%; max-width: 100%; border: 1px solid #e1e8ed; border-radius: 10px; background: #fff;}}
    .dews-table {{width: 100%; max-width: 100%; table-layout: fixed; border-collapse: collapse; font-size: .82rem; color: #243b53;}}
    .dews-table th {{background: #f3f7f9; color: var(--dews-navy); font-weight: 700; text-align: left; line-height: 1.25;}}
    .dews-table th, .dews-table td {{padding: .62rem .68rem; border-bottom: 1px solid #e8eef1; vertical-align: top; overflow-wrap: anywhere; word-break: break-word; white-space: normal;}}
    .dews-table tr:last-child td {{border-bottom: 0;}}
    .dews-table .numeric {{text-align: right; font-variant-numeric: tabular-nums;}}
    .dews-risk-legend {{display: flex; flex-wrap: wrap; gap: .45rem .9rem; margin: -.4rem 0 .8rem; color: var(--dews-muted); font-size: .78rem;}}
    .dews-risk-legend span {{display: inline-flex; align-items: center; gap: .3rem;}}
    .dews-risk-legend i {{width: .65rem; height: .65rem; border-radius: 50%; display: inline-block;}}
    .dews-advisory {{border-left: 3px solid var(--dews-teal); padding-left: .8rem; margin: .15rem 0 .85rem;}}
    .dews-advisory.priority {{border-left-color: #b71c1c;}}
    .dews-advisory h4 {{margin: 0; color: var(--dews-navy); font-size: .98rem;}}
    .dews-advisory p {{margin: .2rem 0 0; color: var(--dews-muted); font-size: .86rem;}}
    .dews-overview-hero {{background: linear-gradient(135deg, #f3f8fa 0%, #ffffff 72%); border: 1px solid #dce8ed;
                         border-radius: 16px; padding: 1.25rem 1.35rem 1.35rem; margin: .7rem 0 1.25rem;}}
    .dews-overview-hero h2 {{margin: 0; color: var(--dews-navy); font-size: 1.35rem;}}
    .dews-overview-number {{color: var(--dews-navy); font-size: clamp(3rem, 8vw, 5.4rem); font-weight: 800;
                           line-height: .95; letter-spacing: -.05em; margin: .55rem 0 .35rem;}}
    .dews-overview-label {{color: var(--dews-muted); font-size: 1.02rem; font-weight: 600;}}
    .dews-county-list {{display: flex; flex-wrap: wrap; gap: .4rem; margin-top: .85rem;}}
    .dews-county-chip {{background: #e8f3f5; border: 1px solid #cbe2e6; border-radius: 999px; color: var(--dews-navy);
                       display: inline-block; font-size: .84rem; font-weight: 700; padding: .28rem .65rem;}}
    .dews-empty {{background: #f7fafb; border: 1px dashed #c9d9df; border-radius: 10px; color: var(--dews-muted);
                  margin-top: .75rem; padding: .7rem .8rem;}}
    .dews-outlook {{background: #fff; border: 1px solid #e1e8ed; border-radius: 16px; overflow: hidden;
                    box-shadow: 0 2px 8px rgba(16,42,67,.05); display: grid; grid-template-columns: repeat(3, 1fr);}}
    .dews-outlook-period {{padding: 1.05rem 1rem 1.15rem; min-width: 0; position: relative;}}
    .dews-outlook-period + .dews-outlook-period {{border-left: 1px solid #e6eef1;}}
    .dews-outlook-month {{color: var(--dews-teal); font-size: .88rem; font-weight: 800; letter-spacing: .02em;}}
    .dews-outlook-number {{color: var(--dews-navy); font-size: clamp(2.35rem, 5vw, 3.8rem); font-weight: 800;
                          line-height: 1; margin: .65rem 0 .15rem;}}
    .dews-outlook-label {{color: var(--dews-muted); font-size: .82rem; font-weight: 700;}}
    .dews-outlook-track {{background: #e8eef1; border-radius: 99px; height: .42rem; margin: .8rem 0 .75rem; overflow: hidden;}}
    .dews-outlook-fill {{background: linear-gradient(90deg, #237c86, #66aeb4); border-radius: inherit; height: 100%;}}
    .dews-outlook-empty {{color: var(--dews-muted); font-size: .8rem; margin-top: .65rem;}}
    .dews-outlook-counties {{color: #334e68; font-size: .82rem; line-height: 1.5;}}
    @media (max-width: 760px) {{
        .dews-outlook {{grid-template-columns: 1fr;}}
        .dews-outlook-period + .dews-outlook-period {{border-left: 0; border-top: 1px solid #e6eef1;}}
    }}
    @media (max-width: 760px) {{
        .block-container {{padding-left: .8rem; padding-right: .8rem;}}
        .dews-table-wrap {{border: 0; background: transparent; overflow: visible;}}
        .dews-table, .dews-table thead, .dews-table tbody, .dews-table tr, .dews-table td {{display: block; width: 100%;}}
        .dews-table thead {{position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0);}}
        .dews-table tr {{margin-bottom: .7rem; border: 1px solid #e1e8ed; border-radius: 10px; background: #fff;}}
        .dews-table td {{display: grid; grid-template-columns: minmax(7.5rem, 42%) 1fr; gap: .6rem; padding: .48rem .65rem; border-bottom: 1px solid #eef2f4;}}
        .dews-table td:last-child {{border-bottom: 0;}}
        .dews-table td::before {{content: attr(data-label); color: var(--dews-muted); font-weight: 700;}}
        .dews-table .numeric {{text-align: left;}}
    }}
    </style>""", unsafe_allow_html=True)
    st.markdown('<div class="dews-kicker">Kenya ASAL drought early warning system</div>', unsafe_allow_html=True)
    st.title(title)
    if subtitle:
        st.caption(subtitle)
    st.caption(tagline)

def disclosure() -> None:
    """Retained as a compatibility no-op; limitations are handled separately."""
    return None

def metric_row(values: list[tuple[str, object, str | None]]) -> None:
    cols = st.columns(len(values))
    for col, (label, value, help_text) in zip(cols, values):
        # Keep the compatibility tuple shape, but do not render question-mark
        # help icons for labels that should be self-explanatory.
        col.metric(label, value)


def _county_chips(names: list[str]) -> str:
    if not names:
        return '<div class="dews-empty">No counties meet the applicable criteria.</div>'
    return '<div class="dews-county-list">' + "".join(
        f'<span class="dews-county-chip">{escape(str(name))}</span>' for name in names
    ) + "</div>"


def current_condition_summary(data) -> dict:
    """Summarise current concerning conditions using the existing DRI assessment."""
    latest = latest_by_county(data["historical_dri"], "date")
    concerning = latest[latest["dri_risk_category"].isin(ELEVATED)]
    names = concerning["county_name"].dropna().astype(str).tolist()
    return {"count": len(names), "counties": names}


def forecast_outlook_summary(data) -> list[dict]:
    """Summarise model forecast records without changing their classifications."""
    forecasts = forecast_periods(data["forecasts"])
    summaries = []
    for horizon in sorted(forecasts["horizon_months"].dropna().astype(int).unique()):
        period = forecasts[forecasts["horizon_months"] == horizon]
        at_risk = period[period["predicted_drought"].fillna(False).astype(bool)]
        names = at_risk["county_name"].dropna().astype(str).tolist()
        summaries.append({
            "horizon": horizon,
            "period": period["forecast_period"].iloc[0] if not period.empty else "Unavailable",
            "count": len(names),
            "counties": names,
            "total": int(period["county_id"].nunique()),
            "has_records": not period.empty,
        })
    return summaries


def priority_attention_summary(data) -> dict:
    """Summarise only active non-routine advisories for the overview."""
    rows = alerts(data["forward_dri"], data["historical_dri"])
    names = rows["county_name"].dropna().astype(str).drop_duplicates().tolist()
    return {"count": len(names), "counties": names, "has_records": not rows.empty}


def _display_value(value) -> str:
    if pd.isna(value):
        return "—"
    if isinstance(value, pd.Timestamp):
        return f"{value.day} {value.strftime('%B %Y')}"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return escape(str(value))


def responsive_table(frame, *, numeric_columns: set[str] | None = None) -> None:
    """Render a readable table that wraps on desktop and becomes row cards on mobile.

    Streamlit's dataframe grid is useful for exploration but its minimum column
    widths create horizontal scrolling for long advisory text and phase output
    records.  This presentation-only renderer keeps the full supplied view,
    wraps unbroken values, and switches to labelled records at narrow widths.
    Downloads continue to use the original dataframes.
    """
    if isinstance(frame, dict):
        frame = pd.DataFrame(frame)
    view = frame.copy()
    numeric_columns = numeric_columns or set()
    headers = [str(column) for column in view.columns]
    header_html = "".join(f"<th>{escape(header)}</th>" for header in headers)
    rows = []
    for _, row in view.iterrows():
        cells = []
        for column, value in zip(headers, row):
            css_class = " class=\"numeric\"" if column in numeric_columns else ""
            cells.append(f'<td data-label="{escape(column)}"{css_class}>{_display_value(value)}</td>')
        rows.append(f"<tr>{''.join(cells)}</tr>")
    body = "".join(rows) or '<tr><td colspan="100%">No records available.</td></tr>'
    st.markdown(
        f'<div class="dews-table-wrap"><table class="dews-table"><thead><tr>{header_html}</tr></thead>'
        f'<tbody>{body}</tbody></table></div>',
        unsafe_allow_html=True,
    )

def risk_table(frame, value_columns=None):
    value_columns = value_columns or ["county_name", "dri_risk_category", "dri"]
    view = frame[value_columns].copy()
    if "dri" in view:
        view["dri"] = view["dri"].round(1)
    view = view.rename(columns={
        "county_name": "County", "dri_risk_category": "Overall drought risk",
        "dri": "Overall risk score", "component_availability": "Data availability",
        "target_month": "Forecast target month",
        "hazard_score": "Drought conditions",
        "hazard_quality": "Drought-condition data quality",
        "food_security_score": "Food-security conditions",
        "vulnerability_score": "Vulnerability to drought impacts",
    })
    responsive_table(view, numeric_columns={"Overall risk score"})


def risk_legend() -> None:
    items = "".join(
        f'<span><i style="background:{color}"></i>{escape(label)}</span>'
        for label, color in RISK_COLORS.items() if label != "Unavailable"
    )
    st.markdown(f'<div class="dews-risk-legend">{items}</div>', unsafe_allow_html=True)

def risk_figure(frame, category_column="dri_risk_category", value_column="dri", title="Risk by county"):
    chart = frame.copy()
    chart[value_column] = chart[value_column].round(2)
    fig = px.bar(chart, x=value_column, y="county_name", color=category_column,
                 orientation="h", category_orders={"county_name": COUNTY_NAMES},
                 color_discrete_map=RISK_COLORS, title=title,
                  labels={value_column: "Overall drought risk score", "county_name": "County", category_column: "Risk level"})
    fig.update_layout(
        legend_title_text="Risk level", margin=dict(l=10, r=10, t=55, b=10),
        height=360, plot_bgcolor="white", paper_bgcolor="white",
    )
    return fig

def forecast_probability_figure(frame, title="Likelihood of drought by target month"):
    chart = frame.copy()
    chart = forecast_periods(chart)
    fig = px.bar(chart, x="county_name", y="predicted_drought_probability", color="forecast_period",
                 barmode="group", range_y=[0, 1], title=title,
                 color_discrete_sequence=["#197c86", "#4d9eaa", "#9bcbd0"],
                 labels={"predicted_drought_probability": "Likelihood of drought", "county_name": "County", "forecast_period": "Forecast target month"})
    fig.update_layout(height=390, plot_bgcolor="white", paper_bgcolor="white", margin=dict(l=10, r=10, t=55, b=10))
    return fig

def forward_dri_figure(frame, title="Overall drought risk by target month"):
    chart = frame.copy()
    chart = forecast_periods(chart)
    fig = px.line(chart.sort_values("horizon_months"), x="forecast_period", y="dri", color="county_name",
                  markers=True, title=title, labels={"forecast_period": "Forecast target month", "dri": "Overall drought risk"})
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

def county_history_figure(features, historical, title="Historical rainfall conditions and overall drought risk"):
    """Show historical SPI and DRI with separate axes so scores are not conflated."""
    if features["county_id"].nunique() > 1:
        chart = features[["date", "county_name", "spi_3m"]].sort_values(["county_name", "date"])
        fig = px.line(
            chart,
            x="date",
            y="spi_3m",
            color="county_name",
            category_orders={"county_name": COUNTY_NAMES},
            title="Historical rainfall conditions by county",
            labels={"date": "Month", "spi_3m": "Rainfall condition", "county_name": "County"},
        )
        fig.update_layout(
            height=400,
            plot_bgcolor="white",
            paper_bgcolor="white",
            margin=dict(l=10, r=10, t=55, b=10),
            legend=dict(orientation="h", y=1.08),
        )
        return fig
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

@st.cache_data(show_spinner=False)
def _cached_map_figure(boundaries, values, value_column, title, legend_title):
    """Build one compact choropleth for one immutable map input state."""
    geo = {
        **boundaries,
        "features": [
            {
                **feature,
                "properties": {
                    **feature.get("properties", {}),
                    "county_id": feature.get("properties", {}).get("shapeISO")
                    or feature.get("properties", {}).get("county_id"),
                },
            }
            for feature in boundaries.get("features", [])
        ],
    }
    display_values = forecast_periods(values) if "horizon_months" in values.columns else values.copy()
    optional_columns = [
        column for column in ("dri_risk_category", "forecast_period")
        if column in display_values.columns
    ]
    chart = display_values[["county_id", "county_name", value_column] + optional_columns].copy()
    category_order = list(RISK_COLORS)
    category_codes = {category: index for index, category in enumerate(category_order)}
    if "dri_risk_category" in chart.columns:
        chart["_risk_code"] = chart["dri_risk_category"].map(category_codes)
        color_column = "_risk_code"
        colors = [RISK_COLORS[category] for category in category_order]
        colorscale = [[index / (len(colors) - 1), color] for index, color in enumerate(colors)]
        colorbar = {
            "title": {"text": "Risk level"},
            "tickmode": "array",
            "tickvals": list(range(len(category_order))),
            "ticktext": category_order,
        }
    else:
        color_column = value_column
        colorscale = "Viridis"
        colorbar = {"title": {"text": legend_title}}

    hover_text = []
    for _, row in chart.iterrows():
        lines = [f"County: {row['county_name']}"]
        if "dri_risk_category" in chart.columns:
            lines.append(f"Risk level: {row['dri_risk_category']}")
        lines.append(f"{legend_title}: {row[value_column]:.2f}")
        if "forecast_period" in chart.columns:
            lines.append(f"Forecast period: {row['forecast_period']}")
        hover_text.append("<br>".join(lines))

    trace_options = {
        "geojson": geo,
        "locations": chart["county_id"],
        "featureidkey": "properties.county_id",
        "z": chart[color_column],
        "text": hover_text,
        "hovertemplate": "%{text}<extra></extra>",
        "colorbar": colorbar,
    }
    if "dri_risk_category" in chart.columns:
        trace_options.update({
            "zmin": 0,
            "zmax": len(category_order) - 1,
            "colorscale": colorscale,
        })
    else:
        trace_options["colorscale"] = colorscale

    fig = go.Figure(go.Choroplethmap(**trace_options))
    fig.update_layout(
        map={"style": "carto-positron", "center": {"lat": 1.2, "lon": 38.0}, "zoom": 4.5},
        title=title,
        margin=dict(l=0, r=0, t=48, b=0),
        height=430,
    )
    return fig


def map_figure(boundaries, values, value_column, title, legend_title):
    """Return a cached six-county map without duplicating boundary geometry."""
    return _cached_map_figure(boundaries, values, value_column, title, legend_title)

def download_pair(label: str, frame, filename: str) -> None:
    left, right = st.columns(2)
    left.download_button(f"Download {label} CSV", csv_bytes(frame), f"{filename}.csv", "text/csv", use_container_width=True)
    right.download_button(f"Download {label} Excel", excel_bytes(frame), f"{filename}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True)

def sidebar_filters(data):
    st.sidebar.header("Filters")
    county_options = ["All counties"] + COUNTY_NAMES
    stored_county = st.session_state.get("selected_county_id")
    default_county = COUNTIES.get(stored_county, "All counties")
    county = st.sidebar.selectbox("County", county_options, index=county_options.index(default_county), key="global_county_filter")
    county_id = None if county == "All counties" else next(code for code, name in COUNTIES.items() if name == county)
    if county_id:
        st.session_state.selected_county_id = county_id
    issue = data["forecasts"]["issue_month"].max()
    horizon = st.sidebar.selectbox(
        "Forecast target month", [1, 2, 3],
        format_func=lambda n: forecast_period_label(issue, n),
        key="global_horizon_filter",
    )
    return county_id, horizon

def data_status(data):
    issue = data["forecasts"]["issue_month"].max()
    latest = f"{issue.day} {issue.strftime('%B %Y')}"
    st.sidebar.caption(f"Forecast updated: {latest}")

def issue_dates(data) -> tuple[str, str]:
    issue_date = data["forecasts"]["issue_month"].max()
    reference_date = data["historical_dri"]["date"].max()
    issue = f"{issue_date.day} {issue_date.strftime('%B %Y')}"
    reference = f"{reference_date.day} {reference_date.strftime('%B %Y')}"
    return issue, reference

def status_summary(data) -> str:
    latest = latest_by_county(data["historical_dri"], "date")
    elevated = int(latest.dri_risk_category.isin({"High", "Very High"}).sum())
    unavailable = int(latest.dri.isna().sum())
    if unavailable:
        return f"{elevated} of {len(COUNTIES)} counties currently have concerning overall drought risk. {unavailable} latest risk record(s) are unavailable and are not treated as zero."
    return f"{elevated} of {len(COUNTIES)} counties currently have concerning overall drought risk based on the latest historical record."


def rainfall_trend_figure(data, title="Rainfall conditions over time"):
    """Show national rainfall-condition signals without replacing missing values."""
    frame = data["features"][["date", "spi_3m", "spi_6m"]].groupby("date", as_index=False).mean(numeric_only=True)
    return historical_figure(frame, title)


def forecast_cards(data, county_id: str | None = None, target_month=None) -> None:
    """Render forecast cards, optionally limited to one actual target month."""
    forecasts = data["forecasts"] if county_id is None else data["forecasts"].query("county_id == @county_id")
    forward = data["forward_dri"] if county_id is None else data["forward_dri"].query("county_id == @county_id")
    if target_month is not None:
        target_period = pd.Timestamp(target_month).to_period("M")
        forecasts = forecasts[forecasts["target_month"].dt.to_period("M") == target_period]
        forward = forward[forward["target_month"].dt.to_period("M") == target_period]
        if forecasts.empty and forward.empty:
            st.info("No forecast data available for the selected period.")
            return
    issue = forecasts["issue_month"].max()
    horizons = sorted(set(forecasts["horizon_months"]).union(forward["horizon_months"]))
    cols = st.columns(len(horizons))
    for col, horizon in zip(cols, horizons):
        probability = forecasts.loc[forecasts.horizon_months == horizon, "predicted_drought_probability"].mean()
        dri = forward.loc[forward.horizon_months == horizon, "dri"].mean()
        period = (pd.Timestamp(target_month).strftime("%B %Y")
                  if target_month is not None else forecast_period_label(issue, horizon))
        with col:
            st.markdown(
                f'<div class="dews-card"><h3>{period}</h3>'
                f'<div class="value">{"Unavailable" if pd.isna(probability) else f"{probability:.0%}"}</div>'
                f'<div class="detail">Likelihood of drought</div>'
                f'<div class="detail"><strong>{"Unavailable" if pd.isna(dri) else f"{dri:.1f}"}</strong> / 100 overall risk score</div></div>',
                unsafe_allow_html=True,
            )


def _forecast_summary(data) -> pd.DataFrame:
    forecasts = data["forecasts"]
    forward = data["forward_dri"]
    issue = forecasts["issue_month"].max()
    rows = []
    for horizon in (1, 2, 3):
        probability = forecasts.loc[
            forecasts["horizon_months"] == horizon, "predicted_drought_probability"
        ].mean()
        dri = forward.loc[forward["horizon_months"] == horizon, "dri"].mean()
        rows.append({
            "Forecast period": forecast_period_label(issue, horizon),
            "Likelihood of drought": "Unavailable" if pd.isna(probability) else f"{probability:.0%}",
            "Overall risk score": "Unavailable" if pd.isna(dri) else f"{dri:.1f} / 100",
        })
    return pd.DataFrame(rows)


def _advisory_summary(rows: pd.DataFrame, *, limit: int = 4) -> None:
    """Show concise decision-support records with optional rationale details."""
    for _, row in rows.head(limit).iterrows():
        priority = str(row["priority"])
        css_class = "priority" if priority == "Priority" else ""
        county = escape(str(row["county_name"]))
        headline = escape(str(row["advisory"]))
        with st.expander(f"{county} · {priority} · {row['triggering_period']}"):
            st.markdown(
                f'<div class="dews-advisory {css_class}"><h4>{headline}</h4>'
                f'<p><strong>Signal:</strong> {escape(str(row["triggering_classification"]))} overall risk '
                f'({"Unavailable" if pd.isna(row["triggering_dri"]) else f"{row["triggering_dri"]:.1f}"} / 100). '
                f'<strong>Action:</strong> {headline}</p></div>',
                unsafe_allow_html=True,
            )
            issue_date = row["issue_date"]
            formatted_date = f"{issue_date.day} {issue_date.strftime('%B %Y')}"
            st.caption(f"Evidence: {row['rationale']} Forecast updated: {formatted_date}.")


def render_overview(data) -> None:
    """Render the national situation first, then supporting decision context."""
    historical = latest_by_county(data["historical_dri"], "date")
    forward = data["forward_dri"]
    alert_rows = alerts(forward, data["historical_dri"])
    current = current_condition_summary(data)
    outlook = forecast_outlook_summary(data)
    attention = priority_attention_summary(data)

    current_label = "county" if current["count"] == 1 else "counties"
    st.markdown(
        '<section class="dews-overview-hero">'
        '<h2>Current drought conditions</h2>'
        f'<div class="dews-overview-number">{current["count"]}</div>'
        f'<div class="dews-overview-label">{current_label} currently experiencing concerning drought conditions</div>'
        f'{_county_chips(current["counties"])}'
        '</section>',
        unsafe_allow_html=True,
    )

    st.divider()
    st.subheader("Current county situation")
    map_col, chart_col = st.columns([1.05, 1])
    with map_col:
        st.plotly_chart(
            map_figure(get_boundaries(), historical, "dri", "Current overall drought risk", "Overall risk score"),
            width="stretch",
            config={"responsive": True, "displaylogo": False},
        )
    with chart_col:
        st.caption("Current overall drought risk score")
        risk_legend()
        st.plotly_chart(
            risk_figure(historical, title="Risk score by county"),
            use_container_width=True,
            config={"responsive": True, "displaylogo": False},
        )

    st.subheader("Rainfall conditions")
    st.plotly_chart(rainfall_trend_figure(data), use_container_width=True)

    st.subheader("Three-month drought outlook")
    outlook_html = []
    for period in outlook:
        if not period["has_records"]:
            continue
        proportion = (period["count"] / period["total"] * 100) if period["total"] else 0
        counties = _county_chips(period["counties"])
        if not period["counties"]:
            counties = '<div class="dews-outlook-empty">No counties are forecast to be at risk of drought.</div>'
        outlook_html.append(
            '<article class="dews-outlook-period">'
            f'<div class="dews-outlook-month">{escape(period["period"])}</div>'
            f'<div class="dews-outlook-number">{period["count"]}</div>'
            '<div class="dews-outlook-label">Counties at risk of drought</div>'
            f'<div class="dews-outlook-track" aria-label="{proportion:.0f}% of counties at risk">'
            f'<div class="dews-outlook-fill" style="width:{proportion:.1f}%"></div></div>'
            f'{counties}</article>'
        )
    if outlook_html:
        st.markdown(f'<div class="dews-outlook">{"".join(outlook_html)}</div>', unsafe_allow_html=True)
    else:
        st.info("No forecast records are available for the three-month outlook.")

    st.subheader("Counties needing priority attention")
    if not alert_rows.empty:
        st.markdown(
            f'<div class="dews-muted">{attention["count"]} {"county" if attention["count"] == 1 else "counties"} have active priority advisories.</div>',
            unsafe_allow_html=True,
        )
        st.markdown(_county_chips(attention["counties"]), unsafe_allow_html=True)
        _advisory_summary(alert_rows)
        if st.button("Open full Decision Support", key="overview_decision_support"):
            st.switch_page("pages/09_Alerts.py")
    else:
        st.success("No counties currently require attention under this assessment.")

    st.subheader("County risk summary")
    risk_table(historical, ["county_name", "dri_risk_category", "dri"])
    download_pair("national summary", historical.merge(forward, on="county_id", suffixes=("_current", "_forecast")), "dews_national_summary")
