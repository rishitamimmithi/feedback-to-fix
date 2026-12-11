"""Phase 4: LLM labels vs human gold labels (Rishita's evaluation decisions, 2026-12-09).

- Headline accuracy and Cohen's kappa use PROBLEM units only (gold label is not "praise").
  The classifier sees the decomposer's polarity tag, so praise agreement is partly free and
  would inflate the headline (independent review, finding 11).
- Praise agreement is reported separately.
- The majority-class baseline (always predict the most common gold problem label) is reported next
  to the headline, so the classifier is compared with a trivial guesser (Rishita, 2026-12-08).
"""

import argparse
import json
import math
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.metrics import cohen_kappa_score, precision_recall_fscore_support

ROOT = Path(__file__).resolve().parents[1]
SETUPS = ("few_shot", "zero_shot")
SMALL_SAMPLE = 100       # below this many problem units, the report says the sample is small

PRAISE = "praise"


def accuracy(pairs) -> float | None:
    """Share of (gold, predicted) pairs that agree."""
    return sum(g == p for g, p in pairs) / len(pairs) if pairs else None


def kappa(pairs) -> float | None:
    """Cohen's kappa; None when undefined (no pairs, or one label everywhere)."""
    if not pairs or len({g for g, _ in pairs} | {p for _, p in pairs}) < 2:
        return None
    k = cohen_kappa_score([g for g, _ in pairs], [p for _, p in pairs])
    return None if math.isnan(k) else float(k)


def majority_accuracy(pairs, label: str) -> float | None:
    """Accuracy of always guessing the given label."""
    return sum(g == label for g, _ in pairs) / len(pairs) if pairs else None


def problem_metrics(pairs: list[tuple[str, str]], majority_label: str | None = None) -> dict:
    """pairs = (gold, predicted) for units whose GOLD label is a problem label.

    majority_label: the baseline's fixed guess. Pass the most common label of the DEV gold set when
    scoring held-out (choosing it on held-out would peek). None = most common label of these pairs.
    """
    if not pairs:
        return {"n": 0, "accuracy": None, "cohen_kappa": None, "majority_baseline": None}
    if majority_label is None:
        majority_label = Counter(g for g, _ in pairs).most_common(1)[0][0]
    k = kappa(pairs)
    return {"n": len(pairs), "accuracy": round(accuracy(pairs), 3),
            "cohen_kappa": round(k, 3) if k is not None else None,
            "majority_baseline": {"label": majority_label, "accuracy": round(majority_accuracy(pairs, majority_label), 3)}}


def praise_metrics(pairs: list[tuple[str, str]]) -> dict:
    """Agreement on praise, over all units: recall (gold praise found) and precision (predicted praise right)."""
    gold_praise = [p for g, p in pairs if g == PRAISE]
    pred_praise = [g for g, p in pairs if p == PRAISE]
    return {"gold_praise": len(gold_praise), "predicted_praise": len(pred_praise),
            "recall": round(sum(p == PRAISE for p in gold_praise) / len(gold_praise), 3) if gold_praise else None,
            "precision": round(sum(g == PRAISE for g in pred_praise) / len(pred_praise), 3) if pred_praise else None}


def evaluate(units: list[dict]) -> dict:
    """units: dicts with "gold" and "pred" labels. Returns the headline (problem-only) and praise blocks."""
    pairs = [(u["gold"], u["pred"]) for u in units]
    return {"headline_problem_labels": problem_metrics([(g, p) for g, p in pairs if g != PRAISE]),
            "praise": praise_metrics(pairs)}


# ---- per-label, confusion matrix, bootstrap ----

def per_label(pairs, labels: list[str]) -> dict:
    """Precision / recall / F1 / support per label (gold = truth)."""
    if not pairs:
        return {}
    p, r, f, sup = precision_recall_fscore_support([g for g, _ in pairs], [q for _, q in pairs],
                                                   labels=labels, zero_division=0)
    return {lab: {"precision": round(float(p[i]), 3), "recall": round(float(r[i]), 3), "f1": round(float(f[i]), 3),
                  "support": int(sup[i]), "predicted": sum(q == lab for _, q in pairs)}
            for i, lab in enumerate(labels)}


def confusion(pairs, labels: list[str]) -> dict:
    """Rows = gold, columns = predicted, in `labels` order (labels outside the list are added at the end)."""
    extra = sorted({x for pair in pairs for x in pair} - set(labels))
    order = list(labels) + extra
    idx = {lab: i for i, lab in enumerate(order)}
    m = [[0] * len(order) for _ in order]
    for g, p in pairs:
        m[idx[g]][idx[p]] += 1
    return {"rows_gold_cols_pred": order, "matrix": m}


def bootstrap_ci(groups: list[list[tuple[str, str]]], stat, n_boot: int = 2000, seed: int = 0,
                 alpha: float = 0.05) -> list[float] | None:
    """Percentile CI, resampling whole GROUPS (questions) with replacement.

    Units about one question are correlated; resampling single units would make the interval too narrow.
    Resamples where the statistic is undefined (e.g. kappa with one label) are dropped.
    """
    groups = [g for g in groups if g]
    if not groups:
        return None
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(n_boot):
        pick = rng.integers(0, len(groups), len(groups))
        v = stat([pair for i in pick for pair in groups[i]])
        if v is not None:
            values.append(v)
    if not values:
        return None
    lo, hi = np.percentile(values, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return [round(float(lo), 3), round(float(hi), 3)]


def decomposition_metrics(gold_units: dict, gold_items: dict, records: list[dict] | None = None) -> dict:
    """Did the LLM's atomic units match the human's?

    precision = units the human accepted as real atomic units / units the human reviewed
    recall    = accepted units / (accepted units + points the human says were missed), finished items only
    Items the LLM got no units from count too (all their points are missed). A unit marked x because it
    merged several points adds nothing to the numerator; its points are typed as missed (labelling rule).
    records: the current units file. Gold rows for units that no longer exist or whose text changed, and
    item rows written for a different set of units, are left out (stale) and counted separately.
    """
    stale_units = stale_items = 0
    if records is not None:
        current = {u["unit_id"]: u["text"] for r in records for u in (r.get("units") or [])}
        ids_of = {r["feedback_id"]: sorted(u["unit_id"] for u in (r.get("units") or [])) for r in records}
        fresh = {k: v for k, v in gold_units.items()
                 if k in current and v.get("unit_text") in (None, current[k])}
        stale_units = len(gold_units) - len(fresh)
        fresh_items = {k: v for k, v in gold_items.items()
                       if k in ids_of and sorted(v.get("unit_ids", ids_of[k])) == ids_of[k]}
        stale_items = len(gold_items) - len(fresh_items)
        gold_units, gold_items = fresh, fresh_items
    reviewed = list(gold_units.values())
    valid = sum(r.get("valid") is True for r in reviewed)
    done_items = set(gold_items)
    valid_done = sum(r.get("valid") is True for r in reviewed if r["feedback_id"] in done_items)
    missed = sum(len(r["missed"]) for r in gold_items.values())
    return {"units_reviewed": len(reviewed), "units_valid": valid, "items_finished": len(done_items),
            "items_without_llm_units": sum(not v.get("unit_ids", [True]) for v in gold_items.values()),
            "missed_points": missed, "stale_unit_labels_ignored": stale_units, "stale_item_rows_ignored": stale_items,
            "precision": round(valid / len(reviewed), 3) if reviewed else None,
            "recall": round(valid_done / (valid_done + missed), 3) if valid_done + missed else None}


def full_report(rows: list[dict], problem_labels: list[str], majority_label: str | None = None,
                n_boot: int = 2000, seed: int = 0) -> dict:
    """rows: dicts with "gold", "pred", "question". Headline = problem labels only (approved 2026-12-09)."""
    problem_rows = [r for r in rows if r["gold"] != PRAISE]
    pairs = [(r["gold"], r["pred"]) for r in problem_rows]
    head = problem_metrics(pairs, majority_label)
    groups: dict[str, list] = {}
    for r in problem_rows:
        groups.setdefault(r["question"], []).append((r["gold"], r["pred"]))
    grouped = list(groups.values())
    base_label = head["majority_baseline"]["label"] if head["majority_baseline"] else None
    head["questions"] = len(grouped)
    head["ci95_question_bootstrap"] = {
        "accuracy": bootstrap_ci(grouped, accuracy, n_boot, seed),
        "cohen_kappa": bootstrap_ci(grouped, kappa, n_boot, seed),
        "majority_baseline_accuracy": bootstrap_ci(grouped, lambda ps: majority_accuracy(ps, base_label), n_boot, seed)
        if base_label else None,
        "accuracy_minus_baseline": bootstrap_ci(
            grouped, lambda ps: accuracy(ps) - majority_accuracy(ps, base_label), n_boot, seed) if base_label else None,
    }
    head["small_sample"] = head["n"] < SMALL_SAMPLE
    all_pairs = [(r["gold"], r["pred"]) for r in rows]
    return {"headline_problem_labels": head,
            "per_label_problem": per_label(pairs, problem_labels),
            "praise": praise_metrics(all_pairs),
            "confusion_all_units": confusion(all_pairs, problem_labels + [PRAISE])}


# ---- joining predictions with gold, and the command line ----

def join_rows(records: list[dict], gold_units: dict, setup: str, assignment: dict | None = None) -> list[dict]:
    """One row per unit the human labelled as a valid unit: gold label, LLM label, question, side.

    assignment: the frozen split (canonical question -> side); None = computed from the gold questions (tests).
    """
    from pipeline.split import assign_sides, side_for
    if assignment is None:
        assignment = assign_sides([g["question"] for g in gold_units.values()])
    rows = []
    for rec in records:
        for u in rec.get("units") or []:
            g = gold_units.get(u["unit_id"])
            if not g or g.get("valid") is not True:
                continue
            if g.get("unit_text") not in (None, u["text"]):
                raise ValueError(f"{u['unit_id']}: gold label was given to different text ({g['unit_text']!r}, now "
                                 f"{u['text']!r}). Decomposition changed after labelling: re-label first.")
            side = side_for(g["question"], assignment)
            if side != g["side"]:
                raise ValueError(f"{u['unit_id']}: labelled as {g['side']} but the split now says {side}. "
                                 "The split changed after labelling; do not evaluate.")
            pred = (u.get(setup) or {}).get("label")
            if pred is None:
                continue
            rows.append({"unit_id": u["unit_id"], "question": g["question"], "side": side,
                         "gold": g["label"], "pred": pred})
    return rows


def run(source: str, side: str, final: bool, n_boot: int = 2000, units_file: str | None = None) -> dict:
    """Evaluate one side (dev or held-out) against the gold labels; held-out needs final=True and is logged."""
    from app.taxonomy import label_ids, load_taxonomy
    from pipeline.gold import gold_path, load_gold
    from pipeline.split import load_assignment, near_duplicates_across_sides, questions_on_both_sides

    if side == "heldout" and not final:
        raise SystemExit("Held-out is for final numbers only. Re-run with --final once prompts are frozen.")
    assignment = load_assignment(source)
    if assignment is None:
        raise SystemExit(f"No frozen split: run `python -m pipeline.split --source {source}` (before labelling).")
    gold_units, gold_items = load_gold(gold_path(source))
    if not gold_units:
        raise SystemExit(f"No gold labels for {source} yet: run scripts/label_units.py --source {source}.")
    from pipeline.units import load_units, units_path as _units_path, variant
    units_path = _units_path(source, units_file, ROOT)
    records = load_units(source, units_file, ROOT)
    tax = load_taxonomy()
    problem_labels = [l for l in label_ids(tax) if l != PRAISE]

    prompts = sorted({r.get("classify_prompt") for r in records})
    report = {"source": source, "side": side, "report_date": date.today().isoformat(),
              "taxonomy_version": tax["version"], "units_file": units_path.name, "classify_prompts": prompts,
              "setups": {}}
    for setup in SETUPS:
        rows = join_rows(records, gold_units, setup, assignment)
        split = {"dev": [r for r in rows if r["side"] == "dev"], "heldout": [r for r in rows if r["side"] == "heldout"]}
        leaked = questions_on_both_sides(split)
        near = near_duplicates_across_sides(split)
        if leaked or near:
            raise AssertionError(f"questions on both sides: {sorted(leaked)} {near[:5]}")
        dev_problem = [r["gold"] for r in split["dev"] if r["gold"] != PRAISE]
        majority = Counter(dev_problem).most_common(1)[0][0] if dev_problem else None
        r = full_report(split[side], problem_labels, majority, n_boot=n_boot)
        r["majority_label_chosen_on"] = "dev" if majority else side
        report["setups"][setup] = r
    report["decomposition"] = decomposition_metrics(
        {k: v for k, v in gold_units.items() if v["side"] == side},
        {k: v for k, v in gold_items.items() if v["side"] == side}, records)
    if source == "synthetic":
        report["status"] = "SYNTHETIC — not a headline result"

    out_dir = ROOT / "results" / f"run_{report['report_date']}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"phase4_{source}_{side}{variant(source, units_file)}.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if side == "heldout":   # every look at held-out is recorded, so peeking would be visible
        # synthetic looks go to their own file, so purge_synthetic.py can delete it without editing an audit log
        log_name = "heldout_access_log_synthetic.jsonl" if source == "synthetic" else "heldout_access_log.jsonl"
        with open(ROOT / "results" / log_name, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": source,
                                "n_problem_units": {s: r["headline_problem_labels"]["n"]
                                                    for s, r in report["setups"].items()}}) + "\n")
    report["output"] = str(out)
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description="Phase 4: LLM labels vs gold labels.")
    ap.add_argument("--source", choices=["human", "synthetic"], required=True)
    ap.add_argument("--side", choices=["dev", "heldout"], default="dev")
    ap.add_argument("--final", action="store_true", help="required for --side heldout")
    ap.add_argument("--units-file", default=None,
                    help="predictions file in data/processed/ (default units_<source>_v1.jsonl), "
                         "e.g. a --reclassify output")
    args = ap.parse_args()
    report = run(args.source, args.side, args.final, units_file=args.units_file)
    for setup, r in report["setups"].items():
        h = r["headline_problem_labels"]
        ci = h.get("ci95_question_bootstrap", {})
        print(f"{setup}: n={h['n']} problem units ({h.get('questions')} questions)"
              f"{'  SMALL SAMPLE' if h.get('small_sample') else ''}\n"
              f"  accuracy {h['accuracy']} {ci.get('accuracy')}  kappa {h['cohen_kappa']} {ci.get('cohen_kappa')}\n"
              f"  majority baseline {h['majority_baseline']}  praise {r['praise']}")
    print("decomposition", report["decomposition"], "\n->", report["output"])


if __name__ == "__main__":
    main()
