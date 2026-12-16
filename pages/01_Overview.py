import streamlit as st

from src.phase6.ui import data_status, disclosure, get_data, page, render_overview

page(
    "National drought situation",
    "A national view of drought conditions and what to expect across Kenya's six ASAL counties.",
    "MONITOR CONDITIONS · UNDERSTAND RISKS · SUPPORT ACTION",
)
data = get_data()
data_status(data)
disclosure()
render_overview(data)