import streamlit as st

st.set_page_config(
    page_title="Drought Forecasts | Kenya ASAL DEWS",
    page_icon="📈",
    layout="wide",
)

st.title("Drought Forecasts")
st.caption("Experimental machine-learning drought outlooks")

st.info(
    "Forecasting is under development. "
    "Experimental predictions for 1-, 2-, and 3-month lead times "
    "will appear here after model development and validation."
)
