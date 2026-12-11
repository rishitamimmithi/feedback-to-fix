"""Generate SYNTHETIC feedback: an LLM plays a user persona and rates real RAG answers.

Used only to stress-test the pipeline (CLAUDE.md). Every item is labelled source="synthetic",
with the generator model, prompt version, persona and temperature.

Design choices (see RESEARCH.md / NOTES.md):
- Different model family (qwen) from the classifier (gpt-oss), to avoid self-preference bias.
- Persona style cards + "do not clean up the writing", because LLM users default to polished text.
- The generator never sees the taxonomy, so it can't write comments shaped like our labels.
"""

import json
import random
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Literal

import yaml
from pydantic import BaseModel, ValidationError

from app.feedback.schema import FeedbackItem

ROOT = Path(__file__).resolve().parents[2]
PROMPT_VERSION = "v1"
PROMPT_DIR = ROOT / "prompts" / PROMPT_VERSION
GENERATOR_MODEL = "qwen/qwen3.8-27b"
EXCERPT_CHARS = 400


class GeneratedFeedback(BaseModel):
    """What the generator must return. Anything else counts as invalid output."""
    rating: Literal[-1, 0, 1]
    comment: str = ""
    edited_answer: str | None = None


def load_personas() -> dict:
    """The feedback personas (how different users phrase complaints)."""
    return yaml.safe_load((PROMPT_DIR / "synthetic_personas.yaml").read_text(encoding="utf-8"))


def assign_personas(question_ids: list[str], personas: list[str], per_answer: int, seed: int) -> dict[str, list[str]]:
    """Pick `per_answer` different personas for each question, reproducibly (same seed -> same plan)."""
    rng = random.Random(seed)
    return {qid: rng.sample(personas, per_answer) for qid in question_ids}


def build_messages(answer_row: dict, persona_name: str, persona: dict) -> list[dict]:
    """Chat messages asking the LLM to write feedback in one persona's voice."""
    system = (PROMPT_DIR / "synthetic_feedback_system.txt").read_text(encoding="utf-8").strip()
    examples = "\n".join(f'- "{e}"' for e in persona["examples"])
    sources = "\n".join(f"- {c['id']} (docs version: {c['version']}, {c['kind']}): {c['text'][:EXCERPT_CHARS]}"
                        for c in answer_row["chunks"])
    user = (f"PERSONA ({persona_name}): {persona['description']}\n"
            f"How this person typically writes (style only, don't copy):\n{examples}\n\n"
            f"YOUR QUESTION: {answer_row['question']}\n\n"
            f"CHATBOT ANSWER:\n{answer_row['answer']}\n\n"
            f"SOURCES SHOWN:\n{sources}")
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def parse_output(text: str) -> GeneratedFeedback:
    """Accept the JSON even if the model wraps it in a code fence or adds <think> notes."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise ValueError("no JSON object in output")
    return GeneratedFeedback.model_validate(json.loads(match.group(0)))


def generate_one(messages: list[dict], chat_fn: Callable, temperature: float, max_attempts: int = 2):
    """Call the generator; on invalid output, retry once with a reminder. Returns (feedback|None, attempts)."""
    for attempt in range(1, max_attempts + 1):
        reply = chat_fn(messages, temperature=temperature, purpose="synthetic_feedback", model=GENERATOR_MODEL)
        try:
            return parse_output(reply), attempt
        except (ValueError, ValidationError):
            messages = messages + [{"role": "assistant", "content": reply},
                                   {"role": "user", "content": "That was not valid. Return ONLY the JSON object."}]
    return None, max_attempts


def to_item(n: int, answer_row: dict, persona_name: str, fb: GeneratedFeedback, temperature: float) -> FeedbackItem:
    """Wrap generated feedback as a FeedbackItem labelled source=synthetic."""
    return FeedbackItem(
        id=f"syn_{n:04d}", source="synthetic", question=answer_row["question"], answer=answer_row["answer"],
        chunk_ids=[c["id"] for c in answer_row["chunks"]], rag_version=answer_row["rag_version"],
        answer_model=answer_row["model"], rating=fb.rating,
        comment=fb.comment.strip() or None,
        edited_answer=(fb.edited_answer or "").strip() or None,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        question_id=answer_row["question_id"], generator_model=GENERATOR_MODEL,
        generator_prompt=PROMPT_VERSION, persona=persona_name, temperature=temperature,
    )


def answer_row_from_rag(question: dict, rag_result: dict) -> dict:
    """What we cache per question: the real RAG answer plus short source excerpts."""
    return {
        "question_id": question["id"], "question": question["question"], "answer": rag_result["answer"],
        "rag_version": rag_result["rag_version"], "model": rag_result["model"],
        "chunks": [{"id": c.id, "version": c.metadata["version"], "kind": c.metadata["kind"],
                    "text": c.text[:EXCERPT_CHARS]} for c in rag_result["chunks"]],
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
