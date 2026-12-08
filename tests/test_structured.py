from pydantic import BaseModel

from app.structured import InvalidOutput, call_structured, extract_json


class Out(BaseModel):
    n: int


def scripted(*replies):
    calls = []
    it = iter(replies)

    def chat(messages, purpose, extra_body, **kw):
        calls.append({"messages": messages, "purpose": purpose, "extra_body": extra_body, **kw})
        return next(it)
    return chat, calls


def test_extract_json_handles_fences_and_think():
    assert extract_json('```json\n{"n": 1}\n```') == {"n": 1}
    assert extract_json('<think>{"x": 0}</think> {"n": 2}') == {"n": 2}


def test_first_try_success_uses_json_mode():
    chat, calls = scripted('{"n": 3}')
    r = call_structured([{"role": "user", "content": "q"}], Out, chat, purpose="p", model="m")
    assert r.value.n == 3 and r.attempts == 1 and r.errors == []
    assert calls[0]["extra_body"]["response_format"] == {"type": "json_object"} and calls[0]["model"] == "m"


def test_retry_shows_model_the_error():
    chat, calls = scripted('{"n": "lots"}', '{"n": 4}')
    r = call_structured([{"role": "user", "content": "q"}], Out, chat, purpose="p")
    assert r.value.n == 4 and r.attempts == 2 and len(r.errors) == 1
    assert "invalid" in calls[1]["messages"][-1]["content"].lower()


def test_custom_check_failure_triggers_retry():
    def must_be_even(o):
        if o.n % 2:
            raise InvalidOutput("n must be even")
    chat, calls = scripted('{"n": 3}', '{"n": 6}')
    r = call_structured([], Out, chat, purpose="p", check=must_be_even)
    assert r.value.n == 6 and "n must be even" in r.errors[0]


def test_gives_up_after_max_attempts():
    chat, _ = scripted("nope", "nope", "nope")
    r = call_structured([], Out, chat, purpose="p", max_attempts=3)
    assert r.value is None and r.attempts == 3 and len(r.errors) == 3
