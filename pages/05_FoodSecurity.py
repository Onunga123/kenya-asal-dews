import streamlit as st
import plotly.express as px

from src.phase6.data import county_filter, forecast_periods
from src.phase6.ui import (data_status, disclosure, download_pair, get_data, page,
                           responsive_table, sidebar_filters)

page("Food Security", "Understand county food-security conditions, vulnerability and their contribution to overall risk")
data = get_data()
county_id, _ = sidebar_filters(data)
data_status(data)
disclosure()
frame = county_filter(data["indices"], county_id)
st.subheader("Latest county food-security context")
latest = frame.sort_values("date").groupby("county_id", as_index=False).tail(1)
responsive_table(latest[["date", "county_name", "ipc_like_phase", "vulnerability_index"]].sort_values("county_name").rename(columns={"date": "Reference month", "county_name": "County", "ipc_like_phase": "Food-security classification", "vulnerability_index": "Community vulnerability"}), numeric_columns={"Community vulnerability"})
st.caption("Food-security classification and community vulnerability are shown separately so users can understand their distinct contributions.")
trend = frame.sort_values("date").groupby("date", as_index=False)["vulnerability_index"].mean()
st.plotly_chart(px.line(trend, x="date", y="vulnerability_index", title="Community vulnerability over time", labels={"vulnerability_index": "Community vulnerability", "date": "Month"}), use_container_width=True)
st.subheader("County comparison")
comparison = latest[["county_name", "vulnerability_index"]].sort_values("vulnerability_index", ascending=False)
st.bar_chart(comparison.rename(columns={"county_name": "County", "vulnerability_index": "Community vulnerability"}).set_index("County"), y="Community vulnerability", horizontal=True)
forward = county_filter(data["forward_dri"], county_id)
st.subheader("Food-security contribution to overall drought risk")
forward_view = forecast_periods(forward).rename(columns={"county_name": "County", "forecast_period": "Forecast period", "lead_time": "Lead time", "food_security_score": "Food-security conditions", "food_security_quality": "Data quality"})
responsive_table(forward_view[["County", "Forecast period", "Lead time", "Food-security conditions", "Data quality"]].sort_values(["County", "Forecast period"]), numeric_columns={"Food-security conditions"})
st.caption("Food-security conditions are one component of the overall drought-risk score. Missing values remain unavailable and are not treated as zero.")
download_pair("food-security summary", forward[["county_id", "county_name", "horizon_months", "target_month", "food_security_score", "food_security_quality", "food_security_source", "official_ipc_observation"]], "dews_food_security")
