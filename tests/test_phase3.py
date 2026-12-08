import json

from app.feedback.schema import FeedbackItem
from app.structured import InvalidOutput
from app.taxonomy import label_ids, load_taxonomy
from pipeline import classify as cls
from pipeline import decompose as dec
from pipeline.run_phase3 import build_report, process_item

TAX = load_taxonomy()


def item(comment="wrong flag and the link is dead, nice explanation though", edited=None, rating=-1):
    return FeedbackItem(id="syn_0001", source="synthetic", question="How do I compile?", answer="Use kfp compile.",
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
    assert [u["unit_id"] for u in rec["units"]] == ["syn_0001_u1", "syn_0001_u2", "syn_0001_u3"]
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

    def fake_process(item, tax, chat_fn):
        calls.append(item.id)
        raise RateLimitTooLong("Groq asked to wait 431s: tokens per day")

    monkeypatch.setattr(rp, "load_synthetic", lambda: items)
    monkeypatch.setattr(rp, "output_path", lambda source: out)
    monkeypatch.setattr(rp, "process_item", fake_process)
    monkeypatch.setattr(rp, "load_taxonomy", lambda: {})
    monkeypatch.setattr(_sys, "argv", ["run_phase3", "--source", "synthetic"])
    with _pytest.raises(SystemExit) as e:
        rp.main()
    assert e.value.code == 2 and calls == ["syn_0002"]            # done item skipped, stopped at the next one
    assert out.read_text().count("\n") == 1                       # nothing half-written
    assert "Resume later with: python -m pipeline.run_phase3 --source synthetic" in capsys.readouterr().out
