import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("run_everything", Path(__file__).parents[1] / "scripts" / "run_everything.py")
rx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rx)


def test_steps_cover_every_phase_in_order():
    names = [n for n, _ in rx.steps("human")]
    assert names.index("phase 3: decompose + classify") < names.index("phase 6: generate regression tests")
    assert all("--source" not in c or c[c.index("--source") + 1] == "human" for _, c in rx.steps("human"))


def test_main_table_from_reports(tmp_path):
    (tmp_path / "phase3_synthetic_report.json").write_text(json.dumps({
        "units": 300, "items": 140, "json_validity": {"decompose": {"invalid_first_try_rate": 0.02}},
        "setup_agreement": {"percent": 80.0, "cohen_kappa": 0.75, "n": 250}}))
    (tmp_path / "phase6_synthetic_report.json").write_text(json.dumps({"per_config": {
        "baseline": {"retrieval_checks": {"run": 10, "pass": 3, "fail": 7}, "full_tests": {"run": 12, "pass": 2, "fail": 10}},
        "fix_a": {"retrieval_checks": {"run": 10, "pass": 8, "fail": 2}, "full_tests": {"run": 0, "pass": 0, "fail": 0}}}}))
    t = rx.main_table("synthetic", tmp_path)
    assert "SYNTHETIC — not a headline result" in t
    assert "| Atomic units / feedback items | 300 / 140 |" in t
    assert "| Regression tests passed: fix_a | retrieval 8/10 · full not run |" in t


def test_main_table_human_has_no_banner_and_handles_missing(tmp_path):
    t = rx.main_table("human", tmp_path)
    assert "SYNTHETIC" not in t and "No reports found." in t


def test_no_llm_steps_never_call_the_llm_and_say_what_they_skip():
    plan = rx.steps_no_llm("synthetic")
    cmds = [" ".join(c) for _, c in plan]
    assert any("run_phase3" in c and "--report-only" in c for c in cmds)
    assert any("run_tests" in c and "--cached-only" in c for c in cmds)
    # the LLM steps of the full plan are exactly the skipped ones, and none of them is in the no-LLM plan
    skipped = set(rx.SKIPPED_NO_LLM)
    assert skipped <= {n for n, _ in rx.steps("synthetic")}
    assert not any(c.endswith("pipeline.discover propose --source synthetic") or "pipeline.testgen" in c for c in cmds)
    import pytest
    with pytest.raises(SystemExit):
        rx.steps_no_llm("human")


def test_cached_only_refuses_to_call_the_llm(tmp_path, monkeypatch):
    import pytest
    import pipeline.run_tests as rt
    monkeypatch.setattr(rt, "ROOT", tmp_path)
    (tmp_path / "regression_tests" / "synthetic").mkdir(parents=True)
    (tmp_path / "regression_tests" / "synthetic" / "tests_v1.yaml").write_text(
        "tests:\n- id: t_1\n  question: q?\n  answer_must_contain_code: true\n")
    monkeypatch.setattr("sys.argv", ["run_tests", "--source", "synthetic", "--cached-only"])

    class Chunk:
        id = "p.md#000"
    import app.rag.pipeline as ap
    monkeypatch.setattr(ap, "retrieve_for", lambda q, cfg: [Chunk()])
    with pytest.raises(SystemExit, match="cached-only"):
        rt.main()
