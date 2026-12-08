"""One tiny client for Groq chat completions, using plain httpx.

Why httpx and not the `groq` SDK: Groq speaks the OpenAI-compatible HTTP API,
httpx is already in our allowed stack, and seeing the raw request is easier to
explain (and to mock in tests) than an SDK.

Every call is logged (metadata only, never the key or the prompt) to
results/llm_calls.jsonl, so any number we report can be traced to real calls.
"""

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.config import GROQ_BASE_URL, Settings, get_settings

LOG_PATH = Path(__file__).resolve().parents[1] / "results" / "llm_calls.jsonl"


def build_request_body(messages: list[dict], model: str, temperature: float) -> dict:
    """The JSON body Groq expects. Kept separate so tests can check it without the network."""
    return {"model": model, "messages": messages, "temperature": temperature}


def parse_answer(response_json: dict) -> str:
    """Pull the assistant's text out of an OpenAI-style response."""
    return response_json["choices"][0]["message"]["content"]


def log_call(log_path: Path | None, record: dict) -> None:
    """Append one JSON line describing a call. log_path=None turns logging off."""
    if log_path is None:
        return
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def chat(
    messages: list[dict],
    temperature: float = 0.0,
    purpose: str = "unspecified",
    settings: Settings | None = None,
    client: httpx.Client | None = None,
    log_path: Path | None = LOG_PATH,
) -> str:
    """Send chat messages to Groq and return the reply text.

    temperature=0 by default so answers are as repeatable as the API allows.
    `purpose` says which part of the system made the call (e.g. "rag_answer").
    `client` and `log_path` can be injected so tests never hit the real API or log file.
    """
    settings = settings or get_settings()
    body = build_request_body(messages, settings.llm_model, temperature)
    headers = {"Authorization": f"Bearer {settings.groq_api_key}"}
    record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "purpose": purpose, "model": settings.llm_model, "temperature": temperature}
    own_client = client is None
    client = client or httpx.Client(timeout=60)
    start = time.perf_counter()
    try:
        response = client.post(f"{GROQ_BASE_URL}/chat/completions", json=body, headers=headers)
        record["http_status"] = response.status_code
        response.raise_for_status()
        data = response.json()
        usage = data.get("usage", {})
        record.update(model_reported=data.get("model"), system_fingerprint=data.get("system_fingerprint"),
                      prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"))
        return parse_answer(data)
    except Exception as exc:
        record["error"] = type(exc).__name__
        raise
    finally:
        record["latency_ms"] = round((time.perf_counter() - start) * 1000)
        log_call(log_path, record)
        if own_client:
            client.close()
