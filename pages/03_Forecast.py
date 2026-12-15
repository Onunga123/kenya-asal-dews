import streamlit as st
from src.phase6.ui import (page, get_data, sidebar_filters, data_status, disclosure,
                           forecast_probability_figure, forward_dri_figure, download_pair)
from src.phase6.data import county_filter

page("Forecasts", "Compare independent H1, H2 and H3 drought probabilities, classifications and forward DRI")
data = get_data(); county_id, horizon = sidebar_filters(data); data_status(data); disclosure()
frame = county_filter(data["forecasts"], county_id)
forward = county_filter(data["forward_dri"], county_id)
st.caption("Drought probability is the Phase 4 classification probability, not an SPI forecast. DRI is the separate Phase 5 composite score and forward hazard uses the accepted probability proxy.")
comparison = st.multiselect("Horizons to compare", [1, 2, 3], default=[1, 2, 3], format_func=lambda value: f"H{value} — {value}-month ahead")
st.plotly_chart(forecast_probability_figure(frame[frame.horizon_months.isin(comparison)], "Drought probability comparison"), use_container_width=True)
selected = frame[frame.horizon_months == horizon]
st.subheader(f"H{horizon} comparison")
st.dataframe(selected[["county_name", "issue_month", "target_month", "horizon_months", "predicted_drought_probability", "predicted_drought", "model_id"]], use_container_width=True, hide_index=True)
st.subheader("Forward DRI by horizon")
st.plotly_chart(forward_dri_figure(forward), use_container_width=True)
forward_selected = forward[forward.horizon_months == horizon]
st.dataframe(forward_selected[["county_name", "forecast_issue_month", "target_month", "horizon_months", "dri", "dri_risk_category", "hazard_score", "food_security_score", "vulnerability_score", "source_prediction_lineage"]], use_container_width=True, hide_index=True)
download_pair(f"H{horizon} forecast", selected.merge(forward_selected, on=["county_id", "target_month"], how="left"), f"dews_h{horizon}_forecast")
