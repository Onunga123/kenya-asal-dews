"""Streamlit entry point for the six-page Kenya Drought Early Warning System."""
import streamlit as st


st.set_page_config(
    page_title="Kenya ASAL DEWS",
    page_icon="🌍",
    layout="wide",
    initial_sidebar_state="expanded",
)

pages = st.navigation(
    {
        "Kenya Drought Early Warning System": [
            st.Page("pages/01_Overview.py", title="Overview", icon="🌍", default=True),
            st.Page("pages/02_County.py", title="County Monitor", icon="📍"),
            st.Page("pages/03_Forecast.py", title="Forecasts", icon="📈"),
            st.Page("pages/08_Map.py", title="Risk Map", icon="🗺️"),
            st.Page("pages/05_FoodSecurity.py", title="Food Security", icon="🌾"),
            st.Page("pages/09_Alerts.py", title="Decision Support", icon="✅"),
        ],
    },
    position="sidebar",
)
pages.run()
