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


def split_report(items: list) -> dict:
    """Assignment question -> side for a list of FeedbackItems, with counts. Raises if any question leaks."""
    rows = [{"question": i.question, "id": i.id} for i in items]
    split = split_by_question(rows)
    leaked = questions_on_both_sides(split)
    if leaked:
        raise AssertionError(f"questions on both sides: {sorted(leaked)}")
    assignment = {normalize(r["question"]): side for side, rs in split.items() for r in rs}
    return {"held_out_fraction": HELD_OUT_FRACTION, "method": "sha256 of normalised question text",
            "counts": {side: {"questions": len({normalize(r["question"]) for r in rs}), "items": len(rs)}
                       for side, rs in split.items()},
            "assignment": dict(sorted(assignment.items())),
            "items": {side: sorted(r["id"] for r in rs) for side, rs in split.items()}}


def main() -> None:
    import argparse
    import json
    from pathlib import Path

    from app.feedback.load import load_human, load_synthetic

    ap = argparse.ArgumentParser(description="Write the question-level dev / held-out split.")
    ap.add_argument("--source", choices=["human", "synthetic"], required=True)
    args = ap.parse_args()
    items = load_human() if args.source == "human" else load_synthetic()
    report = split_report(items)
    report["source"] = args.source
    out = Path(__file__).resolve().parents[1] / "data" / "gold" / f"split_{args.source}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report["counts"]), "->", out)


if __name__ == "__main__":
    main()
