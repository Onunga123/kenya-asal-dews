import streamlit as st

from src.phase6.data import county_filter, manifest_inventory
from src.phase6.ui import (data_status, disclosure, download_pair, get_data, page,
                           responsive_table, sidebar_filters)

page("Downloads & Data", "Validated artifact lineage, provenance and downloadable analytical outputs.")
data = get_data()
county_id, _ = sidebar_filters(data)
data_status(data)
disclosure()

DISPLAY_COLUMNS = {
    "county_id": "County code",
    "county_name": "County",
    "date": "Reference month",
    "target_month": "Forecast target month",
    "issue_month": "Forecast updated",
    "forecast_issue_month": "Forecast updated",
    "horizon_months": "Months ahead",
    "spi_3m": "Rainfall conditions over 3 months",
    "spi_6m": "Rainfall conditions over 6 months",
    "predicted_drought_probability": "Likelihood of drought",
    "phase4_drought_probability": "Likelihood of drought",
    "predicted_drought": "Drought classification",
    "dri": "Overall risk score",
    "dri_risk_category": "Overall drought risk",
    "hazard_score": "Drought conditions",
    "hazard_quality": "Drought-condition data quality",
    "food_security_score": "Food-security conditions",
    "food_security_quality": "Food-security data quality",
    "vulnerability_score": "Vulnerability to drought impacts",
    "vulnerability_index": "Vulnerability to drought impacts",
    "ipc_like_phase": "Food-security classification",
    "component_availability": "Data availability",
    "official_ipc_observation": "Official food-security observation",
}


def display_frame(frame):
    return frame.rename(columns={
        column: DISPLAY_COLUMNS[column]
        for column in frame.columns
        if column in DISPLAY_COLUMNS
    })


st.subheader("Validated artifact lineage")
responsive_table(display_frame(manifest_inventory()))
st.caption("Manifest status is validated before display. Synthetic provenance is explicit; it does not represent official observations or independently validated operational forecasts.")
st.subheader("Artifact inventory")
artifact_labels = {
    "indices": "Food-security and vulnerability records",
    "features": "Rainfall and drought indicators",
    "forecasts": "Forecast likelihood records",
    "historical_dri": "Historical overall drought risk",
    "forward_dri": "Forecast overall drought risk",
}
inventory = {"artifact": [artifact_labels.get(name, name) for name in data], "rows": [len(frame) for frame in data.values()], "columns": [len(frame.columns) for frame in data.values()]}
responsive_table(inventory, numeric_columns={"rows", "columns"})
for name in ["indices", "features", "forecasts", "historical_dri", "forward_dri"]:
    st.subheader(artifact_labels[name])
    frame = county_filter(data[name], county_id)
    responsive_table(display_frame(frame.head(100)))
    download_pair(artifact_labels[name].lower(), frame, f"dews_{name}")