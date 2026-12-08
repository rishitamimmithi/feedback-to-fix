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
