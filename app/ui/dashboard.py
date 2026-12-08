"""Streamlit dashboard: top problem themes, feedback over time, regression pass rate per fix.

Run:  streamlit run app/ui/dashboard.py
Reads result files only. Synthetic data is shown only with a warning banner and never mixed with human data.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from app.ui.dashboard_data import load_all  # noqa: E402

st.set_page_config(page_title="Feedback-to-Fix dashboard", layout="wide")
st.title("Feedback-to-Fix dashboard")
source = st.radio("Data source", ["human", "synthetic"], horizontal=True)
data = load_all(source)
if data["banner"]:
    st.warning(f"{data['banner']}: development data written by an LLM, shown only to test the pipeline.")

st.subheader("Top problem themes")
if data["themes"]:
    st.bar_chart(pd.DataFrame(data["themes"]).set_index("label"), horizontal=True)
else:
    st.info("No classified units yet for this source.")

st.subheader("Feedback over time")
if data["per_day"]:
    st.line_chart(pd.DataFrame(data["per_day"]).set_index("day"))
else:
    st.info("No feedback items yet for this source.")

st.subheader("Regression tests: pass rate per RAG config")
st.caption("Retrieval checks run for every config; full tests (with answer checks) only for baseline and fix_abc.")
if data["pass_rates"]:
    df = pd.DataFrame(data["pass_rates"])
    st.dataframe(df, hide_index=True)
    latest = df[df["run"] == df["run"].max()]
    st.bar_chart(latest.pivot(index="config", columns="kind", values="pass_rate"))
else:
    st.info("No regression test runs yet for this source.")
