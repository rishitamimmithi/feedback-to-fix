import json
from pathlib import Path

QDIR = Path(__file__).resolve().parents[1] / "data" / "questions"


def load_questions():
    return [json.loads(l) for l in (QDIR / "questions_v1.jsonl").read_text().splitlines()]


def test_question_file_is_well_formed():
    qs = load_questions()
    assert len(qs) >= 60
    assert len({q["id"] for q in qs}) == len(qs)
    assert all(q["version_hint"] in {"neutral", "v1", "v2"} and q["scope"] in {"in", "out"} for q in qs)


def test_no_overlap_with_diagnostic_dev_set():
    diag = {l.strip().lower() for l in (QDIR / "diagnostic_dev.txt").read_text().splitlines()
            if l.strip() and not l.startswith("#")}
    assert not diag & {q["question"].lower() for q in load_questions()}
