import json

import httpx

from app.config import Settings
from app.llm import build_request_body, chat

FAKE_SETTINGS = Settings(groq_api_key="test-key", llm_model="m", embed_model="e", database_url="sqlite://")


def test_build_request_body():
    msgs = [{"role": "user", "content": "hi"}]
    assert build_request_body(msgs, "m", 0.0) == {"model": "m", "messages": msgs, "temperature": 0.0}


def test_chat_sends_key_and_parses_reply():
    seen = {}

    def fake_groq(request: httpx.Request) -> httpx.Response:
        # Record what we were sent, reply like Groq would. No network involved.
        seen["auth"] = request.headers["Authorization"]
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "hello"}}]})

    client = httpx.Client(transport=httpx.MockTransport(fake_groq))
    reply = chat([{"role": "user", "content": "hi"}], settings=FAKE_SETTINGS, client=client)

    assert reply == "hello"
    assert seen["auth"] == "Bearer test-key"
    assert seen["url"].endswith("/openai/v1/chat/completions")
    assert seen["body"]["model"] == "m"
