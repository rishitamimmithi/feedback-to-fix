"""Step D: split one feedback item into atomic units (one problem / praise / remark each)."""

from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, Field

from app.feedback.schema import FeedbackItem
from app.structured import StructuredResult, call_structured

PROMPT_VERSION = "v2"  # v1 over-split thanks/background and echoed corrected answers (pilot, 2026-12-08)
PROMPT = Path(__file__).resolve().parents[1] / "prompts" / PROMPT_VERSION / "decompose_system.txt"
ANSWER_CHARS = 1200  # enough context to compare with a corrected answer, small enough for the free-plan TPM


class Unit(BaseModel):
    text: str = Field(min_length=3, max_length=500)
    polarity: Literal["problem", "praise", "neutral"]


class Decomposition(BaseModel):
    units: list[Unit] = Field(max_length=10)


def has_content(item: FeedbackItem) -> bool:
    """A bare rating has nothing to decompose; skip the LLM call."""
    return bool((item.comment or "").strip() or (item.edited_answer or "").strip())


def build_messages(item: FeedbackItem) -> list[dict]:
    edited = (item.edited_answer or "").strip()
    user = (f"QUESTION: {item.question}\n\n"
            f"CHATBOT ANSWER (may be cut):\n{item.answer[:ANSWER_CHARS]}\n\n"
            f"USER RATING: {item.rating} (1 helpful, 0 so-so, -1 not helpful)\n"
            f"USER COMMENT: {(item.comment or '').strip() or '(none)'}\n\n"
            f"USER'S CORRECTED ANSWER (may be cut): {edited[:ANSWER_CHARS] if edited else '(none)'}")
    return [{"role": "system", "content": PROMPT.read_text(encoding="utf-8").strip()},
            {"role": "user", "content": user}]


def decompose(item: FeedbackItem, chat_fn: Callable) -> StructuredResult[Decomposition]:
    if not has_content(item):
        return StructuredResult(Decomposition(units=[]), 0, [])
    return call_structured(build_messages(item), Decomposition, chat_fn, purpose="decompose")
