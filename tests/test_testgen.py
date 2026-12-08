import json

from app.feedback.schema import FeedbackItem
from pipeline import testgen as tg

PAGES = [
    {"path": "pipelines/user-guides/compile.md", "version": "v2", "text": "Run kfp dsl compile --py pipeline.py"},
    {"path": "pipelines/legacy-v1/sdk/old.md", "version": "v1-legacy", "text": "Use ContainerOp and kfp v1 magic"},
]
Q = "How do I compile a pipeline?"


def spec(**kw):
    base = {"question": Q, "rationale": "guards the invented command"}
    return tg.TestSpec(**{**base, **kw})


def test_folders():
    assert tg.folders(PAGES) == ["pipelines/", "pipelines/legacy-v1/", "pipelines/legacy-v1/sdk/", "pipelines/user-guides/"]


def test_valid_test_passes():
    s = spec(must_retrieve_from=["pipelines/user-guides/"], must_not_retrieve_from=["pipelines/legacy-v1/"],
             answer_must_contain=["kfp dsl compile"])
    assert tg.validity_problems(s, Q, PAGES) == []


def test_invalid_tests_are_rejected_with_reasons():
    assert tg.validity_problems(spec(), Q, PAGES) == ["no checks"]
    r = tg.validity_problems(spec(must_retrieve_from=["pipelines/nope/"]), Q, PAGES)
    assert r == ["path prefix not in snapshot: pipelines/nope/"]
    # a string that only appears in v1 docs is not something a correct current answer must contain
    r = tg.validity_problems(spec(answer_must_contain=["ContainerOp"]), Q, PAGES)
    assert r == ["required string not in current docs: 'ContainerOp'"]
    r = tg.validity_problems(spec(question="Something else?", must_not_refuse=True), Q, PAGES)
    assert r == ["question was changed"]
    r = tg.validity_problems(spec(must_retrieve_from=["pipelines/"], must_not_retrieve_from=["pipelines/"]), Q, PAGES)
    assert r == ["same prefix required and forbidden"]


def item(fid, q):
    return FeedbackItem(id=fid, source="synthetic", question=q, answer="a", chunk_ids=["x#001"], rag_version="v",
                        answer_model="m", rating=-1, comment="c", created_at="2026-12-08T00:00:00Z")


def test_group_problems_keeps_only_problem_units():
    items = {"syn_0001": item("syn_0001", Q), "syn_0002": item("syn_0002", Q), "syn_0003": item("syn_0003", "Other?")}
    records = [
        {"feedback_id": "syn_0001", "units": [{"text": "wrong cmd", "polarity": "problem", "label": "answer.wrong_command"},
                                               {"text": "nice", "polarity": "praise", "label": "praise"}]},
        {"feedback_id": "syn_0002", "units": [{"text": "v1 page", "polarity": "problem", "label": "retrieval.outdated_version"}]},
        {"feedback_id": "syn_0003", "units": [{"text": "great", "polarity": "praise", "label": "praise"}]},
    ]
    groups = tg.group_problems(records, items)
    assert list(groups) == [Q]
    assert groups[Q]["feedback_ids"] == ["syn_0001", "syn_0002"] and len(groups[Q]["problems"]) == 2


def test_messages_include_problems_and_folders():
    g = {"problems": [{"text": "wrong cmd", "label": "answer.wrong_command"}], "feedback_ids": ["syn_0001"],
         "item": item("syn_0001", Q)}
    msgs = tg.build_messages(Q, g, ["pipelines/"])
    assert "[answer.wrong_command] wrong cmd" in msgs[1]["content"] and "pipelines/" in msgs[1]["content"]
    json.loads(msgs[0]["content"].split("Return ONLY JSON:")[1])   # schema example in the prompt is valid JSON


def test_generate_resumes_from_cache(tmp_path, monkeypatch):
    import json as _json

    from app.ratelimit import DailyBudgetExhausted

    q2 = "How do I pass data between components?"
    items = {"syn_0001": item("syn_0001", Q), "syn_0002": item("syn_0002", q2)}
    records = [{"feedback_id": fid, "units": [{"text": "wrong", "polarity": "problem", "label": "answer.wrong_command"}]}
               for fid in items]
    (tmp_path / "data" / "processed").mkdir(parents=True)
    (tmp_path / "data" / "processed" / "units_synthetic_v1.jsonl").write_text("\n".join(_json.dumps(r) for r in records))
    monkeypatch.setattr(tg, "ROOT", tmp_path)
    monkeypatch.setattr(tg, "load_pages", lambda: PAGES)
    monkeypatch.setattr("app.feedback.load.load_synthetic", lambda: list(items.values()))
    spec_json = lambda q: _json.dumps({"question": q, "must_not_retrieve_from": ["pipelines/legacy-v1/"],
                                       "rationale": "no v1 pages"})
    calls = []

    def chat_then_limit(messages, purpose, extra_body=None, **kw):
        calls.append(1)
        if len(calls) > 1:
            raise DailyBudgetExhausted("limit")
        return spec_json(Q)          # sorted order: Q ("How do I compile...") comes first

    import pytest as _pytest
    with _pytest.raises(DailyBudgetExhausted):
        tg.generate("synthetic", chat_then_limit)
    cache = tmp_path / "regression_tests" / "synthetic" / "generated_v1.jsonl"
    assert len(cache.read_text().splitlines()) == 1

    second = []
    summary = tg.generate("synthetic", lambda m, purpose, extra_body=None, **kw: second.append(1) or spec_json(q2))
    assert len(second) == 1                                   # only the missing question was asked
    assert summary == {"questions_with_problems": 2, "questions_used": 2, "valid": 2, "rejected": 0, "generation_failed": 0}



def test_select_questions_covers_every_label_then_fills_by_size():
    def g(*labels):
        return {"problems": [{"label": l, "text": "x"} for l in labels]}
    groups = {"a?": g("x", "x", "x"), "b?": g("y"), "c?": g("x", "z"), "d?": g("x", "x", "x", "x")}
    assert tg.select_questions(groups, None) == ["a?", "b?", "c?", "d?"]
    # rarest first: y -> b?, z -> c?, then x already covered by c?; fill with the largest (d?)
    assert tg.select_questions(groups, 3) == ["b?", "c?", "d?"]
    assert tg.select_questions(groups, 1) == ["b?"]
