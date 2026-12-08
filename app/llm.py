"""One tiny client for Groq chat completions, using plain httpx.

Why httpx and not the `groq` SDK: Groq speaks the OpenAI-compatible HTTP API,
httpx is already in our allowed stack, and seeing the raw request is easier to
explain (and to mock in tests) than an SDK.
"""

import httpx

from app.config import GROQ_BASE_URL, Settings, get_settings


def build_request_body(messages: list[dict], model: str, temperature: float) -> dict:
    """The JSON body Groq expects. Kept separate so tests can check it without the network."""
    return {"model": model, "messages": messages, "temperature": temperature}


def parse_answer(response_json: dict) -> str:
    """Pull the assistant's text out of an OpenAI-style response."""
    return response_json["choices"][0]["message"]["content"]


def chat(
    messages: list[dict],
    temperature: float = 0.0,
    settings: Settings | None = None,
    client: httpx.Client | None = None,
) -> str:
    """Send chat messages to Groq and return the reply text.

    temperature=0 by default so answers are as repeatable as the API allows
    (we want experiments to be re-runnable).
    `client` can be injected so tests never hit the real API.
    """
    settings = settings or get_settings()
    body = build_request_body(messages, settings.llm_model, temperature)
    headers = {"Authorization": f"Bearer {settings.groq_api_key}"}
    own_client = client is None
    client = client or httpx.Client(timeout=60)
    try:
        response = client.post(f"{GROQ_BASE_URL}/chat/completions", json=body, headers=headers)
        response.raise_for_status()
        return parse_answer(response.json())
    finally:
        if own_client:
            client.close()
