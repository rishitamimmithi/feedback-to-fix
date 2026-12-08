"""The labelling helper, driven by scripted keystrokes against a real gold file in tmp_path."""

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

from pipeline.gold import build_queue, load_gold, progress

spec = importlib.util.spec_from_file_location("label_units", Path(__file__).parents[1] / "scripts" / "label_units.py")
lu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lu)

TAX = {"version": 1, "labels": [
    {"id": "retrieval.outdated_version", "definition": "old docs"},
    {"id": "answer.wrong_command", "definition": "bad command"},
    {"id": "praise", "definition": "positive"},
    {"id": "other", "definition": "none fits"}]}

ITEMS = {
    "fb_1": SimpleNamespace(source="human", question="How do I compile a pipeline?", rating=-1,
                            comment="uses v1, and the command fails", edited_answer=None, answer="ANSWER-1"),
    "fb_2": SimpleNamespace(source="human", question="What is a component?", rating=1,
                            comment="great", edited_answer=None, answer="ANSWER-2"),
    "fb_3": SimpleNamespace(source="human", question="What is a component?", rating=0,       # bare rating
                            comment=None, edited_answer=None, answer="ANSWER-3"),
}
RECORDS = [  # LLM output, including labels the labeller must NOT see
    {"feedback_id": "fb_1", "units": [
        {"unit_id": "fb_1_u1", "text": "Uses v1 docs.", "polarity": "problem", "label": "retrieval.outdated_version"},
        {"unit_id": "fb_1_u2", "text": "The command fails.", "polarity": "problem", "label": "answer.wrong_command"}]},
    {"feedback_id": "fb_2", "units": [
        {"unit_id": "fb_2_u1", "text": "Great answer.", "polarity": "praise", "label": "praise"}]},
    {"feedback_id": "fb_3", "units": []},
]


def run(keys, lines, out, queue=None):
    keys, lines, shown = iter(keys), iter(lines), []
    p = lu.run_session(queue or build_queue(RECORDS, ITEMS), TAX, out, read_key=lambda: next(keys),
                       read_line=lambda: next(lines), show=shown.append)
    return p, "\n".join(map(str, shown))


def test_queue_is_blind_to_llm_labels_and_skips_empty_items():
    queue = build_queue(RECORDS, ITEMS)
    sides = [e["side"] for e in queue]
    assert sides == sorted(sides, key=lambda s: s != "dev")   # dev questions come first
    assert {e["feedback_id"] for e in queue} == {"fb_1", "fb_2"}
    for e in queue:
        for u in e["units"]:
            assert set(u) == {"unit_id", "text"}            # no label / polarity / confidence


def test_full_session_with_missed_point_and_invalid_unit(tmp_path):
    out = tmp_path / "labels_human.jsonl"
    # fb_1: u1 -> key 1, u2 -> x (not a real unit); one missed point labelled with key 2
    # fb_2: u1 -> key 3; no missed points
    keys = ["1", "x", "2", "3"]
    lines = ["the flag name is wrong", "", ""]
    queue = build_queue(RECORDS, ITEMS)
    if queue[0]["feedback_id"] == "fb_2":                    # order depends on the dev/held-out hash
        keys, lines = ["3", "1", "x", "2"], ["", "the flag name is wrong", ""]
    p, shown = run(keys, lines, out, queue)
    assert p == {"units_done": 3, "units_total": 3, "items_done": 2, "items_total": 2}
    units, items = load_gold(out)
    assert units["fb_1_u1"]["label"] == "retrieval.outdated_version" and units["fb_1_u1"]["valid"] is True
    assert units["fb_1_u2"]["valid"] is False and units["fb_1_u2"]["label"] is None
    assert units["fb_2_u1"]["label"] == "praise"
    assert items["fb_1"]["missed"] == [{"text": "the flag name is wrong", "label": "answer.wrong_command"}]
    assert items["fb_2"]["missed"] == []
    assert "polarity" not in shown and "problem" not in shown     # nothing from the LLM leaks to the screen


def test_quit_and_resume_continues_where_it_stopped(tmp_path):
    out = tmp_path / "labels_human.jsonl"
    queue = build_queue(RECORDS, ITEMS)
    first = queue[0]
    p, _ = run(["4", "q"], [""], out, queue)                 # label one unit, then quit (any queue order)
    assert p["units_done"] == 1
    lines_before = out.read_text().count("\n")
    # second session: the labelled unit is not asked again
    n_left = 3 - 1
    p, shown = run(["4"] * n_left, [""] * 5, out, queue)
    assert p["units_done"] == 3 and p["items_done"] == 2
    assert first["units"][0]["text"] not in shown
    assert out.read_text().count("\n") > lines_before


def test_undo_clears_and_relabels_the_previous_unit(tmp_path):
    out = tmp_path / "labels_human.jsonl"
    queue = [e for e in build_queue(RECORDS, ITEMS) if e["feedback_id"] == "fb_1"]
    run(["1", "u", "2", "2", "q"], [""], out, queue)
    units, _ = load_gold(out)
    assert units["fb_1_u1"]["label"] == "answer.wrong_command"     # 1 undone, relabelled as 2
    assert units["fb_1_u2"]["label"] == "answer.wrong_command"


def test_skip_leaves_item_open_and_help_keys_do_not_label(tmp_path):
    out = tmp_path / "labels_human.jsonl"
    queue = [e for e in build_queue(RECORDS, ITEMS) if e["feedback_id"] == "fb_1"]
    p, shown = run(["?", "a", "z", "s", "1"], [], out, queue)
    units, items = load_gold(out)
    assert "fb_1_u1" not in units and units["fb_1_u2"]["label"] == "retrieval.outdated_version"
    assert "fb_1" not in items                                     # skipped unit -> item not finished
    assert "old docs" in shown and "ANSWER-1" in shown and "unknown key" in shown
    assert progress(queue, units, items)["items_done"] == 0


def test_rows_record_side_source_and_taxonomy_version(tmp_path):
    out = tmp_path / "labels_human.jsonl"
    queue = [e for e in build_queue(RECORDS, ITEMS) if e["feedback_id"] == "fb_2"]
    run(["3"], [""], out, queue)
    row = json.loads(out.read_text().splitlines()[0])
    assert row["side"] in ("dev", "heldout") and row["source"] == "human" and row["taxonomy_version"] == 1


def test_keys_skip_reserved_letters():
    keys = lu.label_keys({"labels": [{"id": f"l{i}"} for i in range(12)]})
    assert list(keys)[:9] == list("123456789") and not set(keys) & lu.RESERVED


def test_quit_while_labelling_a_missed_point_stops_and_keeps_the_item_open(tmp_path):
    # regression: a non-label key here used to loop forever ("press a label key")
    out = tmp_path / "labels_human.jsonl"
    queue = [e for e in build_queue(RECORDS, ITEMS) if e["feedback_id"] == "fb_2"]
    p, _ = run(["3", "z", "q"], ["a missed point"], out, queue)
    units, items = load_gold(out)
    assert units["fb_2_u1"]["label"] == "praise" and "fb_2" not in items and p["items_done"] == 0
    p, _ = run(["s"], ["dropped point", ""], out, queue)          # next session: drop it, finish
    _, items = load_gold(out)
    assert items["fb_2"]["missed"] == [] and p["items_done"] == 1


def test_units_whose_text_changed_are_asked_again(tmp_path):
    out = tmp_path / "labels_human.jsonl"
    queue = [e for e in build_queue(RECORDS, ITEMS) if e["feedback_id"] == "fb_2"]
    run(["3"], [""], out, queue)
    assert json.loads(out.read_text().splitlines()[0])["unit_text"] == "Great answer."
    queue[0]["units"][0]["text"] = "Great answer, but slow."            # decomposition re-run
    p, shown = run(["9", "4"], [""], out, queue)                          # 9 = unknown key, 4 = other
    assert "changed text since labelling" in shown and "Great answer, but slow." in shown
    units, items = load_gold(out)
    assert units["fb_2_u1"]["label"] == "other" and units["fb_2_u1"]["unit_text"] == "Great answer, but slow."
    assert p["items_done"] == 1


def test_comment_with_no_units_is_queued_for_missed_points_only(tmp_path):
    items = {**ITEMS, "fb_4": SimpleNamespace(source="human", question="How do I cache a step?", rating=-1,
                                              comment="it ignored my question about caching", edited_answer=None,
                                              answer="A")}
    records = RECORDS + [{"feedback_id": "fb_4", "units": None}]          # decomposition failed
    queue = [e for e in build_queue(records, items) if e["feedback_id"] == "fb_4"]
    assert queue[0]["units"] == [] and queue[0]["decomposition_failed"] is True
    out = tmp_path / "labels_human.jsonl"
    p, shown = run(["2"], ["caching question ignored", ""], out, queue)
    _, gold_items = load_gold(out)
    assert "decomposition failed" in shown
    assert gold_items["fb_4"]["missed"] == [{"text": "caching question ignored", "label": "answer.wrong_command"}]
    assert p["items_done"] == 1


def test_item_reopens_when_its_set_of_units_changes(tmp_path):
    out = tmp_path / "labels_human.jsonl"
    queue = [e for e in build_queue(RECORDS, ITEMS) if e["feedback_id"] == "fb_2"]
    run(["3"], [""], out, queue)
    queue[0]["units"].append({"unit_id": "fb_2_u2", "text": "But it was slow."})   # re-decomposed: one more unit
    p, shown = run(["4"], ["", ""], out, queue)
    units, items = load_gold(out)
    assert units["fb_2_u2"]["label"] == "other" and items["fb_2"]["unit_ids"] == ["fb_2_u1", "fb_2_u2"]
    assert "Points the LLM MISSED" in shown and p["items_done"] == 1
