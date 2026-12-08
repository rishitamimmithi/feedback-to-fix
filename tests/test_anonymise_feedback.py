import importlib.util
import subprocess
from pathlib import Path

from app.feedback.schema import FeedbackItem

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("anon", ROOT / "scripts" / "anonymise_feedback.py")
anon = importlib.util.module_from_spec(spec)
spec.loader.exec_module(anon)


def item(i, rater, comment=None):
    return FeedbackItem(id=f"fb_{i:04d}", source="human", question="q", answer="a", chunk_ids=[], rag_version="v",
                        answer_model="m", rating=-1, comment=comment, created_at="2026-12-09T00:00:00", rater=rater)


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
