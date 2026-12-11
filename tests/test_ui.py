from streamlit.testing.v1 import AppTest

import app.ui.client as client

FAKE_ASK = {"answer_id": 7, "answer": "Use `compiler.Compiler().compile(...)`.", "model": "m", "rag_version": "v",
            "chunks": [{"id": "pipelines/compile.md#002", "path": "pipelines/compile.md",
                        "version": "v2", "kind": "code", "score": 0.7}]}
FAKE_STATS = {"answers": 3, "human_feedback": 12, "human_feedback_with_comment": 5, "human_raters": 2}


def setup(monkeypatch, stats=FAKE_STATS):
    sent = {}
    monkeypatch.setattr(client, "post_ask", lambda q: {**FAKE_ASK, "asked": q})

    def fake_feedback(answer_id, rating, comment, edited, rater="", consent=False):
        sent.update(answer_id=answer_id, rating=rating, comment=comment, rater=rater, consent=consent)
        return {"feedback_id": 42}
    monkeypatch.setattr(client, "post_feedback", fake_feedback)
    monkeypatch.setattr(client, "get_stats", lambda: stats)
    return sent


def test_ask_then_rate_flow(monkeypatch):
    sent = setup(monkeypatch)
    at = AppTest.from_file("../app/ui/app.py").run()
    at.sidebar.text_input[0].input("rish").run()
    at.sidebar.checkbox[0].check()
    at.text_input(key="question").input("How do I compile a pipeline?")
    at.button[1].click().run()      # button[0] = suggest, button[1] = Ask
    assert "compiler.Compiler" in at.markdown[0].value

    at.radio[0].set_value("👎 Not helpful")
    at.text_area[0].input("shows v1 code")
    at.button[2].click().run()      # form submit

    assert sent == {"answer_id": 7, "rating": -1, "comment": "shows v1 code", "rater": "rish", "consent": True}
    assert "Feedback #42 saved" in at.success[0].value
    assert len(at.radio) == 0       # form is hidden after sending, so the same answer isn't rated twice by accident


def test_feedback_is_not_sent_without_consent(monkeypatch):
    sent = setup(monkeypatch)
    at = AppTest.from_file("../app/ui/app.py").run()
    at.text_input(key="question").input("How do I compile a pipeline?")
    at.button[1].click().run()
    at.text_area[0].input("shows v1 code")
    at.button[2].click().run()
    assert sent == {} and "consent" in at.error[0].value and len(at.radio) == 1   # form still open
    at.sidebar.checkbox[0].check().run()
    at.button[2].click().run()
    assert sent["consent"] is True and "Feedback #42 saved" in at.success[0].value


def test_consent_does_not_carry_over_to_the_next_rater(monkeypatch):
    sent = setup(monkeypatch)
    at = AppTest.from_file("../app/ui/app.py").run()
    at.sidebar.text_input[0].input("rish").run()
    at.sidebar.checkbox[0].check().run()
    at.sidebar.text_input[0].input("sam").run()          # a different person types a nickname
    assert at.sidebar.checkbox[0].value is False
    at.sidebar.checkbox[0].check().run()
    at.button(key="next_rater").click().run()             # explicit hand-over
    assert at.sidebar.checkbox[0].value is False and at.sidebar.text_input[0].value == ""
    at.text_input(key="question").input("How do I compile a pipeline?")
    at.button[1].click().run()
    at.button[2].click().run()
    assert sent == {} and "consent" in at.error[0].value


def test_app_shows_the_same_consent_note_as_the_rater_instructions(monkeypatch):
    setup(monkeypatch)
    at = AppTest.from_file("../app/ui/app.py").run()
    shown = " ".join(m.value for m in at.sidebar.expander[0].markdown)
    assert "private GitHub repository" in shown and "rater_01" in shown


def test_suggest_button_fills_a_question(monkeypatch):
    setup(monkeypatch)
    at = AppTest.from_file("../app/ui/app.py").run()
    at.button[0].click().run()
    assert at.text_input(key="question").value.endswith("?")


def test_sidebar_shows_progress_and_survives_missing_api(monkeypatch):
    setup(monkeypatch)
    at = AppTest.from_file("../app/ui/app.py").run()
    assert at.sidebar.metric[0].value == "12 / 100"
    setup(monkeypatch, stats=None)
    at = AppTest.from_file("../app/ui/app.py").run()
    assert not at.exception and len(at.sidebar.metric) == 0


def test_rater_guidance_does_not_name_taxonomy_labels(monkeypatch):
    setup(monkeypatch)
    at = AppTest.from_file("../app/ui/app.py").run()
    page_text = " ".join(m.value.lower() for m in at.markdown) + " ".join(c.value.lower() for c in at.caption)
    for primed in ["version", "missing code", "wrong command", "hallucinat", "table"]:
        assert primed not in page_text
