import importlib.util
from pathlib import Path

from app.rag.retrieve import RetrievedChunk

spec = importlib.util.spec_from_file_location("fix_diagnostic", Path(__file__).parents[1] / "scripts" / "fix_diagnostic.py")
fd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fd)


def c(cid, version, kind, text="t", **meta):
    return RetrievedChunk(cid, text, 0.5, {"version": version, "kind": kind, **meta})


def test_measure():
    lead = c("a.md#001", "v2", "prose", "Run this:", next_is_code=True)
    m = fd.measure([c("o.md#000", "v1-legacy", "prose"), lead])
    assert m == {"top1_v1": True, "v1_slots": 1, "slots": 2, "orphan_lead_in": True, "has_code": False}
    m = fd.measure([lead, c("a.md#002", "v2", "code")])
    assert m["orphan_lead_in"] is False and m["has_code"] is True


def test_neutral_in_scope_only(tmp_path):
    p = tmp_path / "q.jsonl"
    p.write_text('{"question": "a", "version_hint": "neutral", "scope": "in"}\n'
                 '{"question": "b", "version_hint": "v2", "scope": "in"}\n'
                 '{"question": "c", "version_hint": "neutral", "scope": "out"}\n')
    assert fd.neutral_questions(p) == ["a"]
