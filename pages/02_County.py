import streamlit as st

from src.phase6.data import county_filter, forecast_periods
from src.phase6.rules import advisories
from src.phase6.ui import (county_history_figure, data_status, disclosure,
                           download_pair, forecast_cards, forecast_probability_figure,
                           forward_dri_figure, get_data, page, responsive_table,
                           sidebar_filters)

page("County Monitor", "Understand current conditions, rainfall trends and the selected county's forecast outlook")
data = get_data()
county_id, horizon = sidebar_filters(data)
data_status(data)
disclosure()
if county_id is None:
    county_id = st.selectbox(
        "Select county",
        sorted(data["historical_dri"]["county_name"].dropna().unique()),
        key="county_monitor_selector",
    )
    county_id = next(code for code, name in data["historical_dri"][["county_id", "county_name"]].drop_duplicates().itertuples(index=False) if name == county_id)
historical = county_filter(data["historical_dri"], county_id)
features = county_filter(data["features"], county_id)
forward = county_filter(data["forward_dri"], county_id)
county_label = historical.iloc[0].county_name
st.markdown(f"### {county_label}", unsafe_allow_html=True)
latest = historical.sort_values("date").tail(1).iloc[0]
metric_cols = st.columns(4)
metric_cols[0].metric("Overall drought risk", "Unavailable" if latest.dri != latest.dri else f"{latest.dri:.1f}")
metric_cols[1].metric("Risk classification", latest.dri_risk_category)
metric_cols[2].metric("Drought conditions", "Unavailable" if latest.hazard_score != latest.hazard_score else f"{latest.hazard_score:.1f}")
metric_cols[3].metric("Food-security conditions", "Unavailable" if latest.food_security_score != latest.food_security_score else f"{latest.food_security_score:.1f}")
st.caption("Overall drought risk combines drought conditions, food-security conditions and community vulnerability. Unavailable values remain unavailable.")
st.plotly_chart(county_history_figure(features, historical), use_container_width=True)
st.caption("Rainfall conditions over three and six months are shown separately from overall drought risk. Missing observations remain gaps.")
st.subheader("Current risk components")
responsive_table(historical.sort_values("date").tail(1)[["date", "dri", "dri_risk_category", "hazard_score", "food_security_score", "vulnerability_score", "component_availability"]].rename(columns={"date": "Reference month", "dri": "Overall risk score", "dri_risk_category": "Overall drought risk", "hazard_score": "Drought conditions", "food_security_score": "Food-security conditions", "vulnerability_score": "Community vulnerability", "component_availability": "Data availability"}), numeric_columns={"Overall risk score", "Drought conditions", "Food-security conditions", "Community vulnerability"})
st.subheader("Forecast outlook")
forecast_cards(data, county_id)
st.plotly_chart(forward_dri_figure(forward), use_container_width=True)
forward_view = forecast_periods(forward)
forward_view = forward_view.sort_values("horizon_months")
responsive_table(forward_view[["forecast_period", "lead_time", "dri", "dri_risk_category", "hazard_score", "food_security_score", "vulnerability_score", "component_availability"]].rename(columns={"forecast_period": "Forecast period", "lead_time": "Lead time", "dri": "Overall risk score", "dri_risk_category": "Overall drought risk", "hazard_score": "Drought conditions", "food_security_score": "Food-security conditions", "vulnerability_score": "Community vulnerability", "component_availability": "Data availability"}), numeric_columns={"Overall risk score", "Drought conditions", "Food-security conditions", "Community vulnerability"})
st.subheader("Relevant advisory")
county_advisory = advisories(forward, historical)
responsive_table(county_advisory[["priority", "advisory", "rationale", "triggering_period", "triggering_dri", "issue_date"]].rename(columns={"priority": "Priority", "advisory": "Recommended action", "rationale": "Why this was generated", "triggering_period": "Forecast period", "triggering_dri": "Triggering risk score", "issue_date": "Forecast updated"}), numeric_columns={"Triggering risk score"})
st.subheader("Likelihood of drought")
st.plotly_chart(forecast_probability_figure(county_filter(data["forecasts"], county_id)), use_container_width=True)
st.caption("Likelihood of drought is distinct from rainfall conditions and the overall drought-risk score.")
download_pair("county intelligence", historical, f"{county_id.lower()}_historical")
