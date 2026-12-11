import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("finalize", Path(__file__).parents[1] / "scripts" / "finalize.py")
fin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fin)


def text(stage, **kw):
    return [" ".join(cmd) for _, cmd in fin.plan(stage, **kw)]


def test_prepare_exports_anonymises_shares_then_phase3_then_freezes_the_split_in_that_order():
    cmds = text("prepare")
    order = ["export_feedback", "anonymise_feedback.py", "--share", "check_before_push", "pipeline.run_phase3", "pipeline.split"]
    idx = [next(i for i, c in enumerate(cmds) if key in c) for key in order]
    assert idx == sorted(idx)
    # the plain anonymise step comes before --share, and the split is written before any labelling can happen
    assert cmds[1].endswith("anonymise_feedback.py") and "--share" in cmds[2]


def test_purge_deletes_data_so_it_only_appears_when_asked_for():
    assert not any("purge_synthetic" in c for c in text("prepare"))
    with_purge = text("prepare", purge=True)
    purge_at = next(i for i, c in enumerate(with_purge) if "purge_synthetic" in c)
    assert "--yes" in with_purge[purge_at] and purge_at < next(i for i, c in enumerate(with_purge) if "run_phase3" in c)
    for stage in fin.STAGES[1:]:
        assert not any("purge_synthetic" in c for c in text(stage, purge=True))


def test_heldout_is_final_and_followed_by_the_readme_fill_and_never_in_dev():
    assert "--side dev" in text("dev")[0] and "--final" not in text("dev")[0]
    held = text("heldout")
    assert "--side heldout --final" in held[0] and "fill_readme_tables" in held[-1]
    assert sum("heldout" in c for stage in fin.STAGES for c in text(stage)) == 1


def test_tests_stage_ends_with_the_human_only_proof_the_suite_and_the_table():
    cmds = text("tests")
    assert "pipeline.discover apply" in cmds[0] and "pipeline.testgen" in cmds[1] and "pipeline.run_tests" in cmds[2]
    assert "FINAL_RESULTS=1" in cmds[3] and "test_final_results_human_only" in cmds[3]
    assert "fill_readme_tables" in cmds[-1]


def test_units_file_and_reviewed_ids_are_passed_where_they_matter():
    u = "units_human_v1_classifyv2.jsonl"
    for stage in ("dev", "heldout", "discover", "tests"):
        assert any(f"--units-file {u}" in c for c in text(stage, units_file=u)), stage
    assert any("--share --reviewed fb_0007,fb_0012" in c for c in text("prepare", reviewed="fb_0007,fb_0012"))


def test_every_stage_names_the_steps_only_the_human_can_do():
    assert "label_units" in fin.AFTER["prepare"] and "accept|reject" in fin.AFTER["discover"]
    assert set(fin.AFTER) == set(fin.STAGES)


def test_commands_exist_and_use_real_flags():
    # every script/module the plan names must exist, so the checklist can't drift from the code
    root = Path(__file__).parents[1]
    for stage in fin.STAGES:
        for _, cmd in fin.plan(stage, purge=True):
            for part in cmd:
                if part.startswith("scripts/"):
                    assert (root / part).exists(), part
            if "-m" in cmd and cmd[cmd.index("-m") + 1].startswith("pipeline."):
                assert (root / (cmd[cmd.index("-m") + 1].replace(".", "/") + ".py")).exists(), cmd


def test_gold_labels_are_required_before_dev_and_heldout(monkeypatch, tmp_path):
    import pipeline.gold as gold
    monkeypatch.setattr(gold, "gold_path", lambda source: tmp_path / "missing.jsonl")
    assert "no gold labels" in fin.preflight("dev") and "no gold labels" in fin.preflight("heldout")
    assert fin.preflight("discover") is None


def test_tests_stage_refuses_to_start_while_a_proposal_is_undecided(tmp_path, monkeypatch):
    import yaml
    monkeypatch.setattr(fin, "ROOT", tmp_path)
    assert "run the `discover` stage" in fin.preflight("tests")
    d = tmp_path / "results" / "run_2026-12-20"
    d.mkdir(parents=True)
    f = d / "phase5_proposals_human.yaml"
    f.write_text(yaml.safe_dump({"proposals": [{"proposal_id": "p01", "decision": "accept"},
                                               {"proposal_id": "p02", "decision": "pending"}]}))
    assert "set decision to accept or reject for p02" in fin.preflight("tests")
    f.write_text(yaml.safe_dump({"proposals": [{"proposal_id": "p01", "decision": "accept"},
                                               {"proposal_id": "p02", "decision": "reject"}]}))
    assert fin.preflight("tests") is None
    assert "results/run_2026-12-20/phase5_proposals_human.yaml" in text("tests")[0]
