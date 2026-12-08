"""Run decomposition + classification over one feedback source.

Run:  python -m pipeline.run_phase3 --source synthetic      (or --source human once collected)

Writes (resumable: items already in the output file are skipped):
- data/processed/units_<source>_v1.jsonl   one line per feedback item with its labelled units
- results/run_<date>/phase3_<source>_report.json   invalid-JSON rates, label counts, setup agreement
Files carry the source in their name, so synthetic results can be purged later (NOTES.md plan).
"""

import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from sklearn.metrics import cohen_kappa_score

from app.feedback.load import load_human, load_synthetic
from app.llm import chat
from app.ratelimit import DailyBudgetExhausted
from app.taxonomy import load_taxonomy
from pipeline import classify as cls
from pipeline import decompose as dec

ROOT = Path(__file__).resolve().parents[1]


def output_path(source: str) -> Path:
    return ROOT / "data" / "processed" / f"units_{source}_v1.jsonl"


def process_item(item, tax: dict, chat_fn) -> dict:
    """Decompose one item, then label its units in both setups."""
    record = {"feedback_id": item.id, "source": item.source, "rating": item.rating,
              "decompose_prompt": dec.PROMPT_VERSION, "classify_prompt": cls.PROMPT_VERSION,
              "taxonomy_version": tax["version"], "attempts": {}, "errors": {}}
    d = dec.decompose(item, chat_fn)
    record["attempts"]["decompose"], record["errors"]["decompose"] = d.attempts, d.errors
    if d.value is None:
        record["units"] = None  # decomposition failed after all retries
        return record
    units = [u.model_dump() for u in d.value.units]
    for setup in cls.SETUPS:
        c = cls.classify(item.question, item.answer, units, tax, setup, chat_fn)
        record["attempts"][setup], record["errors"][setup] = c.attempts, c.errors
        for u, lab in zip(units, c.value.labels if c.value else [None] * len(units)):
            u[setup] = {"label": lab.label, "confidence": lab.confidence} if lab else None
    for i, u in enumerate(units, 1):
        u["unit_id"] = f"{item.id}_u{i}"
        ok = u.get("zero_shot") and u.get("few_shot")
        # Provisional final label = few-shot. Which setup is better is decided on the human dev set (Phase 4).
        u["label"] = u["few_shot"]["label"] if u.get("few_shot") else None
        u["low_confidence"] = cls.is_low_confidence(u["zero_shot"], u["few_shot"]) if ok else True
    record["units"] = units
    return record


def attempt_stats(records: list[dict], step: str) -> dict:
    called = [r["attempts"][step] for r in records if step in r["attempts"] and r["attempts"][step] > 0]
    failed = sum(1 for r in records if step in r["attempts"] and r["attempts"][step] > 0
                 and r["errors"][step] and len(r["errors"][step]) == r["attempts"][step])
    first = sum(1 for a in called if a == 1)
    return {"calls": len(called), "valid_first_try": first, "valid_after_retry": len(called) - first - failed,
            "failed": failed, "invalid_first_try_rate": round(1 - first / len(called), 3) if called else None}


def build_report(records: list[dict], source: str) -> dict:
    units = [u for r in records for u in (r["units"] or [])]
    both = [u for u in units if u.get("zero_shot") and u.get("few_shot")]
    zs = [u["zero_shot"]["label"] for u in both]
    fs = [u["few_shot"]["label"] for u in both]
    report = {
        "run_date": date.today().isoformat(), "source": source, "items": len(records),
        "items_with_units": sum(1 for r in records if r["units"]),
        "units": len(units), "units_per_item_mean": round(len(units) / max(1, len(records)), 2),
        "polarity": dict(Counter(u["polarity"] for u in units)),
        "json_validity": {step: attempt_stats(records, step) for step in ("decompose", *cls.SETUPS)},
        "labels_few_shot": dict(Counter(fs).most_common()),
        "labels_zero_shot": dict(Counter(zs).most_common()),
        "setup_agreement": {"n": len(both), "percent": round(100 * sum(a == b for a, b in zip(zs, fs)) / len(both), 1) if both else None,
                            "cohen_kappa": round(cohen_kappa_score(zs, fs), 3) if len(set(zs + fs)) > 1 else None,
                            "note": "zero-shot vs few-shot: a STABILITY check, not accuracy (no gold labels)"},
        "low_confidence_units": sum(1 for u in units if u.get("low_confidence")),
    }
    if source == "synthetic":
        report["status"] = "SYNTHETIC — not a headline result"
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["synthetic", "human"], required=True)
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    items = (load_synthetic() if args.source == "synthetic" else load_human())[: args.limit]
    tax = load_taxonomy()
    out = output_path(args.source)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(l)["feedback_id"] for l in out.read_text().splitlines()} if out.exists() else set()
    for item in items:
        if item.id in done:
            continue
        try:
            record = process_item(item, tax, chat)
        except DailyBudgetExhausted as exc:
            # The item in progress is not written, so re-running this command resumes cleanly.
            print(f"\nStopped at {item.id} ({len(done)} done before this run): {exc}\n"
                  f"Resume later with: python -m pipeline.run_phase3 --source {args.source}", flush=True)
            sys.exit(2)
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        n = len(record["units"]) if record["units"] is not None else "FAILED"
        print(f"  {item.id}: {n} units", flush=True)

    records = [json.loads(l) for l in out.read_text().splitlines()]
    report = build_report(records, args.source)
    rdir = ROOT / "results" / f"run_{date.today().isoformat()}"
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / f"phase3_{args.source}_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
