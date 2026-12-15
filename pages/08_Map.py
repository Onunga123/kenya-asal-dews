import streamlit as st

from src.phase6.data import county_filter, latest_by_county
from src.phase6.ui import (data_status, disclosure, get_boundaries, get_data,
                           map_figure, page, sidebar_filters)

page("Risk Map", "Interactive historical and forward DRI classifications across all six ASAL counties")
data = get_data()
county_id, horizon = sidebar_filters(data)
data_status(data)
disclosure()
view = st.radio("Map view", ["Historical", "Forecast"], horizontal=True)
if view == "Historical":
    values = latest_by_county(data["historical_dri"], "date")
    title = "Latest historical DRI by county"
else:
    values = data["forward_dri"].query("horizon_months == @horizon")
    title = f"Forward H{horizon} DRI by county"
values = county_filter(values, county_id)
st.plotly_chart(map_figure(get_boundaries(), values, "dri", title, "DRI"), use_container_width=True)
st.caption("Boundaries are loaded from the repository's geoBoundaries Kenya ADM1 artifact. Hover for county, DRI score and classification. Historical records and forecast records are kept separate.")
if county_id is not None:
    county_name = values.iloc[0].county_name if not values.empty else county_id
    st.info(f"Selected county: {county_name} ({county_id}). Use County Monitor for the full county view.")
    if st.button("Open County Monitor for this county"):
        st.session_state.selected_county_id = county_id
        st.switch_page("pages/02_County.py")
else:
    st.caption("Select a county in the sidebar to enable a direct County Monitor handoff.")
