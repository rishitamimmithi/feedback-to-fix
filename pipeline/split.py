"""Phase 4: dev / held-out split, grouped by question (Rishita, 2026-12-09).

All feedback (and all units) about one question go to the same side. A random split per item or per
unit would put near-identical feedback on the same answer into both sides: leakage that inflates the
held-out score (independent review, finding 11).

"The same question" must survive how people type. Raters can edit a suggested question or type their
own, so "How do I compile a pipeline?" and "how do i compile a pipeline" must be ONE question.
Hashing raw text didn't do that (review 2, finding 1: 30 of 70 suggested questions changed side when
only the trailing "?" was dropped). So:

1. canonical(question) = sorted set of content words (punctuation, case, word order and filler words
   ignored). Hashing the canonical form picks the side.
2. Questions whose content words overlap a lot (Jaccard >= 0.7, the same threshold as
   tests/test_questions.py) are grouped, and a whole group takes one side.
3. The split is FROZEN before labelling (data/gold/split_<source>.json). Re-running the split only adds
   new questions: a new question joins the side of a frozen near-duplicate, otherwise it is hashed.
   Frozen sides never move, so labels and evaluation always agree.
"""

import hashlib
import json
import re
from pathlib import Path

from app.textnorm import normalize

HELD_OUT_FRACTION = 0.4   # ~40% of questions held out; decided before any gold label exists
NEAR_DUPLICATE = 0.7      # word-overlap threshold for "the same question"; fixed before seeing human data
ROOT = Path(__file__).resolve().parents[1]
STOPWORDS = frozenset("""a an the i you we my me to of in on for with from by at as is are was be do does did
how what which why when where can could should would will it its this that there these those or and
if into use using way get
please so hi hey hello thanks thank just ok okay""".split())   # politeness/filler that raters add


def content_words(question: str) -> frozenset[str]:
    """The question's words without stopwords, used to match near-duplicate questions."""
    words = re.findall(r"[a-z0-9]+", normalize(question))
    content = frozenset(w for w in words if w not in STOPWORDS)
    return content or frozenset(words)


def canonical(question: str) -> str:
    """A question's identity for the split: its sorted content words."""
    return " ".join(sorted(content_words(question)))


def jaccard(a: frozenset, b: frozenset) -> float:
    """Word-set overlap between two questions, 0 to 1."""
    return len(a & b) / len(a | b) if a | b else 1.0


def hash_side(key: str, held_out_fraction: float = HELD_OUT_FRACTION) -> str:
    """Deterministic dev / heldout side from a hash of the key."""
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return "heldout" if int(digest[:12], 16) / 16**12 < held_out_fraction else "dev"


def side_of(question: str, held_out_fraction: float = HELD_OUT_FRACTION) -> str:
    """Side of a single question on its own (no grouping). The split uses assign_sides."""
    return hash_side(canonical(question), held_out_fraction)


def near_duplicate_groups(keys: list[str], threshold: float = NEAR_DUPLICATE) -> list[list[str]]:
    """Union-find over canonical keys: keys with Jaccard >= threshold end up in one group."""
    keys = sorted(set(keys))
    parent = {k: k for k in keys}

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    words = {k: frozenset(k.split()) for k in keys}
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if jaccard(words[a], words[b]) >= threshold:
                parent[find(a)] = find(b)
    groups: dict[str, list[str]] = {}
    for k in keys:
        groups.setdefault(find(k), []).append(k)
    return [sorted(g) for g in groups.values()]


def assign_sides(questions: list[str], frozen: dict[str, str] | None = None,
                 held_out_fraction: float = HELD_OUT_FRACTION) -> dict[str, str]:
    """canonical key -> side for every question (and every frozen key). Frozen sides never change."""
    frozen = dict(frozen or {})
    keys = {canonical(q) for q in questions} | set(frozen)
    out: dict[str, str] = {}
    for group in near_duplicate_groups(list(keys)):
        fixed = {frozen[k] for k in group if k in frozen}
        if len(fixed) > 1:
            raise AssertionError(f"frozen split has near-duplicate questions on both sides: {group}")
        side = fixed.pop() if fixed else hash_side(group[0], held_out_fraction)
        out.update({k: side for k in group})
    return out


def split_by_question(rows: list[dict], assignment: dict[str, str] | None = None) -> dict[str, list[dict]]:
    """rows need a "question" field. assignment: canonical -> side (default: computed from these rows)."""
    if assignment is None:
        assignment = assign_sides([r["question"] for r in rows])
    out: dict[str, list[dict]] = {"dev": [], "heldout": []}
    for r in rows:
        out[side_for(r["question"], assignment)].append(r)
    return out


def side_for(question: str, assignment: dict[str, str]) -> str:
    """The side a question was assigned to; raises if it isn't in the split."""
    key = canonical(question)
    if key not in assignment:
        raise KeyError(f"question not in the split: {question!r}. Run `python -m pipeline.split` first.")
    return assignment[key]


def questions_on_both_sides(split: dict[str, list[dict]]) -> set[str]:
    """Same canonical question on both sides. Should always be empty."""
    dev = {canonical(r["question"]) for r in split["dev"]}
    return dev & {canonical(r["question"]) for r in split["heldout"]}


def near_duplicates_across_sides(split: dict[str, list[dict]], threshold: float = NEAR_DUPLICATE) -> list[tuple]:
    """(jaccard, dev question, held-out question) for every cross-side pair at or above threshold."""
    dev = {canonical(r["question"]): r["question"] for r in split["dev"]}
    held = {canonical(r["question"]): r["question"] for r in split["heldout"]}
    pairs = []
    for a, qa in dev.items():
        for b, qb in held.items():
            j = jaccard(frozenset(a.split()), frozenset(b.split()))
            if j >= threshold:
                pairs.append((round(j, 3), qa, qb))
    return sorted(pairs, reverse=True)


def split_path(source: str) -> Path:
    """Where the frozen split of a source is stored."""
    return ROOT / "data" / "gold" / f"split_{source}.json"


def load_assignment(source: str) -> dict[str, str] | None:
    """The saved split, or None if it hasn't been made."""
    p = split_path(source)
    return json.loads(p.read_text(encoding="utf-8"))["assignment"] if p.exists() else None


def split_report(items: list, frozen: dict[str, str] | None = None) -> dict:
    """Assignment canonical question -> side for FeedbackItems, with counts. Raises on any leak."""
    rows = [{"question": i.question, "id": i.id} for i in items]
    assignment = assign_sides([r["question"] for r in rows], frozen)
    split = split_by_question(rows, assignment)
    leaked = questions_on_both_sides(split)
    near = near_duplicates_across_sides(split)
    if leaked or near:
        raise AssertionError(f"questions on both sides: {sorted(leaked)} {near}")
    return {"held_out_fraction": HELD_OUT_FRACTION, "near_duplicate_threshold": NEAR_DUPLICATE,
            "method": "sha256 of sorted content words; near-duplicate groups share a side; frozen sides kept",
            "counts": {side: {"questions": len({canonical(r["question"]) for r in rs}), "items": len(rs)}
                       for side, rs in split.items()},
            "groups_merged": sum(len(g) > 1 for g in near_duplicate_groups(list(assignment))),
            "assignment": dict(sorted(assignment.items())),
            "items": {side: sorted(r["id"] for r in rs) for side, rs in split.items()}}


def main() -> None:
    import argparse

    from app.feedback.load import load_human, load_synthetic

    ap = argparse.ArgumentParser(description="Write (or extend) the frozen question-level dev / held-out split.")
    ap.add_argument("--source", choices=["human", "synthetic"], required=True)
    args = ap.parse_args()
    items = load_human() if args.source == "human" else load_synthetic()
    out = split_path(args.source)
    frozen = load_assignment(args.source)
    report = split_report(items, frozen)
    report["source"] = args.source
    report["extended_from_frozen"] = frozen is not None
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report["counts"]), f"({report['groups_merged']} near-duplicate groups merged) ->", out)


if __name__ == "__main__":
    main()
