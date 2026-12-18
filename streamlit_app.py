"""Streamlit entry point: interactive dashboard and the full EDA report.

Run locally with:  streamlit run streamlit_app.py
The app only reads committed results (outputs_v4_full/ and outputs/). It makes no API calls.
"""
import streamlit as st

st.set_page_config(page_title="Lightspeed feedback intelligence", page_icon=":material/insights:", layout="wide")

page = st.navigation(
    [
        st.Page(
            "app_pages/dashboard.py",
            title="Dashboard",
            icon=":material/dashboard:",
            default=True,
            help="Feedback volume, AI coverage, themes and sentiment, stakeholder actions and channel scorecards "
                 "for September to November 2026.",
        ),
        st.Page(
            "app_pages/eda_report.py",
            title="EDA report",
            icon=":material/analytics:",
            help="The full 12-section exploratory data analysis: profiling, data quality, distributions, "
                 "satisfaction, merchants, trends, statistics and outliers.",
        ),
    ],
    position="top",
)

st.title("Lightspeed feedback intelligence", anchor=False)
st.caption(
    "Support tickets, surveys and App Store reviews, September to November 2026. "
    "All data is synthetic, supplied for a technical assessment."
)

page.run()
