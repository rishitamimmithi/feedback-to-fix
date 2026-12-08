import random

from pipeline.evaluate import evaluate, problem_metrics
from pipeline.split import questions_on_both_sides, side_of, split_by_question

QUESTIONS = [f"How do I do task number {i}?" for i in range(200)]


def feedback_rows(seed=0):
    """Several feedback items per question, in random order, with small text variations."""
    rng = random.Random(seed)
    rows = [{"id": f"f{q}_{k}", "question": text if k % 2 else f"  {text.upper()} "}
            for q, text in enumerate(QUESTIONS) for k in range(rng.randint(1, 4))]
    rng.shuffle(rows)
    return rows


def test_no_question_appears_on_both_sides():
    split = split_by_question(feedback_rows())
    assert questions_on_both_sides(split) == set()
    assert split["dev"] and split["heldout"]


def test_split_is_deterministic_and_order_independent():
    a, b = split_by_question(feedback_rows(seed=1)), split_by_question(feedback_rows(seed=2))
    side = lambda s: {r["question"].strip().lower(): k for k, rows in s.items() for r in rows}
    assert side(a) == side(b)                     # same question -> same side, whatever the order or casing


def test_heldout_fraction_is_roughly_respected():
    held = sum(side_of(q) == "heldout" for q in QUESTIONS)
    assert 60 <= held <= 100                       # 40% of 200 = 80, hash noise allowed


def test_overlap_detector_catches_a_leak():
    leaked = {"dev": [{"question": "Same?"}], "heldout": [{"question": " same? "}]}
    assert questions_on_both_sides(leaked) == {"same?"}


def test_headline_uses_problem_labels_only_with_majority_baseline():
    units = ([{"gold": "praise", "pred": "praise"}] * 10 +                       # free agreement, excluded
             [{"gold": "a", "pred": "a"}, {"gold": "a", "pred": "a"}, {"gold": "a", "pred": "b"}, {"gold": "b", "pred": "b"}])
    r = evaluate(units)
    h = r["headline_problem_labels"]
    assert h["n"] == 4 and h["accuracy"] == 0.75
    # by hand: gold a a a b, pred a a b b -> po = .75; pe = .75*.5 + .25*.5 = .5; kappa = .5
    assert h["cohen_kappa"] == 0.5
    assert h["majority_baseline"] == {"label": "a", "accuracy": 0.75}   # the classifier only ties the trivial guesser
    assert r["praise"] == {"gold_praise": 10, "predicted_praise": 10, "recall": 1.0, "precision": 1.0}


def test_praise_errors_are_visible_in_both_blocks():
    r = evaluate([{"gold": "praise", "pred": "a"}, {"gold": "a", "pred": "praise"}, {"gold": "a", "pred": "a"}])
    assert r["praise"] == {"gold_praise": 1, "predicted_praise": 1, "recall": 0.0, "precision": 0.0}
    assert r["headline_problem_labels"]["accuracy"] == 0.5     # the problem unit called praise counts as wrong


def test_empty_problem_set():
    assert problem_metrics([]) == {"n": 0, "accuracy": None, "cohen_kappa": None, "majority_baseline": None}


def test_split_report_on_real_items_has_no_leak_and_counts_every_item():
    from app.feedback.load import load_synthetic
    from pipeline.split import split_report
    items = load_synthetic()                         # real feedback file: many items share a question
    r = split_report(items)
    assert sum(c["items"] for c in r["counts"].values()) == len(items)
    dev, held = set(r["items"]["dev"]), set(r["items"]["heldout"])
    assert not dev & held and dev | held == {i.id for i in items}
    by_side = {}
    for i in items:                                  # every item of a question is on that question's side
        by_side.setdefault(i.question, set()).add("dev" if i.id in dev else "heldout")
    assert all(len(s) == 1 for s in by_side.values())


def test_split_report_raises_on_a_leak(monkeypatch):
    import pytest

    from pipeline import split as sp
    monkeypatch.setattr(sp, "questions_on_both_sides", lambda split: {"q?"})
    with pytest.raises(AssertionError):
        sp.split_report([])
