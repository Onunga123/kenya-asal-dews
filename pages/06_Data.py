import streamlit as st

from src.phase6.data import county_filter, manifest_inventory
from src.phase6.ui import data_status, disclosure, download_pair, get_data, page, sidebar_filters

page("Downloads & Data", "Validated artifact lineage, provenance and downloadable Phase 3–5 outputs")
data = get_data()
county_id, _ = sidebar_filters(data)
data_status(data)
disclosure()
st.subheader("Validated artifact lineage")
st.dataframe(manifest_inventory(), use_container_width=True, hide_index=True)
st.caption("Manifest status is validated before display. Synthetic provenance is explicit; it does not represent official observations or independently validated operational forecasts.")
st.subheader("Artifact inventory")
st.dataframe({"artifact": list(data), "rows": [len(frame) for frame in data.values()], "columns": [len(frame.columns) for frame in data.values()]}, use_container_width=True, hide_index=True)
for name in ["indices", "features", "forecasts", "historical_dri", "forward_dri"]:
    st.subheader(name.replace("_", " ").title())
    frame = county_filter(data[name], county_id)
    st.dataframe(frame.head(100), use_container_width=True, hide_index=True)
    download_pair(name, frame, f"dews_{name}")