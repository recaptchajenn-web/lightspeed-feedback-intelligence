import streamlit as st

from app_data import EDA_REPORT, eda_report_html

with st.container(horizontal=True, vertical_alignment="center"):
    st.subheader("Full exploratory data analysis", anchor=False)
    st.download_button(
        "Download report",
        data=eda_report_html(),
        file_name=EDA_REPORT.name,
        mime="text/html",
        icon=":material/download:",
        type="tertiary",
    )
st.caption(
    "Twelve sections built by `python pipeline.py --eda`: dataset overview, profiling, data quality, "
    "volume, ticket and score distributions, satisfaction, merchants, trends, statistical tests, "
    "outliers and methodology. Scroll inside the report to read it."
)

st.iframe(
    eda_report_html(),
    height=1400,
    alt="Full exploratory data analysis report with tables and charts for all 12 sections",
)
