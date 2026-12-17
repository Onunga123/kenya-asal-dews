import streamlit as st

from src.phase6.data import county_filter, forecast_period_label, forecast_periods
from src.phase6.ui import (
    data_status,
    disclosure,
    download_pair,
    forecast_probability_figure,
    forward_dri_figure,
    get_data,
    page,
    responsive_table,
    sidebar_filters,
)

page("Forecasts", "Compare the likelihood of drought and overall risk for the next three target months.")
data = get_data()
county_id, horizon = sidebar_filters(data)
data_status(data)
disclosure()

frame = county_filter(data["forecasts"], county_id)
forward = county_filter(data["forward_dri"], county_id)
issue = frame["issue_month"].max()

comparison = st.multiselect(
    "Target months to compare",
    [1, 2, 3],
    default=[1, 2, 3],
    format_func=lambda value: forecast_period_label(issue, value),
)
st.plotly_chart(
    forecast_probability_figure(
        frame[frame.horizon_months.isin(comparison)],
        "Likelihood of drought by target month",
    ),
    use_container_width=True,
)

period = forecast_period_label(issue, horizon)
selected = frame[frame.horizon_months == horizon]
st.subheader(f"{period} comparison")
selected_view = forecast_periods(selected).rename(columns={
    "county_name": "County",
    "forecast_period": "Forecast target month",
    "issue_month": "Forecast updated",
    "predicted_drought_probability": "Likelihood of drought",
    "predicted_drought": "Drought classification",
})
responsive_table(
    selected_view[["County", "Forecast updated", "Forecast target month", "Likelihood of drought", "Drought classification"]],
)

st.subheader("Overall drought risk by target month")
st.plotly_chart(forward_dri_figure(forward), use_container_width=True)
forward_selected = forward[forward.horizon_months == horizon]
forward_view = forecast_periods(forward_selected).rename(columns={
    "county_name": "County",
    "forecast_issue_month": "Forecast updated",
    "forecast_period": "Forecast target month",
    "dri": "Overall risk score",
    "dri_risk_category": "Overall drought risk",
    "hazard_score": "Drought conditions",
    "food_security_score": "Food-security conditions",
    "vulnerability_score": "Vulnerability to drought impacts",
})
responsive_table(
    forward_view[["County", "Forecast updated", "Forecast target month", "Overall risk score", "Overall drought risk", "Drought conditions", "Food-security conditions", "Vulnerability to drought impacts"]],
    numeric_columns={"Overall risk score", "Drought conditions", "Food-security conditions", "Vulnerability to drought impacts"},
)

download_pair(
    f"{period} forecast",
    selected.merge(forward_selected, on=["county_id", "target_month"], how="left"),
    f"dews_{period.lower().replace(' ', '_')}_forecast",
)
