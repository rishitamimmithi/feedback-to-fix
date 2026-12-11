"""Streamlit page: ask the docs assistant, then rate the answer.

Run (with the API running on :8000):  streamlit run app/ui/app.py
"""

import json
import random
import sys
from pathlib import Path

# `streamlit run` puts app/ui on the import path, not the project root; add it so `import app...` works.
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from app.ui import client  # noqa: E402

RATINGS = {"👍 Helpful": 1, "😐 Neutral": 0, "👎 Not helpful": -1}
TARGET = 100  # Phase 2 goal: human feedback items
QUESTIONS_FILE = ROOT / "data" / "questions" / "questions_v1.jsonl"
INSTRUCTIONS_FILE = ROOT / "data" / "feedback" / "RATER_INSTRUCTIONS.md"


def consent_note() -> str:
    """The consent section of the rater instructions, shown in the app so the two never differ."""
    text = INSTRUCTIONS_FILE.read_text(encoding="utf-8")
    start = text.index("**Before you start (consent):**")
    end = text.index("In the app, tick")
    return text[start:end].strip()


@st.cache_data
def suggested_questions() -> list[str]:
    return [json.loads(line)["question"] for line in QUESTIONS_FILE.read_text(encoding="utf-8").splitlines()]


def nickname_changed() -> None:
    # Raters share one laptop: a tick belongs to the person who gave it, not to the next nickname.
    st.session_state["consent"] = False


def next_rater() -> None:
    for key in ("rater", "consent"):
        st.session_state[key] = "" if key == "rater" else False
    for key in ("result", "saved_feedback_id", "question"):
        st.session_state.pop(key, None)


st.set_page_config(page_title="Kubeflow Docs Assistant")
st.title("Kubeflow Docs Assistant")
st.caption("Research prototype. Answers can be wrong. Your rating and comments are stored to study how to fix it.")

with st.sidebar:
    st.text_input("Your nickname (optional, no real names)", key="rater", max_chars=40, on_change=nickname_changed)
    with st.expander("Consent note (please read)"):
        st.markdown(consent_note())
    st.checkbox("I have read the consent note and agree", key="consent")
    st.button("Next rater (clears nickname and consent)", key="next_rater", on_click=next_rater)
    stats = client.get_stats()
    if stats:
        st.metric("Human feedback collected", f"{stats['human_feedback']} / {TARGET}")
        st.caption(f"{stats['human_feedback_with_comment']} with a comment · {stats['human_raters']} nicknamed raters")
    # Neutral on purpose: naming problem types here would prime raters towards our taxonomy labels
    # and inflate later classification/discovery results.
    st.markdown("**Tip:** in your own words, say what was wrong or what was good. "
                "It's fine to mention several things in one comment.")

if st.button("🎲 Suggest a question"):
    st.session_state["question"] = random.choice(suggested_questions())
question = st.text_input("Ask a question about Kubeflow Pipelines or Trainer", key="question")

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

    if "saved_feedback_id" in st.session_state:
        st.success(f"Thanks! Feedback #{st.session_state['saved_feedback_id']} saved. Ask another question above.")
    else:
        with st.form("feedback"):
            st.subheader("Was this answer helpful?")
            label = st.radio("Rating", list(RATINGS), horizontal=True)
            comment = st.text_area("What was wrong or right? (optional)")
            edited = st.text_area("Corrected answer (optional)")
            submitted = st.form_submit_button("Send feedback")
            if submitted and not st.session_state.get("consent"):
                st.error("Please read the consent note in the sidebar and tick the box first. Nothing was saved.")
            elif submitted:
                saved = client.post_feedback(result["answer_id"], RATINGS[label], comment, edited,
                                             st.session_state.get("rater", ""), consent=True)
                st.session_state["saved_feedback_id"] = saved["feedback_id"]
                st.rerun()
