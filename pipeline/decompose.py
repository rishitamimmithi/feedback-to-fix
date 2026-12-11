"""Step D: split one feedback item into atomic units (one problem / praise / remark each)."""

from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, Field

from app.feedback.schema import FeedbackItem
from app.structured import StructuredResult, call_structured

PROMPT_DIR = Path(__file__).resolve().parents[1] / "prompts"
# v1 over-split thanks/background and echoed corrected answers (pilot, 2026-12-08).
# v2 fixed that but its examples echo two synthetic items, so human feedback uses v3 (clean examples,
# approved by Rishita 2026-12-11). The synthetic run stays on v2: it was frozen at 69/140 with v2,
# and mixing versions in one file would make its report meaningless.
PROMPT_VERSIONS = {"human": "v3", "synthetic": "v2"}


def prompt_version(source: str) -> str:
    """Prompt version for a data source: human feedback uses v3, synthetic v2."""
    return PROMPT_VERSIONS[source]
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
    """Chat messages asking the LLM to split one feedback item into atomic units."""
    edited = (item.edited_answer or "").strip()
    user = (f"QUESTION: {item.question}\n\n"
            f"CHATBOT ANSWER (may be cut):\n{item.answer[:ANSWER_CHARS]}\n\n"
            f"USER RATING: {item.rating} (1 helpful, 0 so-so, -1 not helpful)\n"
            f"USER COMMENT: {(item.comment or '').strip() or '(none)'}\n\n"
            f"USER'S CORRECTED ANSWER (may be cut): {edited[:ANSWER_CHARS] if edited else '(none)'}")
    prompt = PROMPT_DIR / prompt_version(item.source) / "decompose_system.txt"
    return [{"role": "system", "content": prompt.read_text(encoding="utf-8").strip()},
            {"role": "user", "content": user}]


def decompose(item: FeedbackItem, chat_fn: Callable) -> StructuredResult[Decomposition]:
    """Split one feedback item into atomic units, validated and retried."""
    if not has_content(item):
        return StructuredResult(Decomposition(units=[]), 0, [])
    return call_structured(build_messages(item), Decomposition, chat_fn, purpose="decompose")
