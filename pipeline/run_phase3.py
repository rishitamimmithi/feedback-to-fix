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
from datetime import date, datetime, timezone
from pathlib import Path

from sklearn.metrics import cohen_kappa_score

from app.feedback.load import load_human, load_synthetic
from app.llm import chat
from app.structured import error_kind
from app.ratelimit import DailyBudgetExhausted
from app.taxonomy import load_taxonomy
from pipeline import classify as cls
from pipeline import decompose as dec

ROOT = Path(__file__).resolve().parents[1]


def output_path(source: str) -> Path:
    """Where the Phase 3 units for a source are saved."""
    return ROOT / "data" / "processed" / f"units_{source}_v1.jsonl"


# Items whose text shaped decompose prompt v2: syn_0001-0003 were the tuning pilot, and the v2 worked
# examples paraphrase syn_0003 and copy the opening of syn_0061 (independent review, 2026-12-08).
# They are excluded from the synthetic report so it isn't measured on its own tuning data.
CONTAMINATED_SYNTHETIC = {"syn_0001", "syn_0002", "syn_0003", "syn_0061"}
VERSION_FIELDS = ("decompose_prompt", "classify_prompt", "taxonomy_version", "model")


def run_meta(tax: dict, model: str | None, source: str) -> dict:
    """Prompt versions, taxonomy version and model recorded with a run."""
    return {"decompose_prompt": dec.prompt_version(source), "classify_prompt": cls.PROMPT_VERSION,
            "taxonomy_version": tax["version"], "model": model}


def resume_mismatches(existing: list[dict], meta: dict) -> list[str]:
    """Why existing records can't be resumed with the current settings (empty list = fine).

    Records written before 2026-12-09 have no "model" field; every call in the local call log for them
    was openai/gpt-oss-20b, so a missing model is not treated as a mismatch.
    """
    problems = set()
    for r in existing:
        for f in VERSION_FIELDS:
            if f in r and r[f] != meta[f]:
                problems.add(f"{f}: file has {r[f]!r}, current is {meta[f]!r}")
    return sorted(problems)


def process_item(item, tax: dict, chat_fn, model: str | None = None) -> dict:
    """Decompose one item, then label its units in both setups."""
    record = {"feedback_id": item.id, "source": item.source, "rating": item.rating, **run_meta(tax, model, item.source),
              "processed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "attempts": {}, "errors": {}}
    d = dec.decompose(item, chat_fn)
    record["attempts"]["decompose"], record["errors"]["decompose"] = d.attempts, d.errors
    if d.value is None:
        record["units"] = None  # decomposition failed after all retries
        return record
    units = [u.model_dump() for u in d.value.units]
    for i, u in enumerate(units, 1):
        u["unit_id"] = f"{item.id}_u{i}"
    label_units(item, units, tax, chat_fn, record)
    record["units"] = units
    return record


def label_units(item, units: list[dict], tax: dict, chat_fn, record: dict) -> None:
    """Classify `units` in both setups (in place) and log attempts/errors into `record`."""
    for setup in cls.SETUPS:
        c = cls.classify(item.question, item.answer, units, tax, setup, chat_fn)
        record["attempts"][setup], record["errors"][setup] = c.attempts, c.errors
        for u, lab in zip(units, c.value.labels if c.value else [None] * len(units)):
            u[setup] = {"label": lab.label, "confidence": lab.confidence} if lab else None
    for u in units:
        ok = u.get("zero_shot") and u.get("few_shot")
        # Provisional final label = few-shot. Which setup is better is decided on the human dev set (Phase 4).
        u["label"] = u["few_shot"]["label"] if u.get("few_shot") else None
        u["low_confidence"] = cls.is_low_confidence(u["zero_shot"], u["few_shot"]) if ok else True


def reclassify_record(record: dict, item, tax: dict, chat_fn, model: str | None = None) -> dict:
    """Re-label the SAME units with the current classify prompt; decomposition is not re-run.

    Gold labels are attached to units (id + text), so changing the classifier must not change the units.
    """
    new = {"feedback_id": record["feedback_id"], "source": record["source"], "rating": record["rating"],
           **run_meta(tax, model, record["source"]), "decompose_prompt": record["decompose_prompt"],
           "processed_at": record.get("processed_at"),
           "reclassified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "reclassified_from": record["classify_prompt"],
           "attempts": {"decompose": record["attempts"].get("decompose", 0)},
           "errors": {"decompose": record["errors"].get("decompose", [])}}
    if record["units"] is None:
        new["units"] = None
        return new
    units = [{"text": u["text"], "polarity": u["polarity"], "unit_id": u["unit_id"]} for u in record["units"]]
    label_units(item, units, tax, chat_fn, new)
    new["units"] = units
    return new


def reclassified_path(source: str) -> Path:
    """Where a re-classification with the current classifier prompt is saved."""
    return output_path(source).with_name(f"units_{source}_v1_classify{cls.PROMPT_VERSION}.jsonl")


def attempt_stats(records: list[dict], step: str) -> dict:
    """How many calls needed a retry or failed, for one step."""
    called = [r["attempts"][step] for r in records if step in r["attempts"] and r["attempts"][step] > 0]
    failed = sum(1 for r in records if step in r["attempts"] and r["attempts"][step] > 0
                 and r["errors"][step] and len(r["errors"][step]) == r["attempts"][step])
    first = sum(1 for a in called if a == 1)
    return {"calls": len(called), "valid_first_try": first, "valid_after_retry": len(called) - first - failed,
            "failed": failed, "invalid_first_try_rate": round(1 - first / len(called), 3) if called else None}


def error_kinds(records: list[dict]) -> dict:
    """Failed attempts by kind: unparseable (bad JSON) vs schema vs rule (valid JSON, broken check)."""
    return dict(Counter(error_kind(e) for r in records for errs in r["errors"].values() for e in errs))


def build_report(records: list[dict], source: str) -> dict:
    """The Phase 3 report: counts, invalid-JSON rates, label distribution."""
    excluded = sorted(r["feedback_id"] for r in records if source == "synthetic" and r["feedback_id"] in CONTAMINATED_SYNTHETIC)
    records = [r for r in records if r["feedback_id"] not in excluded]
    stamps = sorted(r["processed_at"] for r in records if r.get("processed_at"))
    units = [u for r in records for u in (r["units"] or [])]
    both = [u for u in units if u.get("zero_shot") and u.get("few_shot")]
    zs = [u["zero_shot"]["label"] for u in both]
    fs = [u["few_shot"]["label"] for u in both]
    report = {
        "report_date": date.today().isoformat(), "source": source, "items": len(records),
        "excluded_items": excluded,
        "processed_between": [stamps[0], stamps[-1]] if stamps else "before 2026-12-09 (no per-item timestamps)",
        "items_without_timestamp": sum(1 for r in records if not r.get("processed_at")),
        "items_with_units": sum(1 for r in records if r["units"]),
        "units": len(units), "units_per_item_mean": round(len(units) / max(1, len(records)), 2),
        "polarity": dict(Counter(u["polarity"] for u in units)),
        "json_validity": {step: attempt_stats(records, step) for step in ("decompose", *cls.SETUPS)},
        "failed_attempts_by_kind": error_kinds(records),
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
    ap.add_argument("--report-only", action="store_true", help="write the report from saved records; no LLM calls")
    ap.add_argument("--reclassify", action="store_true",
                    help="re-label the existing units with the current classify prompt (no new decomposition)")
    args = ap.parse_args()
    if args.reclassify:
        return reclassify_main(args.source)

    items = (load_synthetic() if args.source == "synthetic" else load_human())[: args.limit]
    tax = load_taxonomy()
    out = output_path(args.source)
    out.parent.mkdir(parents=True, exist_ok=True)
    existing = [json.loads(l) for l in out.read_text().splitlines()] if out.exists() else []
    from app.config import get_llm_model
    meta = run_meta(tax, get_llm_model(), args.source)
    mismatches = resume_mismatches(existing, meta)
    if mismatches:
        # Mixing prompt/model/taxonomy versions in one file would make the report meaningless.
        print("Refusing to resume: " + "; ".join(mismatches) + f"\nUse a new output file or re-run from scratch.", flush=True)
        sys.exit(1)
    done = {r["feedback_id"] for r in existing}
    for item in ([] if args.report_only else items):
        if item.id in done:
            continue
        try:
            record = process_item(item, tax, chat, model=meta["model"])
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



def reclassify_main(source: str) -> None:
    """Re-run only the classifier on saved units, keeping the decomposition."""
    from app.config import get_llm_model
    src = output_path(source)
    if not src.exists():
        sys.exit(f"{src} not found: run phase 3 first")
    dst = reclassified_path(source)
    if dst == src:
        sys.exit("reclassified path equals the source file")
    items = {i.id: i for i in (load_synthetic() if source == "synthetic" else load_human())}
    tax = load_taxonomy()
    meta = run_meta(tax, get_llm_model(), source)
    records = [json.loads(l) for l in src.read_text().splitlines() if l.strip()]
    existing = [json.loads(l) for l in dst.read_text().splitlines()] if dst.exists() else []
    mismatches = [m for m in resume_mismatches(existing, meta) if not m.startswith("decompose_prompt")]
    if mismatches:
        print("Refusing to resume: " + "; ".join(mismatches), flush=True)
        sys.exit(1)
    done = {r["feedback_id"] for r in existing}
    for rec in records:
        if rec["feedback_id"] in done:
            continue
        try:
            new = reclassify_record(rec, items[rec["feedback_id"]], tax, chat, model=meta["model"])
        except DailyBudgetExhausted as exc:
            print(f"\nStopped at {rec['feedback_id']}: {exc}\n"
                  f"Resume later with: python -m pipeline.run_phase3 --source {source} --reclassify", flush=True)
            sys.exit(2)
        with open(dst, "a", encoding="utf-8") as f:
            f.write(json.dumps(new) + "\n")
        print(f"  {rec['feedback_id']}: relabelled", flush=True)
    print(f"Wrote {dst}. Evaluate with: python -m pipeline.evaluate --source {source} --units-file {dst.name}")


if __name__ == "__main__":
    main()
