import streamlit as st

st.set_page_config(
    page_title="Drought Risk Assessment | Kenya ASAL DEWS",
    page_icon="⚠️",
    layout="wide",
)

st.title("Drought Risk Assessment")
st.caption("Composite Drought Risk Index and vulnerability indicators")

st.info(
    "Risk assessment is under development. "
    "County-level drought hazard, exposure, and vulnerability indicators "
    "will be presented separately before being combined into a "
    "documented provisional Drought Risk Index."
)
