import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.main import app, get_db, get_rag
from app.db.models import Answer, Feedback
from app.db.session import init_db, make_engine, make_session_factory
from app.rag.retrieve import RetrievedChunk

FAKE_CHUNK = RetrievedChunk(id="pipelines/compile.md#002", text="compile...", score=0.71,
                            metadata={"path": "pipelines/compile.md", "version": "v2", "kind": "code"})


def fake_rag(question: str) -> dict:
    return {"answer": f"answer to: {question}", "chunks": [FAKE_CHUNK], "model": "fake-model", "rag_version": "test"}


@pytest.fixture
def session_factory():
    engine = make_engine("sqlite://")  # fresh in-memory DB per test
    init_db(engine)
    return make_session_factory(engine)


@pytest.fixture
def client(session_factory):
    def override_db():
        s = session_factory()
        try:
            yield s
        finally:
            s.close()
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_rag] = lambda: fake_rag
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_ask_returns_answer_and_stores_row(client, session_factory):
    r = client.post("/ask", json={"question": "How do I compile a pipeline?"})
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "answer to: How do I compile a pipeline?"
    assert body["chunks"][0] == {"id": "pipelines/compile.md#002", "path": "pipelines/compile.md",
                                 "version": "v2", "kind": "code", "score": 0.71}
    with session_factory() as s:
        row = s.get(Answer, body["answer_id"])
        assert row.chunk_ids == ["pipelines/compile.md#002"] and row.model == "fake-model"


def test_ask_rejects_too_short_question(client):
    assert client.post("/ask", json={"question": "a"}).status_code == 422


def test_feedback_is_stored_as_human(client, session_factory):
    answer_id = client.post("/ask", json={"question": "How do I compile?"}).json()["answer_id"]
    r = client.post("/feedback", json={"answer_id": answer_id, "rating": -1,
                                       "comment": "wrong version, shows v1 code", "edited_answer": "",
                                       "consent": True})
    assert r.status_code == 201
    with session_factory() as s:
        fb = s.scalars(select(Feedback)).one()
        assert (fb.answer_id, fb.rating, fb.source, fb.consent) == (answer_id, -1, "human", True)
        assert fb.comment == "wrong version, shows v1 code"
        assert fb.edited_answer is None  # empty string from the UI becomes NULL


def test_feedback_for_unknown_answer_is_404(client):
    assert client.post("/feedback", json={"answer_id": 999, "rating": 1, "consent": True}).status_code == 404


def test_feedback_without_consent_is_refused_and_not_stored(client, session_factory):
    answer_id = client.post("/ask", json={"question": "How do I compile?"}).json()["answer_id"]
    for body in ({}, {"consent": False}):
        r = client.post("/feedback", json={"answer_id": answer_id, "rating": -1, "comment": "c", **body})
        assert r.status_code == 422 and "consent" in r.text
    with session_factory() as s:
        assert s.scalars(select(Feedback)).all() == []


@pytest.mark.parametrize("bad", [{"rating": 2}, {"rating": 1, "source": "llm"}])
def test_feedback_rejects_invalid_values(client, bad):
    answer_id = client.post("/ask", json={"question": "How do I compile?"}).json()["answer_id"]
    assert client.post("/feedback", json={"answer_id": answer_id, "consent": True, **bad}).status_code == 422


def test_stats_counts_human_feedback_and_raters(client):
    a = client.post("/ask", json={"question": "How do I compile?"}).json()["answer_id"]
    client.post("/feedback", json={"answer_id": a, "rating": 1, "rater": " rish ", "consent": True})
    client.post("/feedback", json={"answer_id": a, "rating": -1, "comment": "old v1 code", "rater": "friend1", "consent": True})
    assert client.post("/feedback", json={"answer_id": a, "rating": 0, "comment": "meh", "source": "synthetic",
                                          "consent": True}).status_code == 422
    assert client.get("/stats").json() == {"answers": 1, "human_feedback": 2,
                                           "human_feedback_with_comment": 1, "human_raters": 2}


def test_stats_ignores_feedback_stored_without_consent(client, session_factory):
    a = client.post("/ask", json={"question": "How do I compile?"}).json()["answer_id"]
    client.post("/feedback", json={"answer_id": a, "rating": 1, "consent": True})
    with session_factory() as s:      # a row from before the consent column existed
        s.add(Feedback(answer_id=a, rating=-1, comment="old", consent=False))
        s.commit()
    assert client.get("/stats").json()["human_feedback"] == 1


def _results_root(tmp_path):
    import json
    from app.api.main import get_results_root
    units = [{"units": [{"label": "retrieval.outdated_version", "polarity": "problem"},
                        {"label": "retrieval.outdated_version", "polarity": "problem"},
                        {"label": "praise", "polarity": "praise"},
                        {"label": "answer.wrong_command", "polarity": "problem"}]}, {"units": None}]
    (tmp_path / "data" / "processed").mkdir(parents=True)
    (tmp_path / "data" / "processed" / "units_synthetic_v1.jsonl").write_text("".join(json.dumps(u) + "\n" for u in units))
    for day, passed in (("2026-12-09", 1), ("2026-12-11", 2)):
        d = tmp_path / "results" / f"run_{day}"
        d.mkdir(parents=True)
        (d / "phase6_synthetic_report.json").write_text(json.dumps({
            "tests": 6, "per_config": {"baseline": {"retrieval_checks": {"run": 6, "pass": 4, "fail": 2},
                                                    "full_tests": {"run": 6, "pass": passed, "fail": 6 - passed}}},
            "retrieval_flips_vs_baseline": {}, "full_test_flips_vs_baseline": {"fix_abc": [{"test": "t_025"}]}}))
    app.dependency_overrides[get_results_root] = lambda: tmp_path


def test_themes_counts_problem_units_per_label(client, tmp_path):
    _results_root(tmp_path)
    r = client.get("/themes", params={"source": "synthetic"}).json()
    assert r["themes"] == [{"label": "retrieval.outdated_version", "units": 2}, {"label": "answer.wrong_command", "units": 1}]
    assert r["problem_units"] == 3 and r["status"] == "SYNTHETIC — not a headline result"
    assert client.get("/themes").status_code == 404                 # default source = human, none yet
    assert client.get("/themes", params={"source": "llm"}).status_code == 422


def test_tests_report_returns_the_latest_run_and_the_trend(client, tmp_path):
    _results_root(tmp_path)
    r = client.get("/tests/report", params={"source": "synthetic"}).json()
    assert r["run"] == "2026-12-11" and r["per_config"]["baseline"]["full_tests"]["pass"] == 2
    assert r["full_test_flips_vs_baseline"] == {"fix_abc": [{"test": "t_025"}]}
    full = [t for t in r["trend"] if t["kind"] == "full_tests"]
    assert [(t["run"], t["pass_rate"]) for t in full] == [("2026-12-09", 0.167), ("2026-12-11", 0.333)]
    assert client.get("/tests/report").status_code == 404
