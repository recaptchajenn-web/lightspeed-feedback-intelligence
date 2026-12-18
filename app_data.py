"""Cached loaders shared by the Streamlit pages. They only read committed result files."""
from pathlib import Path

import pandas as pd
import streamlit as st

from reports import load_metrics

ROOT = Path(__file__).resolve().parent
AI_RESULTS = ROOT / "outputs_v4_full"
EDA_REPORT = ROOT / "outputs" / "EDA_Full_Report.html"
SOURCES = {"support": "Support tickets", "survey": "Surveys", "review": "App Store reviews"}


@st.cache_data(show_spinner="Loading results...")
def metrics() -> dict[str, pd.DataFrame]:
    """Shareable metric tables from the completed full-dataset v4 run."""
    return load_metrics(AI_RESULTS)


@st.cache_data(show_spinner="Loading the EDA report...")
def eda_report_html() -> str:
    return EDA_REPORT.read_text(encoding="utf-8")
