import importlib.util
from pathlib import Path

from app.rag.chunker import Chunk

spec = importlib.util.spec_from_file_location("acc", Path(__file__).parents[1] / "scripts" / "answer_and_chunk_checks.py")
acc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acc)


def chunk(text, heading="Compile pipelines", kind="prose"):
    return Chunk(id="p.md#000", text=text, path="p.md", version="v2", section="s", title="T", heading=heading, kind=kind)


def test_short_lead_ins_counted_with_and_without_heading():
    long_heading = "A very long section heading that pushes the total past eighty characters ok"
    chunks = [chunk("Compile pipelines\nFor example:"),                 # short either way
              chunk(f"{long_heading}\nRun this:", heading=long_heading),  # short body, long with heading
              chunk("Compile pipelines\nNo colon here."), chunk("```x```", kind="code")]
    r = acc.short_lead_ins(chunks)
    assert r == {"prose_chunks": 3, "prose_ending_in_colon": 2, "body_le_80_chars": 2, "with_heading_le_80_chars": 1}


def test_refusals_by_scope_handles_curly_apostrophes():
    qs = {"q1": {"scope": "in"}, "q2": {"scope": "out"}, "q3": {"scope": "in"}}
    answers = [{"question_id": "q1", "answer": "I couldn’t find that."}, {"question_id": "q2", "answer": "Not covered."},
               {"question_id": "q3", "answer": "Use `kfp dsl compile`."}]
    r = acc.refusals(answers, qs)
    assert r["in"] == {"answers": 2, "refusals": 1, "refused_ids": ["q1"]}
    assert r["out"]["refusals"] == 1
