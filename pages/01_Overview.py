import streamlit as st

from src.phase6.ui import data_status, disclosure, get_data, page, render_overview

page("Overview", "National drought-risk position and forward signals across the six target ASAL counties")
data = get_data()
data_status(data)
disclosure()
render_overview(data)