"""Gold-label atomic units in the terminal, one key per decision.

    python scripts/label_units.py --source human

Keys:  1-9 = label (list shown on screen)   x = not a real unit (see below)   s = skip for now
       u = undo the previous unit           a = show the RAG answer   ? = label definitions
       q = save and quit (everything is saved as you go; run again to resume)

After the last unit of a feedback item it asks for points the LLM MISSED (type them, Enter on an
empty line to finish). Those give decomposition recall.

`x` means the unit is not ONE real point of the comment: it isn't in the comment at all, or it merges
several points. For a merged unit, press x and then type each of its points under "missed", so recall
counts them. Comments the LLM got no units from at all are shown too, with only the missed-points step.

You never see the LLM's label, polarity or confidence (blind labelling): seeing them would anchor
your choice and inflate agreement.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.taxonomy import label_ids, load_taxonomy  # noqa: E402
from pipeline.gold import (append_row, build_queue, gold_path, item_done, load_gold,  # noqa: E402
                           progress)
from pipeline.split import load_assignment  # noqa: E402

RESERVED = set("xsuaq?")
KEY_CHARS = [c for c in "123456789bcdefghijklmnoprtvwyz" if c not in RESERVED]


def label_keys(tax: dict) -> dict[str, str]:
    """key -> label id, in taxonomy order (1-9 for the 9 labels of v1, letters if it ever grows)."""
    ids = label_ids(tax)
    if len(ids) > len(KEY_CHARS):
        raise ValueError("too many labels for single-key shortcuts")
    return dict(zip(KEY_CHARS, ids))


def legend(keys: dict[str, str]) -> str:
    return "  ".join(f"[{k}] {v}" for k, v in keys.items())


def definitions(tax: dict, keys: dict[str, str]) -> str:
    by_id = {l["id"]: l for l in tax["labels"]}
    return "\n".join(f"  [{k}] {i}: {by_id[i]['definition']}" for k, i in keys.items())


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_key_tty() -> str:
    """One keypress without Enter (POSIX terminal); falls back to a typed line elsewhere."""
    if not sys.stdin.isatty():
        line = sys.stdin.readline()
        if not line:
            return "q"
        return line.strip()[:1] or "\n"
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
    if ch in ("\x03", "\x04"):          # Ctrl-C / Ctrl-D: quit cleanly
        return "q"
    return ch


def read_line_default() -> str:
    line = sys.stdin.readline()
    return line.rstrip("\n") if line else ""


def run_session(queue: list[dict], tax: dict, out: Path, read_key=read_key_tty, read_line=read_line_default,
                show=print, labeller: str = "human") -> dict:
    """Label every unfinished item in `queue`, appending rows to `out`. Returns the final progress."""
    keys = label_keys(tax)
    gold_units, gold_items = load_gold(out)
    # A gold label belongs to a unit's TEXT. If decomposition was re-run and a unit id now has different
    # text, its old label is stale: ask again (and reopen the item for missed points).
    current = {u["unit_id"]: u["text"] for e in queue for u in e["units"]}
    stale = [uid for uid, g in gold_units.items() if uid in current and g.get("unit_text") not in (None, current[uid])]
    for uid in stale:
        gold_units.pop(uid)
        gold_items.pop(uid.rsplit("_u", 1)[0], None)
    base = {"labeller": labeller, "taxonomy_version": tax["version"]}

    def unit_row(entry, unit, label, valid):
        return {"type": "unit", "unit_id": unit["unit_id"], "unit_text": unit["text"], "feedback_id": entry["feedback_id"],
                "question": entry["question"], "side": entry["side"], "source": entry["source"],
                "label": label, "valid": valid, "labelled_at": now(), **base}

    p = progress(queue, gold_units, gold_items)
    if stale:
        show(f"{len(stale)} labelled units changed text since labelling and will be asked again.")
    show(f"Gold labels -> {out}\nDone so far: {p['units_done']}/{p['units_total']} units, "
         f"{p['items_done']}/{p['items_total']} items. Labels:\n{legend(keys)}\n")

    for entry in queue:
        if item_done(entry, gold_units, gold_items):
            continue
        show("=" * 70)
        show(f"{entry['feedback_id']} ({entry['side']})  rating {entry['rating']:+d}\nQ: {entry['question']}")
        show(f"Comment: {entry['comment'] or '(none)'}")
        if entry.get("edited_answer"):
            show(f"Edited answer: {entry['edited_answer'][:400]}")
        if not entry["units"]:
            show("(The LLM found no points in this comment"
                 + (": decomposition failed." if entry.get("decomposition_failed") else ".") + ")")
        i = 0
        history: list[int] = []          # unit indexes labelled in this item, for undo
        skipped = False
        while i < len(entry["units"]):
            unit = entry["units"][i]
            if unit["unit_id"] in gold_units:
                i += 1
                continue
            show(f"\n  unit {i + 1}/{len(entry['units'])}: {unit['text']}")
            key = read_key()
            if key in keys:
                row = unit_row(entry, unit, keys[key], True)
            elif key == "x":
                row = unit_row(entry, unit, None, False)
            elif key == "?":
                show(definitions(tax, keys))
                continue
            elif key == "a":
                show(f"Answer:\n{entry['answer']}")
                continue
            elif key == "u":
                if not history:
                    show("  (nothing to undo in this item)")
                    continue
                prev = history.pop()
                append_row(out, unit_row(entry, entry["units"][prev], None, None))   # cleared
                gold_units.pop(entry["units"][prev]["unit_id"], None)
                i = prev
                continue
            elif key == "s":
                skipped = True
                i += 1
                continue
            elif key == "q":
                return progress(queue, gold_units, gold_items)
            else:
                show(f"  unknown key {key!r}. Labels: {legend(keys)}  x (not one real point) s u a ? q")
                continue
            append_row(out, row)
            gold_units[unit["unit_id"]] = row
            show(f"  -> {row['label'] if row['valid'] else 'NOT A REAL UNIT'}")
            history.append(i)
            i += 1

        if skipped or item_done(entry, gold_units, gold_items):
            continue
        missed = []
        show("\nPoints the LLM MISSED in this comment (incl. the points of any unit you marked x as merged)? "
             "Type one per line; empty line = done.")
        while True:
            text = read_line().strip()
            if not text:
                break
            show(f"  label for the missed point? {legend(keys)}  (s = drop it, q = quit)")
            key = read_key()
            while key not in keys and key not in ("s", "q"):
                show("  press a label key, s or q")
                key = read_key()
            if key == "q":      # item stays open: its missed points are asked again next session
                return progress(queue, gold_units, gold_items)
            if key == "s":
                continue
            missed.append({"text": text, "label": keys[key]})
        row = {"type": "item", "feedback_id": entry["feedback_id"], "question": entry["question"],
               "side": entry["side"], "source": entry["source"], "missed": missed,
               "unit_ids": [u["unit_id"] for u in entry["units"]],
               "decomposition_failed": entry.get("decomposition_failed", False), "labelled_at": now(), **base}
        append_row(out, row)
        gold_items[entry["feedback_id"]] = row

    p = progress(queue, gold_units, gold_items)
    show(f"\nAll done: {p['units_done']}/{p['units_total']} units, {p['items_done']}/{p['items_total']} items.")
    return p


def main() -> None:
    from app.feedback.load import load_human, load_synthetic
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=["human", "synthetic"], default="human")
    ap.add_argument("--labeller", default="human")
    args = ap.parse_args()
    units_file = ROOT / "data" / "processed" / f"units_{args.source}_v1.jsonl"
    if not units_file.exists():
        sys.exit(f"No units yet: run `python -m pipeline.run_phase3 --source {args.source}` first ({units_file}).")
    records = [json.loads(l) for l in units_file.read_text(encoding="utf-8").splitlines() if l.strip()]
    items = {i.id: i for i in (load_human() if args.source == "human" else load_synthetic())}
    assignment = load_assignment(args.source)
    if assignment is None:
        sys.exit(f"No frozen split yet: run `python -m pipeline.split --source {args.source}` first.")
    run_session(build_queue(records, items, assignment), load_taxonomy(), gold_path(args.source),
                labeller=args.labeller)


if __name__ == "__main__":
    main()
