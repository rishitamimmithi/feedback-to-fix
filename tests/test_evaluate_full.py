"""Phase 4 evaluation on a small HAND-MADE fixture. Every expected number is worked out by hand below."""

import json

import pytest

from pipeline import evaluate as ev
from pipeline.split import side_of

# 3 questions. Problem labels a, b; plus praise.
FIXTURE = [
    {"question": "Q1", "gold": "a", "pred": "a"},
    {"question": "Q1", "gold": "a", "pred": "a"},
    {"question": "Q2", "gold": "a", "pred": "b"},
    {"question": "Q2", "gold": "b", "pred": "b"},
    {"question": "Q3", "gold": "b", "pred": "b"},
    {"question": "Q3", "gold": "praise", "pred": "praise"},
    {"question": "Q3", "gold": "praise", "pred": "a"},
]


def test_headline_numbers_by_hand():
    r = ev.full_report(FIXTURE, ["a", "b"], majority_label="b", n_boot=200)
    h = r["headline_problem_labels"]
    # problem pairs: (a,a) (a,a) (a,b) (b,b) (b,b) -> 4/5 correct
    assert h["n"] == 5 and h["accuracy"] == 0.8 and h["questions"] == 3
    # po = .8; gold a .6 / b .4, pred a .4 / b .6 -> pe = .24 + .24 = .48; kappa = .32 / .52 = .615
    assert h["cohen_kappa"] == 0.615
    # baseline label fixed from dev ("b"): 2 of 5 gold problem labels are b
    assert h["majority_baseline"] == {"label": "b", "accuracy": 0.4}
    assert h["small_sample"] is True


def test_per_label_precision_recall_by_hand():
    r = ev.full_report(FIXTURE, ["a", "b"], n_boot=50)
    a, b = r["per_label_problem"]["a"], r["per_label_problem"]["b"]
    # a: predicted twice, both right -> P 1.0; 2 of 3 gold a found -> R .667; F1 = 2*1*.667/1.667 = .8
    assert (a["precision"], a["recall"], a["f1"], a["support"], a["predicted"]) == (1.0, 0.667, 0.8, 3, 2)
    # b: predicted 3 times, 2 right -> P .667; both gold b found -> R 1.0; F1 .8
    assert (b["precision"], b["recall"], b["f1"], b["support"], b["predicted"]) == (0.667, 1.0, 0.8, 2, 3)


def test_confusion_matrix_and_praise_block_by_hand():
    r = ev.full_report(FIXTURE, ["a", "b"], n_boot=50)
    c = r["confusion_all_units"]
    assert c["rows_gold_cols_pred"] == ["a", "b", "praise"]
    assert c["matrix"] == [[2, 1, 0],     # gold a
                           [0, 2, 0],     # gold b
                           [1, 0, 1]]     # gold praise: one called "a"
    # 2 gold praise, 1 found -> recall .5; 1 predicted praise, right -> precision 1.0
    assert r["praise"] == {"gold_praise": 2, "predicted_praise": 1, "recall": 0.5, "precision": 1.0}


def test_bootstrap_ci_properties():
    perfect = [[("a", "a")] * 3 for _ in range(10)]
    assert ev.bootstrap_ci(perfect, ev.accuracy, n_boot=100) == [1.0, 1.0]
    mixed = [[("a", "a"), ("a", "b")], [("b", "b")], [("a", "a")], [("b", "a")], [("b", "b"), ("a", "a")]] * 4
    ci = ev.bootstrap_ci(mixed, ev.accuracy, n_boot=500, seed=1)
    point = ev.accuracy([p for g in mixed for p in g])
    assert ci[0] <= point <= ci[1] and ci[0] < ci[1]
    assert ci == ev.bootstrap_ci(mixed, ev.accuracy, n_boot=500, seed=1)          # deterministic
    wide = ev.bootstrap_ci(mixed[:5], ev.accuracy, n_boot=500, seed=1)
    assert wide[1] - wide[0] > ci[1] - ci[0]                                     # less data -> wider
    assert ev.bootstrap_ci([[("a", "a")]] * 5, ev.kappa, n_boot=50) is None      # kappa undefined everywhere
    assert ev.bootstrap_ci([], ev.accuracy) is None


def test_question_bootstrap_is_wider_than_unit_bootstrap_when_errors_cluster():
    # errors concentrated in some questions: resampling questions must not pretend they are independent
    groups = [[("a", "a")] * 5] * 6 + [[("a", "b")] * 5] * 4
    by_question = ev.bootstrap_ci(groups, ev.accuracy, n_boot=1000)
    by_unit = ev.bootstrap_ci([[p] for g in groups for p in g], ev.accuracy, n_boot=1000)
    assert by_question[1] - by_question[0] > by_unit[1] - by_unit[0]


def test_decomposition_precision_recall_by_hand():
    units = {"f1_u1": {"feedback_id": "f1", "valid": True}, "f1_u2": {"feedback_id": "f1", "valid": True},
             "f2_u1": {"feedback_id": "f2", "valid": True}, "f2_u2": {"feedback_id": "f2", "valid": False}}
    items = {"f1": {"missed": [{"text": "x", "label": "a"}]}}      # f2 not finished yet
    d = ev.decomposition_metrics(units, items)
    # precision = 3 valid / 4 reviewed; recall on finished items = 2 / (2 + 1 missed)
    assert d["precision"] == 0.75 and d["recall"] == 0.667 and d["missed_points"] == 1


def test_join_skips_invalid_units_and_refuses_a_changed_split():
    q = "How do I compile a pipeline?"
    records = [{"units": [{"unit_id": "u1", "text": "t1", "few_shot": {"label": "a"}},
                          {"unit_id": "u2", "text": "t2", "few_shot": {"label": "b"}},
                          {"unit_id": "u3", "text": "t3", "few_shot": {"label": "a"}}]}]
    gold = {"u1": {"question": q, "side": side_of(q), "label": "a", "valid": True},
            "u2": {"question": q, "side": side_of(q), "label": None, "valid": False}}   # u3 not labelled
    rows = ev.join_rows(records, gold, "few_shot")
    assert [(r["unit_id"], r["gold"], r["pred"]) for r in rows] == [("u1", "a", "a")]
    other = "heldout" if side_of(q) == "dev" else "dev"
    with pytest.raises(ValueError, match="split changed"):
        ev.join_rows(records, {"u1": {**gold["u1"], "side": other}}, "few_shot")


def _question_on(side):
    return next(f"Question number {i}?" for i in range(1000) if side_of(f"Question number {i}?") == side)


def test_run_end_to_end_with_heldout_guard_and_access_log(tmp_path, monkeypatch):
    import pipeline.gold as gold_mod
    qd, qh = _question_on("dev"), _question_on("heldout")
    labels = {"dev": ["retrieval.wrong_page", "retrieval.wrong_page", "other"],
              "heldout": ["retrieval.wrong_page", "other", "other", "praise"]}   # held-out majority = other
    preds = {"dev": ["retrieval.wrong_page", "other", "other"],
             "heldout": ["retrieval.wrong_page", "retrieval.wrong_page", "other", "praise"]}
    records, gold_rows = [], []
    for side, q in (("dev", qd), ("heldout", qh)):
        units = []
        for k, (g, p) in enumerate(zip(labels[side], preds[side])):
            uid = f"{side}_u{k}"
            units.append({"unit_id": uid, "text": "t", "few_shot": {"label": p}, "zero_shot": {"label": p}})
            gold_rows.append({"type": "unit", "unit_id": uid, "feedback_id": side, "question": q, "side": side,
                              "label": g, "valid": True})
        records.append({"feedback_id": side, "units": units})
        gold_rows.append({"type": "item", "feedback_id": side, "question": q, "side": side, "missed": []})
    (tmp_path / "data" / "processed").mkdir(parents=True)
    (tmp_path / "data" / "processed" / "units_synthetic_v1.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in records))
    gold_file = tmp_path / "labels_synthetic.jsonl"
    gold_file.write_text("".join(json.dumps(r) + "\n" for r in gold_rows))
    monkeypatch.setattr(ev, "ROOT", tmp_path)
    monkeypatch.setattr(gold_mod, "gold_path", lambda source: gold_file)
    import pipeline.split as split_mod
    monkeypatch.setattr(split_mod, "ROOT", tmp_path)                  # no split file in tmp_path
    with pytest.raises(SystemExit, match="frozen split"):
        ev.run("synthetic", "dev", final=False, n_boot=50)          # no split file: refuse
    monkeypatch.setattr(split_mod, "load_assignment", lambda source: split_mod.assign_sides([qd, qh]))

    dev = ev.run("synthetic", "dev", final=False, n_boot=50)
    h = dev["setups"]["few_shot"]["headline_problem_labels"]
    assert h["n"] == 3 and h["accuracy"] == 0.667                 # wrong_page, wrong_page->other wrong, other
    assert dev["status"] == "SYNTHETIC — not a headline result"
    assert not list((tmp_path / "results").glob("heldout_access_log*"))

    with pytest.raises(SystemExit):
        ev.run("synthetic", "heldout", final=False)
    held = ev.run("synthetic", "heldout", final=True, n_boot=50)
    hh = held["setups"]["few_shot"]["headline_problem_labels"]
    # held-out problem units: wrong_page->wrong_page, other->wrong_page, other->other; praise excluded
    assert hh["n"] == 3 and hh["accuracy"] == 0.667
    # baseline label chosen on DEV (wrong_page), not held-out (other): 1 of 3 held-out units
    assert hh["majority_baseline"] == {"label": "retrieval.wrong_page", "accuracy": 0.333}
    assert held["setups"]["few_shot"]["majority_label_chosen_on"] == "dev"
    assert held["setups"]["few_shot"]["praise"]["recall"] == 1.0
    assert not (tmp_path / "results" / "heldout_access_log.jsonl").exists()   # synthetic looks logged apart
    log = (tmp_path / "results" / "heldout_access_log_synthetic.jsonl").read_text().splitlines()
    assert len(log) == 1 and json.loads(log[0])["source"] == "synthetic"
    assert held["decomposition"]["units_reviewed"] == 4             # held-out units only


def test_join_refuses_a_gold_label_given_to_different_text():
    q = "How do I compile a pipeline?"
    records = [{"units": [{"unit_id": "u1", "text": "new text after re-decomposing", "few_shot": {"label": "a"}}]}]
    gold = {"u1": {"question": q, "side": side_of(q), "label": "a", "valid": True, "unit_text": "old text"}}
    with pytest.raises(ValueError, match="different text"):
        ev.join_rows(records, gold, "few_shot")
    gold["u1"]["unit_text"] = "new text after re-decomposing"
    assert len(ev.join_rows(records, gold, "few_shot")) == 1


def test_decomposition_ignores_stale_gold_rows_against_current_units():
    records = [{"feedback_id": "f1", "units": [{"unit_id": "f1_u1", "text": "A"}, {"unit_id": "f1_u2", "text": "B"}]},
               {"feedback_id": "f2", "units": None}]                         # decomposition failed
    units = {"f1_u1": {"feedback_id": "f1", "valid": True, "unit_text": "A"},
             "f1_u2": {"feedback_id": "f1", "valid": False, "unit_text": "B-old"},   # text changed since
             "f1_u3": {"feedback_id": "f1", "valid": True, "unit_text": "C"}}        # unit no longer exists
    items = {"f1": {"missed": [], "unit_ids": ["f1_u1", "f1_u2", "f1_u3"]},          # written for old units
             "f2": {"missed": [{"text": "x", "label": "a"}, {"text": "y", "label": "a"}], "unit_ids": []}}
    d = ev.decomposition_metrics(units, items, records)
    assert d["units_reviewed"] == 1 and d["precision"] == 1.0
    assert d["stale_unit_labels_ignored"] == 2 and d["stale_item_rows_ignored"] == 1
    # recall: f1 row is stale, so only f2 counts: 0 valid of its units / (0 + 2 missed)
    assert d["recall"] == 0.0 and d["items_without_llm_units"] == 1
