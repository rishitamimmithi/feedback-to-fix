"""Phase 4: dev / held-out split, grouped by question (Rishita, 2026-12-09).

All feedback (and all units) about one question go to the same side. A random split per item or per
unit would put near-identical feedback on the same answer into both sides: leakage that inflates the
held-out score (independent review, finding 11).

The side is chosen by a hash of the normalised question text, so it is deterministic, independent of
file order, and new feedback on a question already seen always lands on the same side.
"""

import hashlib

from app.textnorm import normalize

HELD_OUT_FRACTION = 0.4   # ~40% of questions held out; decided before any gold label exists


def side_of(question: str, held_out_fraction: float = HELD_OUT_FRACTION) -> str:
    digest = hashlib.sha256(normalize(question).encode("utf-8")).hexdigest()
    return "heldout" if int(digest[:12], 16) / 16**12 < held_out_fraction else "dev"


def split_by_question(rows: list[dict], held_out_fraction: float = HELD_OUT_FRACTION) -> dict[str, list[dict]]:
    """rows need a "question" field (feedback items or units joined with their item)."""
    out: dict[str, list[dict]] = {"dev": [], "heldout": []}
    for r in rows:
        out[side_of(r["question"], held_out_fraction)].append(r)
    return out


def questions_on_both_sides(split: dict[str, list[dict]]) -> set[str]:
    """Should always be empty; checked in tests and before any evaluation."""
    dev = {normalize(r["question"]) for r in split["dev"]}
    return dev & {normalize(r["question"]) for r in split["heldout"]}
