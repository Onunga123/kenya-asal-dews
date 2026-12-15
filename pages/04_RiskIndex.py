import streamlit as st
from src.phase6.data import county_filter, latest_by_county
from src.phase6.ui import (data_status, disclosure, download_pair, get_data,
                           page, risk_figure, risk_table, sidebar_filters)

page("Drought Risk Index", "Accepted Phase 5 historical and forward DRI with component transparency")
data = get_data()
county_id, horizon = sidebar_filters(data)
data_status(data)
disclosure()
st.caption("Phase 5 weights are preserved: hazard 45%, food security 30%, vulnerability 25%. Historical hazard is SPI-derived where available; forward hazard is a Phase 4 probability proxy, not SPI.")
historical = county_filter(data["historical_dri"], county_id)
latest = latest_by_county(historical, "date") if county_id is None else historical.sort_values("date").tail(1)
st.subheader("Latest historical DRI")
risk_table(latest, ["county_name", "dri", "dri_risk_category", "hazard_score", "food_security_score", "vulnerability_score", "component_availability", "hazard_quality"])
st.plotly_chart(risk_figure(latest, title="Latest historical DRI"), use_container_width=True)
st.subheader(f"Forward H{horizon} DRI")
forward = county_filter(data["forward_dri"], county_id)
selected = forward[forward.horizon_months == horizon]
risk_table(selected, ["county_name", "target_month", "dri", "dri_risk_category", "hazard_score", "food_security_score", "vulnerability_score", "component_availability", "hazard_quality"])
download_pair("DRI records", forward, "dews_dri_records")
