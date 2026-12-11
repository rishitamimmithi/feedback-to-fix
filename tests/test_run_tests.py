from app.rag.retrieve import RetrievedChunk
from pipeline import run_tests as rt

T = {"id": "t_001", "question": "q", "must_retrieve_from": ["pipelines/user-guides/"],
     "must_not_retrieve_from": ["pipelines/legacy-v1/"]}


def test_retrieval_checks():
    assert rt.check_retrieval(T, ["pipelines/user-guides/a.md#001"]) == []
    assert rt.check_retrieval(T, ["pipelines/legacy-v1/b.md#002", "x/y.md#000"]) == [
        "nothing retrieved from ['pipelines/user-guides/']", "retrieved 1 chunk(s) from pipelines/legacy-v1/"]


def test_answer_checks():
    t = {"answer_must_contain_code": True, "answer_must_contain": ["kfp dsl compile"],
         "answer_must_not_contain": ["ContainerOp"], "must_not_refuse": True}
    assert rt.check_answer(t, "Run:\n```\nKFP dsl compile --py p.py\n```") == []
    assert rt.check_answer(t, "I couldn’t find that; ContainerOp maybe") == [
        "no code block in answer", "answer lacks 'kfp dsl compile'", "answer contains 'ContainerOp'", "answer refused"]


def chunk(i):
    return RetrievedChunk(i, "t", 0.5, {})


def test_run_one_skips_answer_for_cheap_configs_and_flips():
    t = {**T, "answer_must_contain_code": True}
    retrieved = {"baseline": ["pipelines/legacy-v1/b.md#002"], "fix_a": ["pipelines/user-guides/a.md#001"],
                 "fix_abc": ["pipelines/user-guides/a.md#001"]}
    answers = {"pipelines/legacy-v1/b.md#002": "no code", "pipelines/user-guides/a.md#001": "```x```"}
    calls = []

    def answer_fn(q, chunks):
        calls.append(q)
        return answers[chunks[0].id]

    rows = [rt.run_one(t, cfg, lambda q, c: [chunk(i) for i in retrieved[c]], answer_fn)
            for cfg in ("baseline", "fix_a", "fix_abc")]
    assert [r["status"] for r in rows] == ["fail", "not_run", "pass"]
    assert [r["retrieval_status"] for r in rows] == ["fail", "pass", "pass"]
    assert rows[1]["answer"] is None and len(calls) == 2          # fix_a: retrieval only, no LLM call
    f = rt.flips(rows, "baseline", "fix_abc")
    assert f[0]["from"] == "fail" and f[0]["to"] == "pass" and "no code block in answer" in f[0]["before_fails"]
    assert rt.flips(rows, "baseline", "fix_a") == []              # full verdict not run on fix_a: never compared
    assert len(rt.flips(rows, "baseline", "fix_a", "retrieval_status")) == 1


def test_answer_only_test_is_not_run_on_retrieval_only_configs():
    t = {"id": "t_002", "question": "q", "must_not_refuse": True}
    row = rt.run_one(t, "fix_b", lambda q, c: [chunk("a.md#000")], lambda q, ch: 1 / 0)
    assert row["status"] == "not_run" and row["retrieval_status"] == "not_run"
    rep = rt.summarise([row], [t], "synthetic")
    assert rep["per_config"]["fix_b"]["full_tests"]["run"] == 0 and rep["status"] == "SYNTHETIC — not a headline result"


def test_retrieval_flips_list_only_retrieval_reasons_even_for_old_cached_rows():
    from pipeline.run_tests import flips
    old_style = [{"test": "t1", "config": "baseline", "retrieval_status": "fail", "status": "fail",
                  "fails": ["retrieved 4 chunk(s) from pipelines/legacy-v1/", "no code block in answer"]},
                 {"test": "t1", "config": "fix_a_hard", "retrieval_status": "pass", "status": "not_run", "fails": [],
                  "retrieval_fails": []}]
    f = flips(old_style, "baseline", "fix_a_hard", "retrieval_status")
    assert f == [{"test": "t1", "from": "fail", "to": "pass",
                  "before_fails": ["retrieved 4 chunk(s) from pipelines/legacy-v1/"], "after_fails": []}]
