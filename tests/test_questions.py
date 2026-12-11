import json
import re
from pathlib import Path

QDIR = Path(__file__).resolve().parents[1] / "data" / "questions"


def load_questions():
    return [json.loads(l) for l in (QDIR / "questions_v1.jsonl").read_text().splitlines()]


def test_question_file_is_well_formed():
    qs = load_questions()
    assert len(qs) >= 60
    assert len({q["id"] for q in qs}) == len(qs)
    assert all(q["version_hint"] in {"neutral", "v1", "v2"} and q["scope"] in {"in", "out"} for q in qs)
    assert all(q["source"] == "generated" for q in qs)   # neutral provenance label (2026-12-11)


def diagnostic_dev():
    return [l.strip() for l in (QDIR / "diagnostic_dev.txt").read_text().splitlines()
            if l.strip() and not l.startswith("#")]


def words(text: str) -> set[str]:
    from app.textnorm import normalize
    return set(re.findall(r"[a-z0-9]+", normalize(text)))


def jaccard(a: str, b: str) -> float:
    wa, wb = words(a), words(b)
    return len(wa & wb) / len(wa | wb) if wa | wb else 1.0


NEAR_DUPLICATE = 0.7   # fixed before looking at the data; not tuned to make the test pass


def test_no_overlap_with_diagnostic_dev_set():
    """The 20 questions used to first observe the bugs must not reappear, even reworded slightly."""
    pairs = [(jaccard(d, q["question"]), d, q["question"]) for d in diagnostic_dev() for q in load_questions()]
    worst = max(pairs)
    assert worst[0] < NEAR_DUPLICATE, f"near-duplicate: {worst}"


def test_near_duplicate_check_catches_rewordings():
    assert jaccard("How do I compile a pipeline?", "how do I compile a pipeline") == 1.0
    assert jaccard("How do I compile a pipeline in KFP?", "How do I compile a KFP pipeline?") >= NEAR_DUPLICATE
    assert jaccard("How do I compile a pipeline?", "What is a Katib experiment?") < NEAR_DUPLICATE
