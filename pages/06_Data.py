import streamlit as st
import pandas as pd

from src.ingestion import synthetic_ndma

st.set_page_config(
    page_title="Data Overview | Kenya ASAL DEWS",
    page_icon="\U0001f30d",
    layout="wide",
)

st.title("Data Overview")
st.caption("Climate, rainfall, and drought-monitoring data")

st.warning("SYNTHETIC RAINFALL DATA \u2014 FOR PROTOTYPE DEMONSTRATION ONLY. NOT OFFICIAL CHIRPS OBSERVATIONS.")
st.error(synthetic_ndma.WARNING)

st.subheader("NDMA demonstration pathway")
st.caption("This isolated dataset is not an official NDMA archive or observation table.")
try:
    ndma_frame = pd.read_parquet(synthetic_ndma.OUTPUT_PATH)
except (FileNotFoundError, OSError):
    ndma_frame = pd.DataFrame()

if ndma_frame.empty:
    st.info("Synthetic NDMA demonstration output is not materialized yet. Run scripts/run_pipeline.ps1.")
else:
    st.write(f"{len(ndma_frame):,} synthetic county-month records; source status is SYNTHETIC for every row.")
    county = st.selectbox("County", sorted(ndma_frame["county_name"].unique()))
    county_frame = ndma_frame[ndma_frame["county_name"] == county].copy()
    st.dataframe(county_frame, use_container_width=True, hide_index=True)
    st.download_button(
        "Download synthetic NDMA demonstration CSV",
        synthetic_ndma.export_csv(county_frame),
        file_name=f"synthetic_ndma_{county.lower()}_2024_2026.csv",
        mime="text/csv",
        help=synthetic_ndma.WARNING,
    )
    st.caption(synthetic_ndma.WARNING)
