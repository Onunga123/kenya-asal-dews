import streamlit as st

st.set_page_config(
    page_title="Food Security | Kenya ASAL DEWS",
    page_icon="🌾",
    layout="wide",
)

st.title("Food Security Monitoring")
st.caption("Integrated Food Security Phase Classification (IPC)")

st.info(
    "Food-security monitoring is under development. "
    "Verified IPC analysis data will be displayed with its reporting "
    "period, geographic coverage, population estimates, and provenance. "
    "IPC classifications will remain distinct from meteorological "
    "drought measurements."
)
