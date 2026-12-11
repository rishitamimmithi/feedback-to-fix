"""Reliable structured output from an LLM: call -> extract JSON -> validate -> retry with the error.

Used by the decomposer, the classifier and later phases. Every call reports how many attempts
it needed, so runs can log the invalid-JSON rate (CLAUDE.md Phase 3 done criterion).
"""

import json
import re
from dataclasses import dataclass
from typing import Callable, Generic, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

# Groq JSON mode + low reasoning effort: valid JSON far more often, and gpt-oss spends fewer tokens thinking.
JSON_MODE = {"response_format": {"type": "json_object"}, "reasoning_effort": "low"}


class InvalidOutput(ValueError):
    """Output parsed, but broke a rule that pydantic alone can't express (e.g. wrong number of labels)."""


@dataclass
class StructuredResult(Generic[T]):
    value: T | None          # None if every attempt failed
    attempts: int
    errors: list[str]        # one message per failed attempt, prefixed with its kind (see error_kind)


def describe_error(exc: Exception) -> str:
    """'<kind>: <message>'. Kinds: unparseable (no valid JSON), schema (wrong fields/types),
    rule (valid JSON that breaks a check). The report counts them separately."""
    if isinstance(exc, ValidationError):
        # The first line of str(exc) is only "N validation errors for X"; the model needs the details.
        details = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:5])
        return f"schema: {details}"[:300]
    if isinstance(exc, json.JSONDecodeError) or (isinstance(exc, InvalidOutput) and str(exc) == "no JSON object found"):
        return f"unparseable: {str(exc).splitlines()[0]}"[:300]
    return f"rule: {str(exc).splitlines()[0]}"[:300]


def error_kind(message: str) -> str:
    """Classify an error message as unparseable, schema or rule ("unknown" for anything else)."""
    kind = message.split(":", 1)[0]
    return kind if kind in ("unparseable", "schema", "rule") else "unknown"


def is_json_mode_rejection(exc: Exception) -> bool:
    """Groq's JSON mode answers malformed model output with HTTP 400 (json_validate_failed), not with text."""
    return (isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 400
            and "json_validate_failed" in exc.response.text)


def extract_json(text: str) -> dict:
    """Take the first {...} object, ignoring code fences or <think> notes around it."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise InvalidOutput("no JSON object found")
    return json.loads(match.group(0))


def call_structured(
    messages: list[dict],
    schema: type[T],
    chat_fn: Callable[..., str],
    purpose: str,
    check: Callable[[T], None] | None = None,
    max_attempts: int = 3,
    **chat_kwargs,
) -> StructuredResult[T]:
    """Ask until the reply parses into `schema` and passes `check` (which raises InvalidOutput)."""
    errors: list[str] = []
    for attempt in range(1, max_attempts + 1):
        try:
            reply = chat_fn(messages, purpose=purpose, extra_body=JSON_MODE, **chat_kwargs)
        except httpx.HTTPStatusError as exc:
            if not is_json_mode_rejection(exc):
                raise
            errors.append("unparseable: JSON mode rejected the model's output (HTTP 400)")
            continue                      # no reply text to show the model; just ask again
        try:
            value = schema.model_validate(extract_json(reply))
            if check:
                check(value)
            return StructuredResult(value, attempt, errors)
        except (InvalidOutput, ValidationError, json.JSONDecodeError) as exc:
            msg = describe_error(exc)
            errors.append(msg)
            # Show the model its own reply and the exact problem: specific feedback fixes more than "try again".
            messages = messages + [
                {"role": "assistant", "content": reply},
                {"role": "user", "content": f"Your JSON was invalid: {msg}. Return ONLY the corrected JSON object."},
            ]
    return StructuredResult(None, max_attempts, errors)
