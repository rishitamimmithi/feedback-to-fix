import re
import importlib.util
import json
from pathlib import Path

import pytest
import yaml

import pipeline.evaluate as ev
import pipeline.gold as gold_mod
import pipeline.split as split_mod
from pipeline.split import side_of

spec = importlib.util.spec_from_file_location("frt", Path(__file__).parents[1] / "scripts" / "fill_readme_tables.py")
frt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(frt)


def question_on(side: str) -> str:
    return next(f"Question number {i}?" for i in range(1000) if side_of(f"Question number {i}?") == side)


def run_real_heldout_evaluation(tmp_path, monkeypatch, source="human"):
    """Run the real evaluator on tiny hand-labelled fixtures; the filler then reads its real output."""
    qd, qh = question_on("dev"), question_on("heldout")
    labels = {"dev": ["retrieval.wrong_page", "retrieval.wrong_page", "other"],
              "heldout": ["retrieval.wrong_page", "other", "other", "praise"]}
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
    (tmp_path / "data" / "processed" / f"units_{source}_v1.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    gold_file = tmp_path / f"labels_{source}.jsonl"
    gold_file.write_text("".join(json.dumps(r) + "\n" for r in gold_rows))
    monkeypatch.setattr(ev, "ROOT", tmp_path)
    monkeypatch.setattr(gold_mod, "gold_path", lambda s: gold_file)
    monkeypatch.setattr(split_mod, "load_assignment", lambda s: split_mod.assign_sides([qd, qh]))
    return ev.run(source, "heldout", final=True, n_boot=50)


def write_other_reports(root: Path):
    d = root / "results" / "run_2026-12-20"
    d.mkdir(parents=True, exist_ok=True)
    (d / "phase3_human_report.json").write_text(json.dumps({
        "source": "human", "items": 100, "units": 250, "json_validity": {"decompose": {"invalid_first_try_rate": 0.01}}}))
    (d / "phase5_proposals_human.yaml").write_text(yaml.safe_dump({"source": "human", "created": "2026-12-20", "proposals": [
        {"decision": "accept"}, {"decision": "reject"}, {"decision": "reject"}]}))
    (d / "phase6_human_report.json").write_text(json.dumps({
        "source": "human", "date": "2026-12-21", "tests": 12,
        "per_config": {"baseline": {"full_tests": {"run": 12, "pass": 3, "fail": 9}}},
        "full_test_flips_vs_baseline": {"fix_abc": [{"test": "t_1", "from": "fail", "to": "pass"},
                                                    {"test": "t_2", "from": "pass", "to": "fail"}]}}))
    (root / "results" / "heldout_access_log.jsonl").write_text('{"ts": "x"}\n')


def test_table_is_filled_from_the_real_evaluator_output(tmp_path, monkeypatch):
    report = run_real_heldout_evaluation(tmp_path, monkeypatch)
    write_other_reports(tmp_path)
    table = frt.build(tmp_path, "few_shot", "2026-12-22")
    h = report["setups"]["few_shot"]["headline_problem_labels"]
    # held-out problem units: wrong_page->wrong_page, other->wrong_page, other->other: 2 of 3 right; baseline = dev majority
    assert h["n"] == 3 and h["accuracy"] == 0.667 and h["majority_baseline"]["label"] == "retrieval.wrong_page"
    assert "66.7% (95% CI" in table and "n = 3 units from 1 questions **small sample (n < 100)**" in table
    assert "33.3% (always `retrieval.wrong_page`, chosen on dev" in table
    assert "recall 100.0%, precision 100.0% (1 gold / 1 predicted praise units)" in table
    assert "| 100 → 250; invalid JSON on first try (decompose) 1.0% |" in table
    assert "proposed 3, accepted 1" in table
    assert "| 12 / 9 of 12 run / 1 |" in table                      # only fail→pass counts as fixed
    assert "| Held-out set looked at (times) | 1 |" in table
    assert "phase4_human_heldout.json` (" in table                   # every row names its file


def test_everything_missing_is_pending_not_invented(tmp_path):
    table = frt.build(tmp_path, "few_shot", "2026-12-22")
    assert table.count("pending human run") >= 7
    assert "%" not in table.replace("pending human run", "")


def test_synthetic_inputs_are_refused(tmp_path, monkeypatch):
    run_real_heldout_evaluation(tmp_path, monkeypatch, source="synthetic")
    # the evaluator wrote phase4_synthetic_heldout.json; make one look like it was filed as human
    out = next((tmp_path / "results").glob("run_*/phase4_synthetic_heldout.json"))
    out.rename(out.with_name("phase4_human_heldout.json"))
    with pytest.raises(SystemExit, match="not human data"):
        frt.build(tmp_path, "few_shot", "2026-12-22")


def test_block_between_markers_is_replaced_and_markers_are_required():
    readme = f"intro\n{frt.START}\nold\n{frt.END}\noutro\n"
    out = frt.replace_block(readme, "NEW TABLE")
    assert out == f"intro\n{frt.START}\nNEW TABLE\n{frt.END}\noutro\n"
    with pytest.raises(SystemExit, match="markers"):
        frt.replace_block("no markers here", "x")


def test_every_filled_row_in_the_real_readme_points_at_an_existing_file():
    root = Path(__file__).parents[1]
    readme = (root / "README.md").read_text(encoding="utf-8")
    block = readme[readme.index(frt.START):readme.index(frt.END)]
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in block.splitlines()
            if line.startswith("|") and not line.startswith("|---") and "Result" not in line.split("|")[1]]
    assert len(rows) == 9
    for name, value, source in rows:
        if value == "pending human run":
            assert source == "—", name
        else:   # a number without a file to check it against would be invented (CLAUDE.md §13 rule 1)
            files = re.findall(r"`([^`]+)`", source)
            assert files and all((root / f).exists() for f in files), (name, source)
            assert "SYNTHETIC" not in value and "synthetic" not in source, name


def test_edge_values_from_the_real_writers_do_not_crash_the_table():
    heldout = {"report_date": "2026-12-22", "setups": {"few_shot": {
        "headline_problem_labels": {"n": 0, "accuracy": None, "cohen_kappa": None, "majority_baseline": None, "questions": 0,
                                    "small_sample": True,
                                    "ci95_question_bootstrap": {"accuracy": None, "cohen_kappa": None, "majority_baseline_accuracy": None,
                                                                "accuracy_minus_baseline": None}},
        "praise": {"gold_praise": 0, "predicted_praise": 0, "recall": None, "precision": None}}}}
    rows = frt.classifier_rows(heldout, Path("/x/results/run_2026-12-22/phase4_human_heldout.json"), "few_shot", Path("/x"))
    assert all(isinstance(c, str) for r in rows for c in r) and "κ = n/a" in rows[0][1]


def test_a_file_without_a_source_or_with_the_wrong_side_is_refused(tmp_path, monkeypatch):
    run_real_heldout_evaluation(tmp_path, monkeypatch)
    f = next((tmp_path / "results").glob("run_*/phase4_human_heldout.json"))
    doc = json.loads(f.read_text())
    del doc["source"]
    f.write_text(json.dumps(doc))
    with pytest.raises(SystemExit, match="not human data"):
        frt.build(tmp_path, "few_shot", "2026-12-22")
    doc.update(source="human", side="dev")
    f.write_text(json.dumps(doc))
    with pytest.raises(SystemExit, match="not 'heldout'"):
        frt.build(tmp_path, "few_shot", "2026-12-22")
