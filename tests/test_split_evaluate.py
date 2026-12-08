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
    assert questions_on_both_sides(leaked) == {"same"}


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


def suggested_questions():
    import json
    from pathlib import Path
    path = Path(__file__).parents[1] / "data" / "questions" / "questions_v1.jsonl"
    return [json.loads(l)["question"] for l in path.read_text().splitlines() if l.strip()]


def variants(q: str) -> list[str]:
    """How raters really retype a suggested question."""
    return [q.rstrip("?"), q.lower(), q.upper(), "  " + q.replace(" ", "  ") + " ", q.rstrip("?") + "??",
            q.replace("?", " please?"), "so " + q[0].lower() + q[1:]]


def test_retyped_suggested_questions_stay_on_their_side():
    # review 2, finding 1: with raw-text hashing, 30 of 70 suggested questions changed side
    # when only the trailing "?" was dropped
    import pytest
    from pipeline.split import assign_sides, side_for
    qs = suggested_questions()
    assert len(qs) >= 60
    all_typed = qs + [v for q in qs for v in variants(q)]
    assignment = assign_sides(all_typed)
    moved = [(q, v) for q in qs for v in variants(q) if side_for(v, assignment) != side_for(q, assignment)]
    assert moved == []
    with pytest.raises(KeyError):
        side_for("A question nobody asked about Katib?", assignment)


def test_reworded_near_duplicates_share_a_side_and_are_detected():
    from pipeline.split import assign_sides, near_duplicates_across_sides, side_for
    a, b = "How do I compile a KFP v2 pipeline?", "how to compile a pipeline in KFP v2"
    assert near_duplicates_across_sides({"dev": [{"question": a}], "heldout": [{"question": b}]})   # detector works
    # put each on a side of its own by hash, then group: they must end up together
    assignment = assign_sides([a, b, "What is Katib?", "How do I schedule a recurring run?"])
    assert side_for(a, assignment) == side_for(b, assignment)


def test_frozen_sides_never_move_and_new_near_duplicates_join_them():
    import pytest
    from pipeline.split import assign_sides, canonical, side_for
    q = "How do I compile a pipeline?"
    other = "heldout" if assign_sides([q])[canonical(q)] == "dev" else "dev"
    frozen = {canonical(q): other}                    # pretend it was frozen on the less likely side
    later = assign_sides([q, "how do i compile the pipeline", "What is Katib?"], frozen)
    assert side_for(q, later) == other and side_for("how do i compile the pipeline", later) == other
    # a frozen split that already has near-duplicates on both sides is refused, not silently "fixed"
    with pytest.raises(AssertionError, match="both sides"):
        assign_sides([], {canonical("Compile a KFP v2 pipeline"): "dev",                # 4/5 words shared
                          canonical("Compile a KFP v2 pipeline to YAML"): "heldout"})


def test_split_report_counts_every_real_item_once():
    from app.feedback.load import load_synthetic
    from pipeline.split import split_report
    items = load_synthetic()
    r = split_report(items)
    dev, held = set(r["items"]["dev"]), set(r["items"]["heldout"])
    assert not dev & held and dev | held == {i.id for i in items}
    assert 0.2 <= len(held) / len(items) <= 0.6          # grouping must not collapse everything to one side
