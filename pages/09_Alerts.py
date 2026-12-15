import streamlit as st

from src.phase6.data import county_filter
from src.phase6.rules import advisories, alerts
from src.phase6.ui import data_status, disclosure, download_pair, get_data, page, sidebar_filters

page("Decision Support", "Rule-based prototype advisories grounded in current and forward Phase 5 DRI outputs")
data = get_data()
county_id, _ = sidebar_filters(data)
data_status(data)
disclosure()
forward = county_filter(data["forward_dri"], county_id)
historical = county_filter(data["historical_dri"], county_id)
st.warning("These are prototype decision-support advisories, not official NDMA, government or emergency directives. No external notifications are sent. Review with accountable decision-makers before action.")
st.subheader("Priority counties and concerning signals")
triggered = alerts(forward, historical)
if triggered.empty:
    st.success("No configured Watch or Priority rule is triggered for the selected view.")
else:
    st.dataframe(triggered[["county_name", "priority", "triggering_horizon", "triggering_dri", "triggering_classification", "advisory", "rationale", "issue_date"]], use_container_width=True, hide_index=True)
st.subheader("Risk persistence across H1–H3")
all_rows = advisories(forward, historical)
st.dataframe(all_rows[["county_name", "priority", "persistent_elevated", "triggering_horizon", "triggering_dri", "triggering_classification", "issue_date"]], use_container_width=True, hide_index=True)
st.subheader("Forecast signals behind the rules")
signals = forward[forward["dri_risk_category"].isin({"High", "Very High"})]
if signals.empty:
    st.caption("No elevated forward DRI classifications are present in the selected view.")
else:
    st.dataframe(signals[["county_name", "horizon_months", "forecast_issue_month", "target_month", "dri", "dri_risk_category", "phase4_drought_probability", "source_prediction_lineage"]].sort_values(["county_name", "horizon_months"]), use_container_width=True, hide_index=True)
st.caption("Advisories are deterministic outputs from the accepted DRI records. They do not imply government-issued warnings.")
download_pair("advisories", all_rows, "dews_advisories")
