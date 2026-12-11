"""Normalise text before any deterministic string check on LLM output.

Lesson from Phase 2: the model writes "couldn’t" (U+2019); a check for "couldn't" missed all 11 refusals.
"""

import re
import unicodedata

_PUNCT = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                        "‑": "-", " ": " "})
REFUSAL_PHRASES = ("could not find", "couldn't find", "not in the documentation", "does not contain",
                   "doesn't contain", "no information", "not covered", "cannot find", "can't find")


def normalize(text: str) -> str:
    """Lowercase, unify unicode punctuation and collapse whitespace."""
    text = unicodedata.normalize("NFKC", text).translate(_PUNCT).lower()
    return re.sub(r"\s+", " ", text).strip()


def contains(haystack: str, needle: str) -> bool:
    """Case- and punctuation-insensitive substring test."""
    return normalize(needle) in normalize(haystack)


def is_refusal(answer: str) -> bool:
    """True if the answer says the docs don't cover the question."""
    return any(p in normalize(answer) for p in REFUSAL_PHRASES)


def has_code_block(answer: str) -> bool:
    """True if the answer contains a fenced code block."""
    return "```" in answer
