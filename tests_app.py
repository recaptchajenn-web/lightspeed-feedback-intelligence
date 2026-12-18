"""Smoke test: both Streamlit pages render without exceptions for every channel. Run: python tests_app.py"""
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent / "streamlit_app.py")

at = AppTest.from_file(APP, default_timeout=60).run()
assert not at.exception, at.exception
for channel in ("all", "support", "survey", "review"):
    at.segmented_control(key="channel").set_value(channel).run()
    assert not at.exception, (channel, at.exception)
    print(f"Dashboard OK: {channel} -> {[m.value for m in at.metric]}")

at.switch_page("app_pages/eda_report.py").run()
assert not at.exception, at.exception
print("EDA report page OK")
