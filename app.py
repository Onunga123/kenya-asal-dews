import streamlit as st

st.set_page_config(
    page_title="Kenya ASAL Drought Early Warning System",
    page_icon="🌦️",
    layout="wide",
)

st.title("Kenya ASAL Drought Early Warning System")
st.caption("AI-Assisted Drought Early Warning and Decision Support System")

st.info(
    "The application is under development. "
    "Data ingestion, drought indicators, forecasting, and risk assessment "
    "will be introduced in subsequent development phases."
)

st.warning("SYNTHETIC NDMA DEMONSTRATION DATA — ILLUSTRATIVE ONLY. NOT OFFICIAL NDMA BULLETINS OR OBSERVATIONS.")

st.markdown("### Geographic coverage")
st.write(
    "Turkana · Marsabit · Wajir · Mandera · Garissa · Isiolo"
)
