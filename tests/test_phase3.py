import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

from app.feedback.schema import FeedbackItem
from app.structured import InvalidOutput
from app.taxonomy import label_ids, load_taxonomy
from pipeline import classify as cls
from pipeline import decompose as dec
from pipeline.run_phase3 import build_report, process_item

TAX = load_taxonomy()


def item(comment="wrong flag and the link is dead, nice explanation though", edited=None, rating=-1):
    return FeedbackItem(id="syn_0101", source="synthetic", question="How do I compile?", answer="Use kfp compile.",
                        chunk_ids=["a#000"], rag_version="v", answer_model="m", rating=rating,
                        comment=comment, edited_answer=edited, created_at="t")


def fake_chat(replies: dict):
    """Reply by purpose; records calls."""
    calls = []

    def chat(messages, purpose, extra_body=None, **kw):
        calls.append(purpose)
        r = replies[purpose]
        return r.pop(0) if isinstance(r, list) else r
    return chat, calls


DECOMP = json.dumps({"units": [{"text": "The flag is wrong.", "polarity": "problem"},
                               {"text": "The link is dead.", "polarity": "problem"},
                               {"text": "The explanation is nice.", "polarity": "praise"}]})


def labels(*triples):
    return json.dumps({"labels": [{"unit": i, "label": l, "confidence": c} for i, (l, c) in enumerate(triples, 1)]})


def test_decompose_prompt_contains_comment_and_correction():
    msgs = dec.build_messages(item(edited="Use kfp dsl compile --py x.py"))
    assert "wrong flag" in msgs[1]["content"] and "kfp dsl compile --py" in msgs[1]["content"]


def test_human_feedback_gets_the_clean_v3_prompt_and_synthetic_stays_on_v2():
    # v2's examples echo synthetic items, so human items must never be decomposed with it
    human = dec.build_messages(item().model_copy(update={"source": "human"}))[0]["content"]
    synthetic = dec.build_messages(item().model_copy(update={"source": "synthetic"}))[0]["content"]
    assert human == (ROOT / "prompts/v3/decompose_system.txt").read_text(encoding="utf-8").strip()
    assert synthetic == (ROOT / "prompts/v2/decompose_system.txt").read_text(encoding="utf-8").strip()
    assert "yaml part" not in human                       # the v2 example that echoes syn_0003


def test_bare_rating_is_not_sent_to_llm():
    chat, calls = fake_chat({})
    r = dec.decompose(item(comment=None), chat)
    assert r.value.units == [] and calls == []


def test_few_shot_prompt_adds_examples_zero_shot_does_not():
    zs, fs = cls.system_prompt(TAX, "zero_shot"), cls.system_prompt(TAX, "few_shot")
    assert "Examples" not in zs and "Examples" in fs
    assert all(i in zs for i in label_ids(TAX))


def test_check_rejects_missing_units_and_unknown_labels():
    check = cls.make_check(2, label_ids(TAX))
    for bad in (labels(("praise", "high")), labels(("praise", "high"), ("made.up", "high"))):
        try:
            check(cls.Labels.model_validate_json(bad))
            raise AssertionError("should fail")
        except InvalidOutput:
            pass
    check(cls.Labels.model_validate_json(labels(("praise", "high"), ("other", "low"))))


def test_low_confidence_rule():
    hi = lambda l: {"label": l, "confidence": "high"}  # noqa: E731
    assert not cls.is_low_confidence(hi("praise"), hi("praise"))
    assert cls.is_low_confidence(hi("praise"), hi("other"))
    assert cls.is_low_confidence(hi("praise"), {"label": "praise", "confidence": "low"})


def test_process_item_end_to_end_with_retry():
    chat, calls = fake_chat({
        "decompose": DECOMP,
        "classify_zero_shot": [labels(("answer.hallucinated_api", "high")),  # wrong count -> retry
                               labels(("answer.hallucinated_api", "high"), ("other", "medium"), ("praise", "high"))],
        "classify_few_shot": labels(("answer.wrong_command", "high"), ("other", "high"), ("praise", "high")),
    })
    rec = process_item(item(), TAX, chat)
    assert calls == ["decompose", "classify_zero_shot", "classify_zero_shot", "classify_few_shot"]
    assert [u["unit_id"] for u in rec["units"]] == ["syn_0101_u1", "syn_0101_u2", "syn_0101_u3"]
    assert rec["units"][0]["label"] == "answer.wrong_command"          # provisional final = few-shot
    assert [u["low_confidence"] for u in rec["units"]] == [True, False, False]
    assert rec["attempts"] == {"decompose": 1, "zero_shot": 2, "few_shot": 1}

    report = build_report([rec], "synthetic")
    assert report["status"] == "SYNTHETIC — not a headline result"
    assert report["json_validity"]["zero_shot"] == {"calls": 1, "valid_first_try": 0, "valid_after_retry": 1,
                                                    "failed": 0, "invalid_first_try_rate": 1.0}
    assert report["setup_agreement"]["n"] == 3 and report["low_confidence_units"] == 1


def test_failed_decomposition_is_recorded_not_crashed():
    chat, _ = fake_chat({"decompose": "not json"})
    rec = process_item(item(), TAX, chat)
    assert rec["units"] is None and rec["attempts"]["decompose"] == 3
    assert build_report([rec], "synthetic")["json_validity"]["decompose"]["failed"] == 1


def test_runner_stops_cleanly_on_long_rate_limit(tmp_path, monkeypatch, capsys):
    import json as _json
    import sys as _sys
    from types import SimpleNamespace

    import pytest as _pytest

    from app.llm import RateLimitTooLong
    from pipeline import run_phase3 as rp

    out = tmp_path / "units_synthetic_v1.jsonl"
    out.write_text(_json.dumps({"feedback_id": "syn_0001", "units": []}) + "\n")
    items = [SimpleNamespace(id="syn_0001"), SimpleNamespace(id="syn_0002"), SimpleNamespace(id="syn_0003")]
    calls = []

    def fake_process(item, tax, chat_fn, model=None):
        calls.append(item.id)
        raise RateLimitTooLong("Groq asked to wait 431s: tokens per day")

    monkeypatch.setattr(rp, "load_synthetic", lambda: items)
    monkeypatch.setattr(rp, "output_path", lambda source: out)
    monkeypatch.setattr(rp, "process_item", fake_process)
    monkeypatch.setattr(rp, "load_taxonomy", lambda: {"version": 1})
    monkeypatch.setattr(_sys, "argv", ["run_phase3", "--source", "synthetic"])
    with _pytest.raises(SystemExit) as e:
        rp.main()
    assert e.value.code == 2 and calls == ["syn_0002"]            # done item skipped, stopped at the next one
    assert out.read_text().count("\n") == 1                       # nothing half-written
    assert "Resume later with: python -m pipeline.run_phase3 --source synthetic" in capsys.readouterr().out


def rec(fid, pairs, **meta):
    """A stored record whose units have the given (zero_shot, few_shot) labels."""
    units = [{"text": "t", "polarity": "problem", "zero_shot": {"label": z, "confidence": "high"},
              "few_shot": {"label": f, "confidence": "high"}, "label": f, "low_confidence": z != f} for z, f in pairs]
    return {"feedback_id": fid, "units": units, "attempts": {"decompose": 1, "zero_shot": 1, "few_shot": 1},
            "errors": {"decompose": [], "zero_shot": ["rule: unknown label 'x'"], "few_shot": []}, **meta}


def test_report_agreement_and_kappa_by_hand():
    from pipeline.run_phase3 import build_report
    # zs = a a b b, fs = a b b b: observed agreement 3/4; chance = .5*.25 + .5*.75 = .5; kappa = (.75-.5)/(1-.5) = .5
    r = build_report([rec("syn_0101", [("a", "a"), ("a", "b")]), rec("syn_0102", [("b", "b"), ("b", "b")])], "synthetic")
    assert r["setup_agreement"]["percent"] == 75.0 and r["setup_agreement"]["cohen_kappa"] == 0.5
    assert r["failed_attempts_by_kind"] == {"rule": 2}


def test_report_excludes_items_the_prompt_was_tuned_on():
    from pipeline.run_phase3 import build_report
    r = build_report([rec("syn_0003", [("a", "a")]), rec("syn_0061", [("a", "a")]), rec("syn_0101", [("a", "b")])], "synthetic")
    assert r["excluded_items"] == ["syn_0003", "syn_0061"] and r["items"] == 1 and r["units"] == 1
    assert build_report([rec("syn_0003", [("a", "a")])], "human")["excluded_items"] == []   # only for synthetic


def test_resume_refuses_mixed_versions():
    from pipeline.run_phase3 import resume_mismatches
    meta = {"decompose_prompt": "v3", "classify_prompt": "v1", "taxonomy_version": 1, "model": "m"}
    old = [{"decompose_prompt": "v2", "classify_prompt": "v1", "taxonomy_version": 1}]   # no model field: tolerated
    assert resume_mismatches(old, meta) == ["decompose_prompt: file has 'v2', current is 'v3'"]
    assert resume_mismatches([{**meta}], meta) == []
    assert resume_mismatches([{**meta, "model": "other"}], meta) == ["model: file has 'other', current is 'm'"]


def test_runner_exits_1_instead_of_mixing_versions(tmp_path, monkeypatch, capsys):
    import json as _json
    import sys as _sys
    from types import SimpleNamespace

    import pytest as _pytest

    from pipeline import run_phase3 as rp

    out = tmp_path / "units_synthetic_v1.jsonl"
    out.write_text(_json.dumps(rec("syn_0101", [("a", "a")], decompose_prompt="v0", classify_prompt="v1",
                                    taxonomy_version=1)) + "\n")
    monkeypatch.setattr(rp, "load_synthetic", lambda: [SimpleNamespace(id="syn_0102")])
    monkeypatch.setattr(rp, "output_path", lambda source: out)
    monkeypatch.setattr(rp, "process_item", lambda *a, **k: 1 / 0)    # must never be reached
    monkeypatch.setattr(rp, "load_taxonomy", lambda: {"version": 1})
    monkeypatch.setattr(_sys, "argv", ["run_phase3", "--source", "synthetic"])
    with _pytest.raises(SystemExit) as e:
        rp.main()
    assert e.value.code == 1 and "Refusing to resume: decompose_prompt" in capsys.readouterr().out


def test_failed_classification_leaves_units_unlabelled_and_low_confidence():
    good = json.dumps({"labels": [{"unit": i, "label": "answer.wrong_command", "confidence": "high"} for i in (1, 2, 3)]})
    chat, calls = fake_chat({"decompose": DECOMP,
                             "classify_zero_shot": ["not json"] * 3,      # fails every attempt
                             "classify_few_shot": good})
    rec = process_item(item(), TAX, chat)
    assert rec["attempts"]["zero_shot"] == 3 and rec["attempts"]["few_shot"] == 1
    assert all(u["zero_shot"] is None and u["few_shot"]["label"] == "answer.wrong_command" for u in rec["units"])
    assert all(u["low_confidence"] for u in rec["units"])          # one setup missing -> never "confident"
    assert all(u["label"] == "answer.wrong_command" for u in rec["units"])
    report = build_report([rec], "human")
    assert report["setup_agreement"]["n"] == 0 and report["low_confidence_units"] == 3


def test_report_only_makes_no_llm_calls(tmp_path, monkeypatch):
    import json as _json
    import sys as _sys
    from types import SimpleNamespace

    from pipeline import run_phase3 as rp

    out = tmp_path / "units_synthetic_v1.jsonl"
    out.write_text(_json.dumps(rec("syn_0101", [("a", "b")], decompose_prompt="v2", classify_prompt="v1",
                                    taxonomy_version=1)) + "\n")
    monkeypatch.setattr(rp, "load_synthetic", lambda: [SimpleNamespace(id="syn_0101"), SimpleNamespace(id="syn_0102")])
    monkeypatch.setattr(rp, "output_path", lambda source: out)
    monkeypatch.setattr(rp, "process_item", lambda *a, **k: 1 / 0)      # any LLM step would crash the test
    monkeypatch.setattr(rp, "load_taxonomy", lambda: {"version": 1})
    monkeypatch.setattr(rp, "ROOT", tmp_path)
    monkeypatch.setattr(_sys, "argv", ["run_phase3", "--source", "synthetic", "--report-only"])
    rp.main()
    reports = list(tmp_path.glob("results/run_*/phase3_synthetic_report.json"))
    assert len(reports) == 1 and _json.loads(reports[0].read_text())["items"] == 1



def test_reclassify_keeps_units_and_only_changes_labels():
    from pipeline.run_phase3 import reclassify_record
    chat, _ = fake_chat({"decompose": DECOMP,
                         "classify_zero_shot": labels(("answer.wrong_command", "high"), ("other", "high"), ("praise", "high")),
                         "classify_few_shot": labels(("answer.wrong_command", "high"), ("other", "high"), ("praise", "high"))})
    original = process_item(item(), TAX, chat)
    relabel = labels(("answer.hallucinated_api", "high"), ("retrieval.wrong_page", "high"), ("praise", "low"))
    chat2, calls = fake_chat({"classify_zero_shot": relabel, "classify_few_shot": relabel})
    new = reclassify_record(original, item(), TAX, chat2, model="m")
    assert sorted(calls) == ["classify_few_shot", "classify_zero_shot"]          # no decompose call
    assert [(u["unit_id"], u["text"], u["polarity"]) for u in new["units"]] == \
           [(u["unit_id"], u["text"], u["polarity"]) for u in original["units"]]
    assert [u["label"] for u in original["units"]] == ["answer.wrong_command", "other", "praise"]
    assert [u["label"] for u in new["units"]] == ["answer.hallucinated_api", "retrieval.wrong_page", "praise"]
    assert new["units"][2]["low_confidence"] is True                             # "low" confidence carried
    assert new["reclassified_from"] == original["classify_prompt"]
    assert new["decompose_prompt"] == original["decompose_prompt"] and new["attempts"]["decompose"] == 1
