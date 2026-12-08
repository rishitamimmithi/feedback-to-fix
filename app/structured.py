"""Reliable structured output from an LLM: call -> extract JSON -> validate -> retry with the error.

Used by the decomposer, the classifier and later phases. Every call reports how many attempts
it needed, so runs can log the invalid-JSON rate (CLAUDE.md Phase 3 done criterion).
"""

import json
import re
from dataclasses import dataclass
from typing import Callable, Generic, TypeVar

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
    errors: list[str]        # one message per failed attempt, for the run report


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
        reply = chat_fn(messages, purpose=purpose, extra_body=JSON_MODE, **chat_kwargs)
        try:
            value = schema.model_validate(extract_json(reply))
            if check:
                check(value)
            return StructuredResult(value, attempt, errors)
        except (InvalidOutput, ValidationError, json.JSONDecodeError) as exc:
            msg = str(exc).splitlines()[0][:300]
            errors.append(msg)
            # Show the model its own reply and the exact problem: specific feedback fixes more than "try again".
            messages = messages + [
                {"role": "assistant", "content": reply},
                {"role": "user", "content": f"Your JSON was invalid: {msg}. Return ONLY the corrected JSON object."},
            ]
    return StructuredResult(None, max_attempts, errors)
