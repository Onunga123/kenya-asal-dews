import streamlit as st
import plotly.express as px

from src.phase6.data import county_filter
from src.phase6.ui import data_status, disclosure, download_pair, get_data, page, sidebar_filters

page("Food Security", "County food-security context and its transparent contribution to forward DRI")
data = get_data()
county_id, _ = sidebar_filters(data)
data_status(data)
disclosure()
st.warning("The IPC-like phase field and Phase 5 food-security component are synthetic prototype values, not official IPC findings. They must not be interpreted as official IPC classifications.")
frame = county_filter(data["indices"], county_id)
st.subheader("Latest county context")
latest = frame.sort_values("date").groupby("county_id", as_index=False).tail(1)
st.dataframe(latest[["date", "county_name", "ipc_like_phase", "vulnerability_index", "source_classification", "official_observation"]].sort_values("county_name"), use_container_width=True, hide_index=True)
st.caption("Historical trends are shown from the accepted Phase 3 indices. Provenance fields identify synthetic and non-official records.")
trend = frame.sort_values("date").groupby("date", as_index=False)["vulnerability_index"].mean()
st.plotly_chart(px.line(trend, x="date", y="vulnerability_index", title="Average vulnerability context over time", labels={"vulnerability_index": "Vulnerability index", "date": "Month"}), use_container_width=True)
st.subheader("County comparison")
comparison = latest[["county_name", "vulnerability_index"]].sort_values("vulnerability_index", ascending=False)
st.bar_chart(comparison.set_index("county_name"), y="vulnerability_index", horizontal=True)
forward = county_filter(data["forward_dri"], county_id)
st.subheader("Food-security contribution to forward DRI")
st.dataframe(forward[["county_name", "horizon_months", "target_month", "food_security_score", "food_security_quality", "food_security_source", "official_ipc_observation"]].sort_values(["county_name", "horizon_months"]), use_container_width=True, hide_index=True)
st.caption("Food-security score is one component of the Phase 5 DRI. It is not the same measure as IPC-like phase or vulnerability.")
download_pair("food-security summary", forward[["county_id", "county_name", "horizon_months", "target_month", "food_security_score", "food_security_quality", "food_security_source", "official_ipc_observation"]], "dews_food_security")
