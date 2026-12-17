import streamlit as st

from src.phase6.data import (
    county_filter,
    forecast_period_filter,
    forecast_period_label,
    forecast_periods,
    forecast_target_month,
    latest_by_county,
)
from src.phase6.rules import advisories
from src.phase6.ui import (
    county_history_figure,
    data_status,
    disclosure,
    download_pair,
    forecast_cards,
    forecast_probability_figure,
    forward_dri_figure,
    get_data,
    page,
    responsive_table,
    sidebar_filters,
)

page(
    "County Monitor",
    "Compare current conditions, historical trends and the forecast outlook across Kenya's ASAL counties.",
)
data = get_data()
county_id, horizon = sidebar_filters(data)
data_status(data)
disclosure()

historical = county_filter(data["historical_dri"], county_id)
features = county_filter(data["features"], county_id)
forward = county_filter(data["forward_dri"], county_id)
forecast_records = county_filter(data["forecasts"], county_id)
target_month = forecast_target_month(forward, county_id, horizon)
selected_forward = forecast_period_filter(forward, county_id, target_month)
selected_forecasts = forecast_period_filter(forecast_records, county_id, target_month)
period_label = forecast_period_label(data["forecasts"]["issue_month"].max(), horizon)

if county_id is None:
    st.markdown("### All ASAL counties", unsafe_allow_html=True)
    st.caption(
        "Compare current drought conditions, historical trends and the forecast outlook across the national ASAL picture."
    )
    latest = latest_by_county(historical, "date")
    st.subheader("Current conditions comparison")
    current_view = latest[
        [
            "county_name",
            "dri",
            "dri_risk_category",
            "hazard_score",
            "food_security_score",
            "vulnerability_score",
            "component_availability",
        ]
    ].rename(
        columns={
            "county_name": "County",
            "dri": "Overall risk score",
            "dri_risk_category": "Overall drought risk",
            "hazard_score": "Drought conditions",
            "food_security_score": "Food-security conditions",
            "vulnerability_score": "Vulnerability to drought impacts",
            "component_availability": "Data availability",
        }
    )
    responsive_table(
        current_view,
        numeric_columns={
            "Overall risk score",
            "Drought conditions",
            "Food-security conditions",
            "Vulnerability to drought impacts",
        },
    )
else:
    county_label = historical.iloc[0]["county_name"]
    st.markdown(f"### {county_label}", unsafe_allow_html=True)
    latest = historical.sort_values("date").tail(1).iloc[0]
    metric_cols = st.columns(5)
    metric_cols[0].metric(
        "Overall drought risk",
        "Unavailable" if latest.dri != latest.dri else f"{latest.dri:.1f}",
    )
    metric_cols[1].metric("Risk classification", latest.dri_risk_category)
    metric_cols[2].metric(
        "Drought conditions",
        "Unavailable" if latest.hazard_score != latest.hazard_score else f"{latest.hazard_score:.1f}",
    )
    metric_cols[3].metric(
        "Food-security conditions",
        "Unavailable"
        if latest.food_security_score != latest.food_security_score
        else f"{latest.food_security_score:.1f}",
    )
    metric_cols[4].metric(
        "Vulnerability to drought impacts",
        "Unavailable"
        if latest.vulnerability_score != latest.vulnerability_score
        else f"{latest.vulnerability_score:.1f}",
    )
    st.subheader("Current risk components")
    current_view = historical.sort_values("date").tail(1)[
        [
            "date",
            "dri",
            "dri_risk_category",
            "hazard_score",
            "food_security_score",
            "vulnerability_score",
            "component_availability",
        ]
    ].rename(
        columns={
            "date": "Reference month",
            "dri": "Overall risk score",
            "dri_risk_category": "Overall drought risk",
            "hazard_score": "Drought conditions",
            "food_security_score": "Food-security conditions",
            "vulnerability_score": "Vulnerability to drought impacts",
            "component_availability": "Data availability",
        }
    )
    responsive_table(
        current_view,
        numeric_columns={
            "Overall risk score",
            "Drought conditions",
            "Food-security conditions",
            "Vulnerability to drought impacts",
        },
    )

st.subheader("Historical conditions")
st.plotly_chart(county_history_figure(features, historical), use_container_width=True)

st.subheader("Forecast outlook")
st.caption(f"Selected forecast period: {period_label}")
if selected_forward.empty and selected_forecasts.empty:
    st.info("No forecast data available for the selected period.")
else:
    if county_id is not None:
        forecast_cards(data, county_id, target_month)
    st.plotly_chart(forward_dri_figure(selected_forward), use_container_width=True)
    forecast_view = selected_forward.merge(
        selected_forecasts[
            ["county_id", "target_month", "predicted_drought_probability", "predicted_drought"]
        ],
        on=["county_id", "target_month"],
        how="left",
    )
    forecast_view = forecast_periods(forecast_view).sort_values(
        ["county_name", "horizon_months"]
    )
    forecast_view = forecast_view.rename(
        columns={
            "county_name": "County",
            "target_month": "Target month",
            "forecast_period": "Forecast target month",
            "predicted_drought_probability": "Likelihood of drought",
            "predicted_drought": "Drought classification",
            "dri": "Overall risk score",
            "dri_risk_category": "Overall drought risk",
            "hazard_score": "Drought conditions",
            "food_security_score": "Food-security conditions",
            "vulnerability_score": "Vulnerability to drought impacts",
            "component_availability": "Data availability",
        }
    )
    visible_columns = [
        "County",
        "Target month",
        "Forecast target month",
        "Likelihood of drought",
        "Drought classification",
        "Overall risk score",
        "Overall drought risk",
        "Drought conditions",
        "Food-security conditions",
        "Vulnerability to drought impacts",
        "Data availability",
    ]
    responsive_table(
        forecast_view[[column for column in visible_columns if column in forecast_view]],
        numeric_columns={
            "Likelihood of drought",
            "Overall risk score",
            "Drought conditions",
            "Food-security conditions",
            "Vulnerability to drought impacts",
        },
    )

st.subheader("Relevant advisories")
county_advisory = advisories(forward, historical, target_month=target_month)
if county_advisory.empty:
    st.info("No applicable advisories for the selected forecast period.")
else:
    responsive_table(
        county_advisory[
            [
                "county_name",
                "priority",
                "advisory",
                "triggering_period",
                "triggering_dri",
                "issue_date",
            ]
        ].rename(
            columns={
                "county_name": "County",
                "priority": "Priority",
                "advisory": "Recommended action",
                "triggering_period": "Forecast target month",
                "triggering_dri": "Triggering risk score",
                "issue_date": "Forecast updated",
            }
        ),
        numeric_columns={"Triggering risk score"},
    )

st.subheader("Likelihood of drought")
if selected_forecasts.empty:
    st.info("No drought-likelihood data available for the selected forecast period.")
else:
    st.plotly_chart(forecast_probability_figure(selected_forecasts), use_container_width=True)

scope = county_id.lower() if county_id is not None else "all_counties"
download_pair("historical intelligence", historical, f"{scope}_historical")
selected_export = selected_forecasts.merge(
    selected_forward,
    on=["county_id", "target_month"],
    how="outer",
    suffixes=("_probability", "_dri"),
)
download_pair(
    "selected forecast",
    selected_export,
    f"{scope}_{period_label.lower().replace(' ', '_')}_forecast",
)
