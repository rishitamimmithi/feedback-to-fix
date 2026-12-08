"""One tiny client for Groq chat completions, using plain httpx.

Why httpx and not the `groq` SDK: Groq speaks the OpenAI-compatible HTTP API,
httpx is already in our allowed stack, and seeing the raw request is easier to
explain (and to mock in tests) than an SDK.

Every call is logged (metadata only, never the key or the prompt) to
results/llm_calls.jsonl, so any number we report can be traced to real calls.
"""

import json
import os
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

from app.config import GROQ_BASE_URL, Settings, get_settings
from app.ratelimit import DailyBudgetExhausted, RateLimiter, default_limiter, estimate_tokens

LOG_PATH = Path(__file__).resolve().parents[1] / "results" / "llm_calls.jsonl"
MAX_429_RETRIES = 3
# A 429 asking us to wait longer than this is a daily limit, not a per-minute one: stop the run
# (resumable) instead of sleeping for hours. Seen 2026-12-08: retry-after of 4-7 min per call after ~318k tokens/24h.
MAX_RETRY_WAIT_S = 120.0


def max_retry_wait() -> float:
    """LLM_MAX_RETRY_WAIT (seconds) overrides the default for small runs that may as well wait for
    Groq's token bucket to refill (~2.3 tokens/s on the free plan) instead of stopping."""
    return float(os.getenv("LLM_MAX_RETRY_WAIT", MAX_RETRY_WAIT_S))

_limiters: dict[str, RateLimiter] = {}



class RateLimitTooLong(DailyBudgetExhausted):
    """Groq's retry-after is too long to wait out: the run should stop and be resumed later."""


def parse_retry_after(value: str | None, default: float = 10.0) -> float:
    """Seconds to wait. retry-after is either a number of seconds or an HTTP date."""
    if not value:
        return default
    try:
        return float(value)
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
        return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError):
        return default


def limit_message(response) -> str:
    """Groq's reason for a 429 (which limit was hit), without account ids."""
    try:
        err = response.json().get("error", "")
        msg = err.get("message", "") if isinstance(err, dict) else str(err)  # Groq sends an object; be lenient
    except (ValueError, AttributeError):
        msg = response.text
    return re.sub(r"org_[A-Za-z0-9]+", "org_<redacted>", msg)[:200]

def get_limiter(model: str) -> RateLimiter:
    """One limiter per model per process: Groq counts free-plan limits separately for each model."""
    if model not in _limiters:
        _limiters[model] = default_limiter()
    return _limiters[model]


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
    model: str | None = None,
    extra_body: dict | None = None,
    settings: Settings | None = None,
    client: httpx.Client | None = None,
    log_path: Path | None = LOG_PATH,
    limiter: RateLimiter | None = None,
) -> str:
    """Send chat messages to Groq and return the reply text.

    temperature=0 by default so answers are as repeatable as the API allows.
    `purpose` says which part of the system made the call (e.g. "rag_answer").
    `model` overrides LLM_MODEL from .env (e.g. the synthetic generator uses a different model).
    `extra_body` adds request fields, e.g. {"response_format": {"type": "json_object"}, "reasoning_effort": "low"}.
    `client`, `log_path` and `limiter` can be injected so tests never hit the real API,
    the real log file, or real waiting.
    Calls wait for room under the free-plan limits; a 429 is retried after `retry-after` seconds.
    """
    settings = settings or get_settings()
    model = model or settings.llm_model
    limiter = limiter or get_limiter(model)
    body = {**build_request_body(messages, model, temperature), **(extra_body or {})}
    headers = {"Authorization": f"Bearer {settings.groq_api_key}"}
    record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "purpose": purpose, "model": model, "temperature": temperature}
    own_client = client is None
    client = client or httpx.Client(timeout=60)
    start = time.perf_counter()
    try:
        record["waited_s"] = round(limiter.wait_for_slot(estimate_tokens(messages)), 1)
        for attempt in range(MAX_429_RETRIES + 1):
            response = client.post(f"{GROQ_BASE_URL}/chat/completions", json=body, headers=headers)
            if response.status_code != 429 or attempt == MAX_429_RETRIES:
                break
            pause = parse_retry_after(response.headers.get("retry-after"))
            record["retries_429"] = attempt + 1
            record["retry_after_s"] = pause
            record["limit_message"] = limit_message(response)
            if pause > max_retry_wait():
                raise RateLimitTooLong(f"Groq asked to wait {pause:.0f}s: {record['limit_message']}")
            limiter.sleep(pause)
        record["http_status"] = response.status_code
        if response.status_code == 429:   # still limited after every retry: resumable, not a crash
            raise RateLimitTooLong(f"still rate limited after {MAX_429_RETRIES} retries: {limit_message(response)}")
        response.raise_for_status()
        data = response.json()
        usage = data.get("usage", {})
        remaining = response.headers.get("x-ratelimit-remaining-requests")
        limiter.record(usage.get("total_tokens") or estimate_tokens(messages),
                       int(remaining) if remaining and remaining.isdigit() else None)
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
