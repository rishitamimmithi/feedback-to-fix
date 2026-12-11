"""Step E: give every atomic unit one taxonomy label, in two prompt setups (zero-shot, few-shot)."""

from pathlib import Path
from typing import Callable, Literal

import yaml
from pydantic import BaseModel

from app.structured import InvalidOutput, StructuredResult, call_structured
from app.taxonomy import label_ids, render_for_prompt

PROMPT_VERSION = "v1"
PROMPT_DIR = Path(__file__).resolve().parents[1] / "prompts" / PROMPT_VERSION
SETUPS = ("zero_shot", "few_shot")
ANSWER_CHARS = 600


class UnitLabel(BaseModel):
    unit: int
    label: str
    confidence: Literal["high", "medium", "low"]


class Labels(BaseModel):
    labels: list[UnitLabel]


def system_prompt(tax: dict, setup: str) -> str:
    """Classifier prompt with the taxonomy filled in (and examples for few-shot)."""
    text = (PROMPT_DIR / "classify_system.txt").read_text(encoding="utf-8").strip()
    text = text.replace("{taxonomy}", render_for_prompt(tax))
    if setup == "few_shot":
        examples = yaml.safe_load((PROMPT_DIR / "classify_examples.yaml").read_text(encoding="utf-8"))
        text += "\n\nExamples (unit -> label):\n" + "\n".join(f'- "{e["unit"]}" -> {e["label"]}' for e in examples)
    return text


def build_messages(question: str, answer: str, units: list[dict], tax: dict, setup: str) -> list[dict]:
    """Numbered units plus question and answer, for the classifier."""
    numbered = "\n".join(f"{i}. [{u['polarity']}] {u['text']}" for i, u in enumerate(units, 1))
    user = (f"QUESTION: {question}\n\nCHATBOT ANSWER (cut): {answer[:ANSWER_CHARS]}\n\n"
            f"UNITS TO LABEL:\n{numbered}")
    return [{"role": "system", "content": system_prompt(tax, setup)}, {"role": "user", "content": user}]


def make_check(n_units: int, allowed: list[str]) -> Callable[[Labels], None]:
    """Exactly one label per unit (1..n, in order) and only taxonomy ids."""
    def check(out: Labels) -> None:
        if [l.unit for l in out.labels] != list(range(1, n_units + 1)):
            raise InvalidOutput(f"expected labels for units 1..{n_units} in order, got {[l.unit for l in out.labels]}")
        unknown = [l.label for l in out.labels if l.label not in allowed]
        if unknown:
            raise InvalidOutput(f"unknown label(s) {unknown}; use only: {', '.join(allowed)}")
    return check


def classify(question: str, answer: str, units: list[dict], tax: dict, setup: str,
             chat_fn: Callable) -> StructuredResult[Labels]:
    """Label each unit of one feedback item, validated and retried."""
    if not units:
        return StructuredResult(Labels(labels=[]), 0, [])
    return call_structured(build_messages(question, answer, units, tax, setup), Labels, chat_fn,
                           purpose=f"classify_{setup}", check=make_check(len(units), label_ids(tax)))


def is_low_confidence(zero_shot: dict, few_shot: dict) -> bool:
    """Consistency-based (Xiong et al. 2024): the setups disagree, or either one says 'low'.
    Verbalised confidence alone is overconfident, so disagreement is the stronger signal."""
    return (zero_shot["label"] != few_shot["label"]
            or "low" in (zero_shot["confidence"], few_shot["confidence"]))
