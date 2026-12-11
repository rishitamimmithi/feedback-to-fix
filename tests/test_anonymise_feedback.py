import importlib.util
import subprocess
from pathlib import Path

from app.feedback.schema import FeedbackItem

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("anon", ROOT / "scripts" / "anonymise_feedback.py")
anon = importlib.util.module_from_spec(spec)
spec.loader.exec_module(anon)


def item(i, rater, comment=None, consent=True):
    return FeedbackItem(id=f"fb_{i:04d}", source="human", question="q", answer="a", chunk_ids=[], rag_version="v",
                        answer_model="m", rating=-1, comment=comment, created_at="2026-12-09T00:00:00", rater=rater,
                        consent=consent)


def test_nicknames_become_stable_pseudonyms():
    items = [item(1, "Priya"), item(2, "sam"), item(3, "priya "), item(4, None)]
    out, mapping = anon.pseudonymise(items, {})
    assert [i.rater for i in out] == ["rater_01", "rater_02", "rater_01", None]
    assert mapping == {"priya": "rater_01", "sam": "rater_02"}
    # a later export brings a new rater and old nicknames back: old ones keep their pseudonym
    out2, mapping2 = anon.pseudonymise([item(5, "Sam"), item(6, "alex"), item(7, "rater_01")], mapping)
    assert [i.rater for i in out2] == ["rater_02", "rater_03", "rater_01"]
    assert "Priya" not in str([i.model_dump() for i in out + out2])


def test_personal_details_are_flagged_not_edited():
    items = [item(1, None, "mail me at a.b@example.com"), item(2, None, "see https://x.io/p"),
             item(3, None, "call +91 98765 43210"), item(4, None, "ask @rishi_k"),
             item(5, None, "the kfp.dsl.pipeline decorator, v2.0.1, port 8080")]
    flags = anon.personal_details(items)
    assert {(f[0], f[2]) for f in flags} == {("fb_0001", "email"), ("fb_0002", "link"),
                                             ("fb_0003", "phone"), ("fb_0004", "handle")}
    assert items[0].comment == "mail me at a.b@example.com"          # reported only


def test_rater_map_is_gitignored_and_blocked_before_push():
    path = "data/feedback/human/rater_map.json"
    assert subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT).returncode == 0
    assert "rater_map" in (ROOT / "scripts" / "check_before_push.sh").read_text()


def test_human_derived_text_outputs_are_ignored_and_blocked(tmp_path):
    # review 2, finding 2: proposals quote unit texts; generated tests hold raters' questions
    for path in ("results/run_2026-12-20/phase5_proposals_human.yaml",
                 "results/run_2026-12-20/phase5_proposals_human_v1_classifyv2.yaml",
                 "regression_tests/human/tests_v1.yaml"):
        assert subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT).returncode == 0, path
    # the hook really blocks them if force-added: run it in a throwaway repo
    repo = tmp_path / "repo"
    (repo / "regression_tests" / "human").mkdir(parents=True)
    (repo / "regression_tests" / "human" / "tests_v1.yaml").write_text("x")
    (repo / "ok.txt").write_text("fine")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "ok.txt"], cwd=repo, check=True)
    hook = ROOT / "scripts" / "check_before_push.sh"
    assert subprocess.run(["bash", str(hook)], cwd=repo, capture_output=True).returncode == 0
    subprocess.run(["git", "add", "-f", "regression_tests/human/tests_v1.yaml"], cwd=repo, check=True)
    assert subprocess.run(["bash", str(hook)], cwd=repo, capture_output=True).returncode == 1


def test_only_consented_pseudonymised_unflagged_items_are_shared():
    items = [item(1, "rater_01", "uses v1 code"), item(2, "rater_02", "fine", consent=False),
             item(3, "Priya", "fine"), item(4, "rater_01", "mail me at a.b@example.com"),
             item(5, "rater_03", "priya here, wrong flag"), item(6, None, "see https://kubeflow.org")]
    keep, left_out = anon.shareable(items, ["priya"], reviewed=set())
    assert [i.id for i in keep] == ["fb_0001"]
    assert left_out == {"fb_0002": ["no consent"], "fb_0003": ["rater not pseudonymised"],
                        "fb_0004": ["possible personal detail, not checked by hand"],
                        "fb_0005": ["possible personal detail, not checked by hand"],   # nickname inside the text
                        "fb_0006": ["possible personal detail, not checked by hand"]}
    # a docs link Rishita checked by hand may be shared; consent can't be overridden that way
    keep2, _ = anon.shareable(items, ["priya"], reviewed={"fb_0006", "fb_0002"})
    assert [i.id for i in keep2] == ["fb_0001", "fb_0006"]


def test_verify_shared_reports_every_bad_row():
    ok = [item(1, "rater_01", "uses v1 code")]
    assert anon.verify_shared(ok, ["priya"], set()) == []
    bad = ok + [item(2, "sam", "x"), item(3, "rater_02", "x", consent=None)]
    assert anon.verify_shared(bad, ["priya"], set()) == ["fb_0002: rater not pseudonymised", "fb_0003: no consent"]


def test_analysis_loads_only_consented_human_items(tmp_path, monkeypatch):
    import app.feedback.load as load
    from app.feedback.load import write_jsonl
    write_jsonl(tmp_path / "feedback.jsonl", [item(1, "rater_01"), item(2, "rater_02", consent=False),
                                              item(3, "rater_03", consent=None)])
    monkeypatch.setattr(load, "HUMAN_DIR", tmp_path)
    assert [i.id for i in load.load_human()] == ["fb_0001"]


def test_pre_push_check_blocks_a_shared_file_with_a_real_nickname(tmp_path):
    repo = tmp_path / "repo"
    shared = repo / "data" / "feedback" / "human_anonymised"
    shared.mkdir(parents=True)
    (repo / "scripts").mkdir()
    for name in ("anonymise_feedback.py", "check_before_push.sh"):
        (repo / "scripts" / name).write_text((ROOT / "scripts" / name).read_text())
    (repo / "app").symlink_to(ROOT / "app")
    hook = repo / "scripts" / "check_before_push.sh"
    import os
    import sys
    env = {**os.environ, "PUSH_CHECK_PYTHON": sys.executable}
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    for items, expected in (([item(1, "rater_01", "uses v1 code")], 0), ([item(1, "Priya", "uses v1 code")], 1)):
        (shared / "feedback.jsonl").write_text("".join(i.model_dump_json() + "\n" for i in items))
        subprocess.run(["git", "add", "-f", "data/feedback/human_anonymised/feedback.jsonl"], cwd=repo, check=True)
        r = subprocess.run(["bash", str(hook)], cwd=repo, capture_output=True, text=True, env=env)
        assert r.returncode == expected, r.stderr
    assert "rater not pseudonymised" in r.stderr


def test_shared_copy_is_not_gitignored_but_the_raw_export_is():
    assert subprocess.run(["git", "check-ignore", "-q", "data/feedback/human_anonymised/feedback.jsonl"],
                          cwd=ROOT).returncode == 1
    assert subprocess.run(["git", "check-ignore", "-q", "data/feedback/human/feedback.jsonl"], cwd=ROOT).returncode == 0
