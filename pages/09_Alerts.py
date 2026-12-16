import streamlit as st

from src.phase6.data import county_filter
from src.phase6.data import forecast_periods
from src.phase6.rules import advisories, alerts
from src.phase6.ui import (data_status, disclosure, download_pair, get_data, page,
                           responsive_table, sidebar_filters)

page("Decision Support", "Prioritised, traceable actions based on current and forecast overall drought risk")
data = get_data()
county_id, _ = sidebar_filters(data)
data_status(data)
disclosure()
forward = county_filter(data["forward_dri"], county_id)
historical = county_filter(data["historical_dri"], county_id)
st.subheader("Priority counties and concerning signals")
triggered = alerts(forward, historical)
if triggered.empty:
    st.success("No configured Watch or Priority rule is triggered for the selected view.")
else:
    responsive_table(triggered[["county_name", "priority", "triggering_period", "triggering_dri", "triggering_classification", "advisory", "rationale", "issue_date"]].rename(columns={"county_name": "County", "priority": "Priority", "triggering_period": "Forecast period", "triggering_dri": "Triggering risk score", "triggering_classification": "Triggering classification", "advisory": "Recommended action", "rationale": "Why this was generated", "issue_date": "Forecast updated"}), numeric_columns={"Triggering risk score"})
st.subheader("Risk persistence across forecast periods")
all_rows = advisories(forward, historical)
responsive_table(all_rows[["county_name", "priority", "persistent_elevated", "triggering_period", "triggering_dri", "triggering_classification", "issue_date"]].rename(columns={"county_name": "County", "priority": "Priority", "persistent_elevated": "Elevated across all forecast periods", "triggering_period": "First relevant forecast period", "triggering_dri": "Triggering risk score", "triggering_classification": "Triggering classification", "issue_date": "Forecast updated"}), numeric_columns={"Triggering risk score"})
st.subheader("Forecast signals behind the rules")
signals = forward[forward["dri_risk_category"].isin({"High", "Very High"})]
if signals.empty:
    st.caption("No elevated forward DRI classifications are present in the selected view.")
else:
    signal_view = forecast_periods(signals).sort_values(["county_name", "horizon_months"])
    signal_view = signal_view.rename(columns={"county_name": "County", "forecast_issue_month": "Forecast updated", "forecast_period": "Forecast period", "dri": "Overall risk score", "dri_risk_category": "Overall drought risk", "phase4_drought_probability": "Likelihood of drought"})
    responsive_table(signal_view[["County", "Forecast updated", "Forecast period", "Overall risk score", "Overall drought risk", "Likelihood of drought"]], numeric_columns={"Overall risk score", "Likelihood of drought"})
st.caption("Each recommendation identifies the county, relevant forecast period, triggering signal and issue date so the assessment can be reviewed.")
download_pair("advisories", all_rows, "dews_advisories")
