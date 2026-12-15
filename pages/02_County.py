import pandas as pd
import streamlit as st

from src.phase6.data import county_filter
from src.phase6.rules import advisories
from src.phase6.ui import (county_history_figure, data_status, disclosure,
                           download_pair, forecast_probability_figure,
                           forward_dri_figure, get_data, page, sidebar_filters)

page("County Monitor", "Detailed county intelligence: current DRI, historical indicators and independent H1–H3 outlook")
data = get_data()
county_id, horizon = sidebar_filters(data)
data_status(data)
disclosure()
if county_id is None:
    county_id = st.selectbox(
        "Select county",
        list(data["historical_dri"].drop_duplicates("county_id").sort_values("county_name").county_id),
        format_func=lambda value: f"{data['historical_dri'].set_index('county_id').loc[value, 'county_name']} ({value})",
    )
historical = county_filter(data["historical_dri"], county_id)
features = county_filter(data["features"], county_id)
forward = county_filter(data["forward_dri"], county_id)
st.markdown(f"### {historical.iloc[0].county_name} <span class='dews-muted'>({county_id})</span>", unsafe_allow_html=True)
latest = historical.sort_values("date").tail(1).iloc[0]
metric_cols = st.columns(4)
metric_cols[0].metric("Current DRI", "Unavailable" if pd.isna(latest.dri) else f"{latest.dri:.1f}")
metric_cols[1].metric("Classification", latest.dri_risk_category)
metric_cols[2].metric("Hazard score", "Unavailable" if pd.isna(latest.hazard_score) else f"{latest.hazard_score:.1f}")
metric_cols[3].metric("Food security", "Unavailable" if pd.isna(latest.food_security_score) else f"{latest.food_security_score:.1f}")
st.caption("DRI is a composite decision-support score. Component availability and quality are retained below; unavailable values are not treated as zero.")
st.plotly_chart(county_history_figure(features, historical), use_container_width=True)
st.caption("Historical SPI-3 and SPI-6 are shown on the left axis; DRI is shown separately on the right axis. Missing SPI values remain gaps.")
st.subheader("Current DRI components")
st.dataframe(historical.sort_values("date").tail(1)[["date", "dri", "dri_risk_category", "hazard_score", "food_security_score", "vulnerability_score", "component_availability", "hazard_quality", "food_security_quality", "vulnerability_quality"]], use_container_width=True, hide_index=True)
st.subheader("Independent H1–H3 outlook")
st.plotly_chart(forward_dri_figure(forward), use_container_width=True)
st.dataframe(forward[["horizon_months", "target_month", "dri", "dri_risk_category", "hazard_score", "food_security_score", "vulnerability_score", "component_availability"]].sort_values("horizon_months"), use_container_width=True, hide_index=True)
st.subheader("Relevant advisory")
county_advisory = advisories(forward, historical)
st.dataframe(county_advisory[["priority", "advisory", "rationale", "triggering_horizon", "triggering_dri", "issue_date"]], use_container_width=True, hide_index=True)
st.subheader("Phase 4 drought probabilities")
st.plotly_chart(forecast_probability_figure(county_filter(data["forecasts"], county_id)), use_container_width=True)
st.caption("Drought probability is a Phase 4 classification probability, distinct from SPI and the Phase 5 DRI score.")
download_pair("county intelligence", historical, f"{county_id.lower()}_historical")
