"""Phase 4: gold labels (Rishita's hand labels) and the queue of units to label.

Gold rows are appended to data/gold/labels_<source>.jsonl (gitignored). Append-only means a crash
loses at most the row being typed, and resuming is just "skip what is already there".
Later rows win, so relabelling or undoing is another appended row (label None = cleared).

Row types:
  {"type": "unit", "unit_id", "feedback_id", "question", "side", "label", "valid", ...}
      valid=False: not a real atomic unit (not in the feedback, or several points merged)
  {"type": "item", "feedback_id", "question", "side", "missed": [{"text", "label"}], ...}
      written when every unit of the item is done: the points the decomposer missed

Blinding: the queue carries no LLM label, polarity or confidence, so the labeller can't be anchored
by the model's answer (that would inflate agreement).
"""

import json
from pathlib import Path

from app.data_guard import check_not_quarantined
from pipeline.split import assign_sides, side_for

ROOT = Path(__file__).resolve().parents[1]
GOLD_DIR = ROOT / "data" / "gold"


def gold_path(source: str) -> Path:
    # "synthetic" in the path for synthetic gold, so purge_synthetic.py finds it
    """Gold label file for a source ('synthetic' appears in the path so purge finds it)."""
    return GOLD_DIR / f"labels_{source}.jsonl"


def load_gold(path: Path) -> tuple[dict[str, dict], dict[str, dict]]:
    """Returns (units by unit_id, items by feedback_id); the last row for an id wins."""
    check_not_quarantined(str(path))
    units: dict[str, dict] = {}
    items: dict[str, dict] = {}
    if not Path(path).exists():
        return units, items
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row["type"] == "unit":
            units[row["unit_id"]] = row
        elif row["type"] == "item":
            items[row["feedback_id"]] = row
    # a cleared unit (undo) counts as not labelled
    units = {k: v for k, v in units.items() if v.get("label") is not None or v.get("valid") is False}
    return units, items


def append_row(path: Path, row: dict) -> None:
    """Append one label row (written immediately so nothing is lost)."""
    check_not_quarantined(str(path))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def build_queue(records: list[dict], items_by_id: dict, assignment: dict[str, str] | None = None) -> list[dict]:
    """One entry per feedback item, dev questions first, then held-out.

    assignment: the frozen split (canonical question -> side); None = computed from these items (tests).
    Items with a comment but NO units (decomposition failed or returned nothing) are queued too, with
    no units: the labeller is only asked what was missed, so decomposition recall counts them.
    Dev first so that a partly finished labelling session already gives a usable dev set.
    No LLM label, polarity or confidence is copied into the queue (blinding).
    """
    if assignment is None:
        assignment = assign_sides([items_by_id[r["feedback_id"]].question for r in records])
    queue = []
    for rec in records:
        item = items_by_id[rec["feedback_id"]]
        if not rec.get("units") and not (item.comment or item.edited_answer):
            continue    # bare rating: nothing to decompose, nothing to miss
        queue.append({
            "feedback_id": rec["feedback_id"],
            "source": item.source,
            "question": item.question,
            "side": side_for(item.question, assignment),
            "decomposition_failed": rec.get("units") is None,
            "rating": item.rating,
            "comment": item.comment,
            "edited_answer": item.edited_answer,
            "answer": item.answer,
            "units": [{"unit_id": u["unit_id"], "text": u["text"]} for u in (rec.get("units") or [])],
        })
    return sorted(queue, key=lambda q: (q["side"] != "dev", q["feedback_id"]))


def item_done(entry: dict, gold_units: dict, gold_items: dict) -> bool:
    """Finished = every unit labelled AND the missed-points row was written for exactly these units."""
    row = gold_items.get(entry["feedback_id"])
    ids = sorted(u["unit_id"] for u in entry["units"])
    return (row is not None and sorted(row.get("unit_ids", ids)) == ids
            and all(u in gold_units for u in ids))


def progress(queue: list[dict], gold_units: dict, gold_items: dict) -> dict:
    """How many queued units and items are labelled."""
    total = sum(len(e["units"]) for e in queue)
    done = sum(u["unit_id"] in gold_units for e in queue for u in e["units"])
    return {"units_done": done, "units_total": total,  # items with no units count once done
            "items_done": sum(item_done(e, gold_units, gold_items) for e in queue), "items_total": len(queue)}
