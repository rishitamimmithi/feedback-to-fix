import pytest
import shutil
import json
import importlib.util
import subprocess
from pathlib import Path

from app.feedback.schema import FeedbackItem

# These tests run the real pre-push hook against throwaway git repositories, so they need the git program.
# The slim Docker image has none; there they are skipped (not faked) and run in CI and locally.
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed (slim Docker image)")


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


@needs_git
def test_rater_map_is_gitignored_and_blocked_before_push():
    path = "data/feedback/human/rater_map.json"
    assert subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT).returncode == 0
    assert "rater_map" in (ROOT / "scripts" / "check_before_push.sh").read_text()


@needs_git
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
    keep, left_out = anon.shareable(items, ["priya"], reviewed={})
    assert [i.id for i in keep] == ["fb_0001"]
    assert left_out == {"fb_0002": ["no consent"], "fb_0003": ["rater not pseudonymised"],
                        "fb_0004": ["possible personal detail, not checked by hand"],
                        "fb_0005": ["possible personal detail, not checked by hand"],   # nickname inside the text
                        "fb_0006": ["possible personal detail, not checked by hand"]}
    # a docs link Rishita checked by hand may be shared; consent can't be overridden that way
    checked = {"fb_0006": anon.item_hash(items[5]), "fb_0002": anon.item_hash(items[1])}
    keep2, _ = anon.shareable(items, ["priya"], reviewed=checked)
    assert [i.id for i in keep2] == ["fb_0001", "fb_0006"]


def test_a_hand_check_never_covers_a_different_item_with_the_same_id():
    checked = item(6, None, "see https://kubeflow.org")
    reused_id = item(6, None, "mail me at a.b@example.com")       # e.g. after a DB reset
    reviewed = {"fb_0006": anon.item_hash(checked)}
    assert [i.id for i in anon.shareable([checked], [], reviewed)[0]] == ["fb_0006"]
    assert anon.shareable([reused_id], [], reviewed)[0] == []


def test_verify_shared_reports_every_bad_row():
    ok = [item(1, "rater_01", "uses v1 code")]
    assert anon.verify_shared(ok, ["priya"], {}) == []
    bad = ok + [item(2, "sam", "x"), item(3, "rater_02", "x", consent=None)]
    assert anon.verify_shared(bad, ["priya"], {}) == ["fb_0002: rater not pseudonymised", "fb_0003: no consent"]


def test_analysis_loads_only_consented_human_items(tmp_path, monkeypatch):
    import app.feedback.load as load
    from app.feedback.load import write_jsonl
    write_jsonl(tmp_path / "feedback.jsonl", [item(1, "rater_01"), item(2, "rater_02", consent=False),
                                              item(3, "rater_03", consent=None)])
    monkeypatch.setattr(load, "HUMAN_DIR", tmp_path)
    assert [i.id for i in load.load_human()] == ["fb_0001"]


def _hook_repo(tmp_path, with_map=True):
    import os
    import sys
    repo = tmp_path / "repo"
    (repo / "data" / "feedback" / "human_anonymised").mkdir(parents=True)
    (repo / "scripts").mkdir()
    for name in ("anonymise_feedback.py", "check_before_push.sh"):
        (repo / "scripts" / name).write_text((ROOT / "scripts" / name).read_text())
    (repo / "app").symlink_to(ROOT / "app")
    if with_map:   # the private map exists only on Rishita's laptop
        (repo / "data" / "feedback" / "human").mkdir()
        (repo / "data" / "feedback" / "human" / "rater_map.json").write_text('{"priya": "rater_01"}')
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    for k, v in (("user.email", "t@example.com"), ("user.name", "t")):
        subprocess.run(["git", "config", k, v], cwd=repo, check=True)
    env = {**os.environ, "PUSH_CHECK_PYTHON": sys.executable}

    def commit(name, items=None, text=None):
        path = repo / "data" / "feedback" / "human_anonymised" / name
        path.write_text(text if text is not None else "".join(i.model_dump_json() + "\n" for i in items))
        subprocess.run(["git", "add", "-f", str(path)], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "x"], cwd=repo, check=True)
        return path

    def hook():
        return subprocess.run(["bash", "scripts/check_before_push.sh"], cwd=repo, capture_output=True, text=True, env=env)
    return commit, hook


GOOD = [item(1, "rater_01", "uses v1 code")]


@needs_git
def test_pre_push_passes_a_clean_shared_copy(tmp_path):
    commit, hook = _hook_repo(tmp_path)
    commit("feedback.jsonl", GOOD)
    assert hook().returncode == 0


@needs_git
def test_pre_push_blocks_a_nickname_in_the_rater_field_or_in_the_text(tmp_path):
    for i, bad in enumerate(([item(1, "Priya", "uses v1 code")], [item(1, "rater_01", "Priya here: uses v1 code")])):
        commit, hook = _hook_repo(tmp_path / str(i))
        commit("feedback.jsonl", bad)
        r = hook()
        assert r.returncode == 1 and "may not be shared" in r.stderr


@needs_git
def test_pre_push_checks_history_not_the_file_on_disk(tmp_path):
    # review 3, finding 1: a bad version committed earlier is still in what gets pushed
    commit, hook = _hook_repo(tmp_path)
    path = commit("feedback.jsonl", [item(1, "rater_01", "x", consent=False)])
    commit("feedback.jsonl", GOOD)                                   # HEAD is clean now
    assert hook().returncode == 1
    commit2, hook2 = _hook_repo(tmp_path / "b")
    path = commit2("feedback.jsonl", [item(1, "rater_01", "x", consent=False)])
    path.write_text(GOOD[0].model_dump_json() + "\n")                # fixed on disk, not committed
    assert hook2().returncode == 1
    path.unlink()                                                    # deleted on disk, still tracked
    assert hook2().returncode == 1


@needs_git
def test_pre_push_blocks_other_files_in_the_shared_folder_and_a_missing_map(tmp_path):
    commit, hook = _hook_repo(tmp_path)
    commit("other.jsonl", text="anything")
    assert hook().returncode == 1 and "unexpected file" in hook().stderr
    commit2, hook2 = _hook_repo(tmp_path / "nomap", with_map=False)
    commit2("feedback.jsonl", GOOD)
    r = hook2()
    assert r.returncode == 1 and "rater_map.json is missing" in r.stderr


@needs_git
def test_pre_push_accepts_a_hand_checked_item_only_while_its_text_is_unchanged(tmp_path):
    commit, hook = _hook_repo(tmp_path)
    link = item(2, "rater_01", "see https://kubeflow.org")
    commit("reviewed_by_hand.json", text=json.dumps({"fb_0002": anon.item_hash(link)}))
    commit("feedback.jsonl", [link])
    assert hook().returncode == 0
    commit2, hook2 = _hook_repo(tmp_path / "b")
    commit2("reviewed_by_hand.json", text=json.dumps({"fb_0002": anon.item_hash(link)}))
    commit2("feedback.jsonl", [item(2, "rater_01", "mail a.b@example.com")])
    assert hook2().returncode == 1


@needs_git
def test_shared_copy_is_not_gitignored_but_the_raw_export_is():
    assert subprocess.run(["git", "check-ignore", "-q", "data/feedback/human_anonymised/feedback.jsonl"],
                          cwd=ROOT).returncode == 1
    assert subprocess.run(["git", "check-ignore", "-q", "data/feedback/human/feedback.jsonl"], cwd=ROOT).returncode == 0


def test_share_keeps_only_hand_checks_that_still_match_and_refuses_unknown_ids(tmp_path, monkeypatch):
    import pytest
    monkeypatch.setattr(anon, "SHARED_DIR", tmp_path)
    monkeypatch.setattr(anon, "SHARED", tmp_path / "feedback.jsonl")
    monkeypatch.setattr(anon, "REVIEWED", tmp_path / "reviewed_by_hand.json")
    old = item(2, "rater_01", "see https://kubeflow.org")
    (tmp_path / "reviewed_by_hand.json").write_text(json.dumps({"fb_0002": anon.item_hash(old), "fb_0009": "x"}))
    edited = item(2, "rater_01", "see https://kubeflow.org and mail a.b@example.com")
    anon.share([GOOD[0], edited], {}, "")
    assert json.loads((tmp_path / "reviewed_by_hand.json").read_text()) == {}      # stale + vanished checks dropped
    assert [json.loads(l)["id"] for l in (tmp_path / "feedback.jsonl").read_text().splitlines()] == ["fb_0001"]
    with pytest.raises(SystemExit, match="not in the export"):
        anon.share([GOOD[0]], {}, "fb_0042")
