import streamlit as st
from src.phase6.data import county_filter, latest_by_county
from src.phase6.ui import (data_status, disclosure, download_pair, get_data,
                           page, risk_figure, risk_table, sidebar_filters)

page("Drought risk", "See the combined measure of drought conditions, food-security conditions and vulnerability.")
data = get_data()
county_id, horizon = sidebar_filters(data)
data_status(data)
disclosure()
st.caption("The underlying measure combines drought conditions (45%), food-security conditions (30%) and vulnerability to drought impacts (25%). Historical drought conditions use rainfall indicators where available; future drought conditions use the forecast likelihood as an input.")
historical = county_filter(data["historical_dri"], county_id)
latest = latest_by_county(historical, "date") if county_id is None else historical.sort_values("date").tail(1)
st.subheader("Latest overall drought risk")
risk_table(latest, ["county_name", "dri", "dri_risk_category", "hazard_score", "food_security_score", "vulnerability_score", "component_availability", "hazard_quality"])
st.plotly_chart(risk_figure(latest, title="Latest overall drought risk"), use_container_width=True)
period = data["forward_dri"].loc[data["forward_dri"]["horizon_months"] == horizon, "target_month"].max()
st.subheader(f"Overall drought risk in {period.strftime('%%B %%Y')}")
forward = county_filter(data["forward_dri"], county_id)
selected = forward[forward.horizon_months == horizon]
risk_table(selected, ["county_name", "target_month", "dri", "dri_risk_category", "hazard_score", "food_security_score", "vulnerability_score", "component_availability", "hazard_quality"])
download_pair("overall drought risk records", forward, "dews_dri_records")
