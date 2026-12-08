"""Streamlit page: ask the docs assistant, then rate the answer.

Run (with the API running on :8000):  streamlit run app/ui/app.py
"""

import sys
from pathlib import Path

# `streamlit run` puts app/ui on the import path, not the project root; add it so `import app...` works.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from app.ui import client  # noqa: E402

RATINGS = {"👍 Helpful": 1, "😐 Neutral": 0, "👎 Not helpful": -1}

st.set_page_config(page_title="Kubeflow Docs Assistant")
st.title("Kubeflow Docs Assistant")
st.caption("Research prototype. Your rating and comments are stored to improve the assistant.")

question = st.text_input("Ask a question about Kubeflow Pipelines or Trainer")
if st.button("Ask", type="primary") and question.strip():
    with st.spinner("Searching the docs..."):
        st.session_state["result"] = client.post_ask(question.strip())
    st.session_state.pop("saved_feedback_id", None)

result = st.session_state.get("result")
if result:
    st.markdown(result["answer"])
    with st.expander(f"Sources ({len(result['chunks'])} chunks)"):
        for c in result["chunks"]:
            st.write(f"`{c['id']}` · {c['version']} · {c['kind']} · score {c['score']:.3f}")

    with st.form("feedback"):
        st.subheader("Was this answer helpful?")
        label = st.radio("Rating", list(RATINGS), horizontal=True)
        comment = st.text_area("What was wrong or right? (optional)")
        edited = st.text_area("Corrected answer (optional)")
        if st.form_submit_button("Send feedback"):
            saved = client.post_feedback(result["answer_id"], RATINGS[label], comment, edited)
            st.session_state["saved_feedback_id"] = saved["feedback_id"]

    if "saved_feedback_id" in st.session_state:
        st.success(f"Thanks! Feedback #{st.session_state['saved_feedback_id']} saved.")
