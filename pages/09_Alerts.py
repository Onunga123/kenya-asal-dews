import streamlit as st

from src.phase6.data import county_filter
from src.phase6.data import forecast_periods
from src.phase6.rules import advisories, alerts
from src.phase6.ui import (data_status, disclosure, download_pair, get_data, page,
                           responsive_table, sidebar_filters)

page("Decision Support", "Priority signals, evidence and recommended actions for decision-makers.")
data = get_data()
county_id, _ = sidebar_filters(data)
data_status(data)
disclosure()
forward = county_filter(data["forward_dri"], county_id)
historical = county_filter(data["historical_dri"], county_id)
st.subheader("Counties needing priority attention")
triggered = alerts(forward, historical)
if triggered.empty:
    st.success("No counties currently require attention under this assessment.")
else:
    responsive_table(triggered[["county_name", "priority", "triggering_period", "triggering_dri", "triggering_classification", "advisory", "rationale", "issue_date"]].rename(columns={"county_name": "County", "priority": "Priority", "triggering_period": "Forecast target month", "triggering_dri": "Triggering risk score", "triggering_classification": "Overall drought risk", "advisory": "Recommended action", "rationale": "Evidence", "issue_date": "Forecast updated"}), numeric_columns={"Triggering risk score"})
st.subheader("Risk continuing across target months")
all_rows = advisories(forward, historical)
responsive_table(all_rows[["county_name", "priority", "persistent_elevated", "triggering_period", "triggering_dri", "triggering_classification", "issue_date"]].rename(columns={"county_name": "County", "priority": "Priority", "persistent_elevated": "Risk continues across all three target months", "triggering_period": "First relevant target month", "triggering_dri": "Triggering risk score", "triggering_classification": "Overall drought risk", "issue_date": "Forecast updated"}), numeric_columns={"Triggering risk score"})
st.subheader("Forecast signals behind the rules")
signals = forward[forward["dri_risk_category"].isin({"High", "Very High"})]
if signals.empty:
    st.caption("No counties are currently forecast to have concerning overall drought risk in the selected view.")
else:
    signal_view = forecast_periods(signals).sort_values(["county_name", "horizon_months"])
    signal_view = signal_view.rename(columns={"county_name": "County", "forecast_issue_month": "Forecast updated", "forecast_period": "Forecast target month", "dri": "Overall risk score", "dri_risk_category": "Overall drought risk", "phase4_drought_probability": "Likelihood of drought"})
    responsive_table(signal_view[["County", "Forecast updated", "Forecast target month", "Overall risk score", "Overall drought risk", "Likelihood of drought"]], numeric_columns={"Overall risk score", "Likelihood of drought"})
download_pair("advisories", all_rows, "dews_advisories")
