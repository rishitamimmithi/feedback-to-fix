"""Proves the purge removes every synthetic artifact and nothing human (on a fake project tree)."""

import importlib.util

import pytest

spec = importlib.util.spec_from_file_location("purge_synthetic", "scripts/purge_synthetic.py")
purge_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(purge_mod)

MARK = purge_mod.MARKER


def write(root, rel, text="x"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


@pytest.fixture
def project(tmp_path):
    write(tmp_path, "data/feedback/synthetic/synthetic_v1.jsonl", '{"id": "syn_0001", "source": "synthetic"}\n')
    write(tmp_path, "data/processed/units_synthetic_v1.jsonl", '{"feedback_id": "syn_0001"}\n')
    write(tmp_path, "results/run_2026-12-08/style_stats_synthetic.json", "{}")
    write(tmp_path, "regression_tests/synthetic/t_001.yaml", "- id: t_001\n")
    write(tmp_path, "data/feedback/human/feedback.jsonl", '{"id": "fb_0001", "source": "human"}\n')
    write(tmp_path, "data/processed/units_human_v1.jsonl", '{"feedback_id": "fb_0001"}\n')
    write(tmp_path, "results/run_2026-12-09/style_stats_human.json", '{"source": "human"}')
    write(tmp_path, "results/RESULTS_LOG.md",
          f"Rows marked **{MARK}** are synthetic (explanation text, not a result).\n\n| Date | Result | Status |\n|---|---|---|\n| d1 | synth kappa 0.5 | **{MARK}** |\n| d2 | human kappa 0.6 | headline |\n")
    write(tmp_path, "PROGRESS.md", f"| m | s | d |\n|---|---|---|\n| valid JSON — **{MARK}** | x | 1 |\n| human row | y | 2 |\n")
    return tmp_path


def test_dry_run_changes_nothing(project):
    before = sorted(p.as_posix() for p in project.rglob("*"))
    purge_mod.purge(project, dry_run=True)
    assert sorted(p.as_posix() for p in project.rglob("*")) == before


def test_purge_removes_all_synthetic_and_keeps_human(project):
    remnants = purge_mod.purge(project, dry_run=False)
    assert remnants == []
    assert purge_mod.find_synthetic_remnants(project) == []
    assert not (project / "data/feedback/synthetic").exists()
    assert not (project / "regression_tests/synthetic").exists()
    assert (project / "data/feedback/human/feedback.jsonl").exists()
    assert (project / "data/processed/units_human_v1.jsonl").exists()
    log = (project / "results/RESULTS_LOG.md").read_text()
    assert "human kappa 0.6" in log and "synth kappa" not in log
    assert "human row" in (project / "PROGRESS.md").read_text()


def test_remnant_inside_a_non_synthetic_file_is_reported_not_hidden(project):
    # e.g. a "human" results file that accidentally includes a synthetic item
    write(project, "results/run_2026-12-09/agreement.json", '{"items": ["fb_0001", "syn_0042"]}')
    remnants = purge_mod.purge(project, dry_run=False)
    assert [path for path, _ in remnants] == ["results/run_2026-12-09/agreement.json"]


def test_taxonomy_label_discovered_on_synthetic_is_a_remnant(project):
    write(project, "taxonomy.yaml", "version: 2\nlabels:\n- id: answer.false_refusal\n  discovered_from: synthetic\n")
    assert [p for p, _ in purge_mod.purge(project, dry_run=False)] == ["taxonomy.yaml"]


def test_study_and_research_are_scanned(project):
    write(project, "RESEARCH.md", "| a | real finding |\n| b | persona drift | SYNTHETIC — not a headline result |\n")
    write(project, "STUDY.md", "The decomposer split syn_0003 into five units.\n")
    remnants = purge_mod.purge(project, dry_run=False)
    assert "persona drift" not in (project / "RESEARCH.md").read_text()      # marked row stripped
    assert ("STUDY.md", "content matches '\\\\bsyn_\\\\d{4}\\\\b'") in remnants  # unmarked synthetic id flagged
