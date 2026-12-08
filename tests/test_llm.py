import json

import httpx

from app.config import Settings
from app.llm import build_request_body, chat
from app.ratelimit import RateLimiter

FAKE_SETTINGS = Settings(groq_api_key="test-key", llm_model="m", embed_model="e", database_url="sqlite://")


def no_limits():
    return RateLimiter(rpm=10**6, tpm=10**9, sleep=lambda s: None)


def test_build_request_body():
    msgs = [{"role": "user", "content": "hi"}]
    assert build_request_body(msgs, "m", 0.0) == {"model": "m", "messages": msgs, "temperature": 0.0}


def test_chat_sends_key_and_parses_reply(tmp_path):
    seen = {}

    def fake_groq(request: httpx.Request) -> httpx.Response:
        # Record what we were sent, reply like Groq would. No network involved.
        seen["auth"] = request.headers["Authorization"]
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "model": "m", "system_fingerprint": "fp_test",
            "usage": {"prompt_tokens": 3, "completion_tokens": 1},
            "choices": [{"message": {"content": "hello"}}],
        })

    client = httpx.Client(transport=httpx.MockTransport(fake_groq))
    log = tmp_path / "calls.jsonl"
    reply = chat([{"role": "user", "content": "hi"}], purpose="test", settings=FAKE_SETTINGS, client=client, log_path=log, limiter=no_limits())

    assert reply == "hello"
    assert seen["auth"] == "Bearer test-key"
    assert seen["url"].endswith("/openai/v1/chat/completions")
    assert seen["body"]["model"] == "m"

    # One metadata line was logged, without the key or the prompt text.
    record = json.loads(log.read_text())
    assert record["purpose"] == "test" and record["system_fingerprint"] == "fp_test"
    assert record["prompt_tokens"] == 3 and record["http_status"] == 200
    assert "test-key" not in log.read_text() and "messages" not in record


def test_failed_call_is_logged_and_raised(tmp_path):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404, json={"error": "x"})))
    log = tmp_path / "calls.jsonl"
    try:
        chat([{"role": "user", "content": "hi"}], settings=FAKE_SETTINGS, client=client, log_path=log, limiter=no_limits())
        raise AssertionError("expected an HTTP error")
    except httpx.HTTPStatusError:
        pass
    record = json.loads(log.read_text())
    assert record["http_status"] == 404 and record["error"] == "HTTPStatusError"


def test_model_override_is_sent_and_logged(tmp_path):
    seen = {}

    def groq(request):
        seen["model"] = json.loads(request.content)["model"]
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    log = tmp_path / "l.jsonl"
    chat([{"role": "user", "content": "hi"}], model="other/model", settings=FAKE_SETTINGS, log_path=log,
         limiter=no_limits(), client=httpx.Client(transport=httpx.MockTransport(groq)))
    assert seen["model"] == "other/model"
    assert json.loads(log.read_text())["model"] == "other/model"


def test_each_model_gets_its_own_limiter():
    from app.llm import get_limiter
    assert get_limiter("a/model") is get_limiter("a/model")
    assert get_limiter("a/model") is not get_limiter("b/model")
