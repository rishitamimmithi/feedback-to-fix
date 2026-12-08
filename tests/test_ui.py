from streamlit.testing.v1 import AppTest

import app.ui.client as client

FAKE_ASK = {"answer_id": 7, "answer": "Use `compiler.Compiler().compile(...)`.", "model": "m", "rag_version": "v",
            "chunks": [{"id": "pipelines/compile.md#002", "path": "pipelines/compile.md",
                        "version": "v2", "kind": "code", "score": 0.7}]}


def test_ask_then_rate_flow(monkeypatch):
    sent = {}
    monkeypatch.setattr(client, "post_ask", lambda q: FAKE_ASK)

    def fake_feedback(answer_id, rating, comment, edited):
        sent.update(answer_id=answer_id, rating=rating, comment=comment)
        return {"feedback_id": 42}
    monkeypatch.setattr(client, "post_feedback", fake_feedback)

    at = AppTest.from_file("../app/ui/app.py").run()
    at.text_input[0].input("How do I compile a pipeline?")
    at.button[0].click().run()
    assert "compiler.Compiler" in at.markdown[0].value

    at.radio[0].set_value("👎 Not helpful")
    at.text_area[0].input("shows v1 code")
    at.button[1].click().run()  # form submit button

    assert sent == {"answer_id": 7, "rating": -1, "comment": "shows v1 code"}
    assert "Feedback #42 saved" in at.success[0].value
