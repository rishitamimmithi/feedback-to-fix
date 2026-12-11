import json
import sys
from pathlib import Path

from app.rag.fixes import asks_about_v1
from app.rag.retrieve import RetrievedChunk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import version_filter_experiment as vfe  # noqa: E402


def chunk(path, version="v2"):
    return RetrievedChunk(f"{path}#000", "t", 0.5, {"path": path, "version": version, "kind": "prose"})


def neutral(v1_first, code):
    return {"top1_v1": v1_first, "questions_with_code_chunk": code}


def test_probe_questions_really_need_v1_pages():
    # each probe must read as version-neutral and point only at legacy pages that exist
    probe = vfe.load_probe()
    assert len(probe) == 8 and len({p["id"] for p in probe}) == 8
    for p in probe:
        assert not asks_about_v1(p["question"]), p["id"]
        assert p["source"] == "generated"
        for page in p["expected_pages"]:
            assert page.startswith("pipelines/legacy-v1/") and (ROOT / "data" / "docs_snapshot" / page).exists()
        # the stated evidence: the key term appears in no page outside legacy-v1
        term = p["v1_only_evidence"].split("'")[1].lower()
        current = [f for f in (ROOT / "data" / "docs_snapshot").rglob("*.md")
                   if "legacy-v1" not in str(f) and term in f.read_text(encoding="utf-8", errors="ignore").lower()]
        assert current == [], (p["id"], current)
        assert p["answer_content"] in {"v1 only"} or p["answer_content"].startswith("v2 section inside a legacy-path page")


def test_probe_hit_checks_the_page_not_the_folder():
    page = "pipelines/legacy-v1/sdk/dsl-recursion.md"
    assert vfe.probe_hit([chunk("pipelines/concepts/run.md"), chunk(page, "v1-legacy")], [page])
    assert not vfe.probe_hit([chunk("pipelines/legacy-v1/sdk/gcp.md", "v1-legacy")], [page])


def test_a_hard_wins_only_when_all_four_criteria_hold():
    reg_ok = {"lost_by_hard": []}
    win = vfe.decide({"fix_a": neutral(4, 30), "fix_a_hard": neutral(0, 30)}, {"fix_a": 5, "fix_a_hard": 5}, reg_ok)
    assert win["a_hard_becomes_default"] and win["default"] == "fix_a_hard"
    # better version mix, but it loses v1-only answers: soft Fix A stays
    loses_probe = vfe.decide({"fix_a": neutral(4, 30), "fix_a_hard": neutral(0, 30)}, {"fix_a": 5, "fix_a_hard": 0}, reg_ok)
    assert loses_probe["default"] == "fix_a" and not loses_probe["criteria"]["4_probe_hits_at_least_as_many"]
    tie = vfe.decide({"fix_a": neutral(0, 30), "fix_a_hard": neutral(0, 30)}, {"fix_a": 0, "fix_a_hard": 0}, reg_ok)
    assert tie["default"] == "fix_a"                       # no gain on version mix = no clear win
    lost_test = vfe.decide({"fix_a": neutral(4, 30), "fix_a_hard": neutral(0, 31)}, {"fix_a": 1, "fix_a_hard": 1},
                           {"lost_by_hard": ["t_1"]})
    assert lost_test["default"] == "fix_a"
    less_code = vfe.decide({"fix_a": neutral(4, 30), "fix_a_hard": neutral(0, 29)}, {"fix_a": 1, "fix_a_hard": 1}, reg_ok)
    assert less_code["default"] == "fix_a"


def test_regression_compare_finds_tests_lost_and_won():
    tests = [{"id": "t_1", "question": "q1", "must_retrieve_from": ["pipelines/legacy-v1/"]},
             {"id": "t_2", "question": "q2", "must_not_retrieve_from": ["pipelines/legacy-v1/"]},
             {"id": "t_3", "question": "q3", "answer_must_contain_code": True}]           # no retrieval check
    legacy, current = chunk("pipelines/legacy-v1/a.md", "v1-legacy"), chunk("pipelines/b.md")
    retrieved = {"baseline": [legacy], "fix_a": [legacy], "fix_a_hard": [current]}
    r = vfe.regression_compare(tests, lambda q, s: retrieved[s])
    assert r["n"] == 2 and r["lost_by_hard"] == ["t_1"] and r["won_by_hard"] == ["t_2"]
    assert r["pass"] == {"baseline": 1, "fix_a": 1, "fix_a_hard": 1}
