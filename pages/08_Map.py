import streamlit as st

from src.phase6.data import county_filter, forecast_period_label, latest_by_county
from src.phase6.ui import (data_status, disclosure, get_boundaries, get_data,
                           map_figure, page, sidebar_filters)

page("Risk Map", "Explore historical and forecast overall drought risk across the six ASAL counties")
data = get_data()
county_id, horizon = sidebar_filters(data)
data_status(data)
disclosure()
view = st.radio("Map view", ["Historical conditions", "Forecast period"], horizontal=True)
if view == "Historical conditions":
    values = latest_by_county(data["historical_dri"], "date")
    title = "Latest overall drought risk by county"
else:
    values = data["forward_dri"].query("horizon_months == @horizon")
    period = forecast_period_label(data["forecasts"]["issue_month"].max(), horizon)
    title = f"{period} overall drought risk by county"
values = county_filter(values, county_id)
st.plotly_chart(map_figure(get_boundaries(), values, "dri", title, "Overall drought risk"), use_container_width=True)
st.caption("Hover for county, overall risk score, risk classification and forecast period. Historical and forecast records remain separate.")
if county_id is not None:
    county_name = values.iloc[0].county_name if not values.empty else county_id
    st.info(f"Selected county: {county_name}. Use County Monitor for the full county view.")
    if st.button("Open County Monitor for this county"):
        st.session_state.selected_county_id = county_id
        st.switch_page("pages/02_County.py")
else:
    st.caption("Select a county in the sidebar to enable a direct County Monitor handoff.")
