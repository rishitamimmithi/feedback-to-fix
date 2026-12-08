import pytest

from app.feedback import synthetic

ANSWER_ROW = {"question_id": "q001", "question": "How do I compile?", "answer": "Use kfp compile.",
              "rag_version": "docs_v0+prompt_v1+k5", "model": "openai/gpt-oss-20b",
              "chunks": [{"id": "cli.md#016", "version": "v2", "kind": "prose", "text": "Compile pipelines\nFor example:"}]}


def test_parse_plain_fenced_and_think_wrapped_json():
    assert synthetic.parse_output('{"rating": -1, "comment": "wrong", "edited_answer": null}').rating == -1
    fenced = '```json\n{"rating": 1, "comment": "ok"}\n```'
    assert synthetic.parse_output(fenced).comment == "ok"
    assert synthetic.parse_output('<think>{"no": 1}</think>{"rating": 0}').rating == 0


@pytest.mark.parametrize("bad, why", [("no json here", "no JSON object"), ('{"rating": 5}', "rating"),
                                      ('{"comment": "missing rating"}', "rating")])
def test_parse_rejects_invalid(bad, why):
    # ValueError (pydantic's ValidationError is one) naming the problem; an unrelated crash would not match.
    with pytest.raises(ValueError, match=why):
        synthetic.parse_output(bad)


def test_persona_plan_is_reproducible_and_distinct():
    personas = sorted(synthetic.load_personas())
    a = synthetic.assign_personas(["q1", "q2", "q3"], personas, 2, seed=13)
    assert a == synthetic.assign_personas(["q1", "q2", "q3"], personas, 2, seed=13)
    assert all(len(set(p)) == 2 for p in a.values())


def test_prompt_has_persona_question_answer_sources_but_no_taxonomy():
    personas = synthetic.load_personas()
    msgs = synthetic.build_messages(ANSWER_ROW, "beginner", personas["beginner"])
    user = msgs[1]["content"]
    assert "beginner" in user and "How do I compile?" in user and "Use kfp compile." in user
    assert "cli.md#016 (docs version: v2" in user
    # The generator must never see our label names (avoids label leakage into synthetic comments).
    for label in ["outdated version", "hallucinated", "taxonomy", "Retrieval ›", "missing code"]:
        assert label.lower() not in (msgs[0]["content"] + user).lower()


def test_generate_retries_once_then_succeeds():
    replies = iter(["sorry, here you go", '{"rating": -1, "comment": "thats v1"}'])
    calls = []

    def fake_chat(messages, temperature, purpose, model):
        calls.append((len(messages), purpose, model))
        return next(replies)

    fb, attempts = synthetic.generate_one([{"role": "user", "content": "x"}], fake_chat, 0.9)
    assert fb.comment == "thats v1" and attempts == 2
    assert calls[1][0] == 3  # retry includes the bad reply + a reminder
    assert calls[0][1:] == ("synthetic_feedback", synthetic.GENERATOR_MODEL)


def test_generate_gives_up_after_two_invalid_outputs():
    fb, attempts = synthetic.generate_one([], lambda *a, **k: "nope", 0.9)
    assert fb is None and attempts == 2


def test_item_is_labelled_synthetic_with_provenance():
    fb = synthetic.GeneratedFeedback(rating=-1, comment="  wrong cmd ", edited_answer="")
    item = synthetic.to_item(3, ANSWER_ROW, "terse_engineer", fb, 0.9)
    assert item.id == "syn_0003" and item.source == "synthetic"
    assert item.comment == "wrong cmd" and item.edited_answer is None
    assert (item.generator_model, item.generator_prompt, item.persona) == (synthetic.GENERATOR_MODEL, "v1", "terse_engineer")
    assert item.chunk_ids == ["cli.md#016"]
