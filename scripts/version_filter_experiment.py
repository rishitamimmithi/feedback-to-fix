"""Fix A (soft v1 penalty) vs Fix A-hard (drop v1 chunks): retrieval only, no LLM.

Run:  python scripts/version_filter_experiment.py --source synthetic

Three question sets, all fixed before the first run (decision rule in NOTES.md, 2026-12-11):
- the 44 version-neutral, in-scope questions of data/questions/questions_v1.jsonl (as fix_diagnostic.py)
- the 8 v1-only probe questions (data/questions/v1_only_probe.jsonl): the answer exists only in a
  legacy-v1 page, so a hard filter cannot find it; this measures what A-hard costs
- the retrieval checks of the generated regression tests of --source (synthetic until human tests exist)

A-hard becomes the default only if all four criteria in `decide` hold. Small n, LLM-written questions,
no relevance labels: a development result. Writes results/run_<date>/version_filter_experiment_<source>.json.
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

PROBE = ROOT / "data" / "questions" / "v1_only_probe.jsonl"
SYSTEMS = ["baseline", "fix_a", "fix_a_hard"]


def load_probe(path: Path = PROBE) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def probe_hit(chunks, expected_pages: list[str]) -> bool:
    """True if any retrieved chunk comes from one of the pages that hold the answer."""
    return any(c.metadata["path"] in expected_pages for c in chunks)


def decide(neutral: dict, probe: dict, regression: dict) -> dict:
    """The rule from NOTES.md (2026-12-11), applied to the summaries of fix_a and fix_a_hard."""
    soft, hard = "fix_a", "fix_a_hard"
    criteria = {
        "1_fewer_v1_first_on_neutral": neutral[hard]["top1_v1"] < neutral[soft]["top1_v1"],
        "2_code_retrieved_at_least_as_often": neutral[hard]["questions_with_code_chunk"] >= neutral[soft]["questions_with_code_chunk"],
        "3_no_regression_test_lost": not regression["lost_by_hard"],
        "4_probe_hits_at_least_as_many": probe[hard] >= probe[soft],
    }
    return {"criteria": criteria, "a_hard_becomes_default": all(criteria.values()),
            "default": "fix_a_hard" if all(criteria.values()) else "fix_a"}


def regression_compare(tests: list[dict], retrieve) -> dict:
    """Retrieval verdicts of each test under each system; which ones A-hard loses or wins vs soft A."""
    from pipeline.run_tests import check_retrieval, has_retrieval_checks
    verdicts = {}
    for t in tests:
        if not has_retrieval_checks(t):
            continue
        verdicts[t["id"]] = {s: ("fail" if check_retrieval(t, [c.id for c in retrieve(t["question"], s)]) else "pass")
                             for s in SYSTEMS}
    return {"n": len(verdicts), "verdicts": verdicts,
            "pass": {s: sum(v[s] == "pass" for v in verdicts.values()) for s in SYSTEMS},
            "lost_by_hard": sorted(t for t, v in verdicts.items() if v["fix_a"] == "pass" and v["fix_a_hard"] == "fail"),
            "won_by_hard": sorted(t for t, v in verdicts.items() if v["fix_a"] == "fail" and v["fix_a_hard"] == "pass")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["synthetic", "human"], default="synthetic")
    args = ap.parse_args()

    from app.rag.index import COLLECTION
    from app.rag.pipeline import CONFIGS, _collection, retrieve_for
    from fix_diagnostic import annotate_next_is_code, measure, neutral_questions, summarise

    def retrieve(q, system):
        return retrieve_for(q, CONFIGS[system])

    collection = _collection(COLLECTION)   # all three systems use the baseline collection
    neutral, neutral_rows = {}, {}
    for s in SYSTEMS:
        rows = []
        for q in neutral_questions():
            chunks = retrieve(q, s)
            annotate_next_is_code(chunks, collection)
            m = measure(chunks)
            m.update(question=q, top5=[c.id for c in chunks])
            rows.append(m)
        neutral[s] = {**summarise(rows), "questions_with_fewer_than_5_chunks": sum(r["slots"] < 5 for r in rows)}
        neutral_rows[s] = rows

    probe_rows = []
    for p in load_probe():
        row = {"id": p["id"], "question": p["question"]}
        for s in SYSTEMS:
            chunks = retrieve(p["question"], s)
            row[s] = {"hit": probe_hit(chunks, p["expected_pages"]), "top5": [c.id for c in chunks]}
        probe_rows.append(row)
    probe = {s: sum(r[s]["hit"] for r in probe_rows) for s in SYSTEMS}

    tests_file = ROOT / "regression_tests" / args.source / "tests_v1.yaml"
    tests = yaml.safe_load(tests_file.read_text(encoding="utf-8"))["tests"] if tests_file.exists() else []
    regression = regression_compare(tests, retrieve)

    report = {
        "run_date": date.today().isoformat(),
        "status": ("development result, small n (44 + 8 LLM-written questions); no relevance labels"
                   + ("; regression tests from SYNTHETIC feedback — not a headline result" if args.source == "synthetic" else "")),
        "rule": "NOTES.md 2026-12-11 (fixed before this run)",
        "neutral_44": neutral, "probe_v1_only_hits": {**probe, "n": len(probe_rows)},
        "regression_tests": {"source": args.source, "file": str(tests_file.relative_to(ROOT)), **regression},
        "decision": decide(neutral, probe, regression),
        "per_question": {"neutral": neutral_rows, "probe": probe_rows},
    }
    for s in SYSTEMS:
        n = neutral[s]
        print(f"{s:11s} neutral: v1 first {n['top1_v1']}/{n['n']}, v1 slots {n['v1_slots']}/{n['slots']}, "
              f"code {n['questions_with_code_chunk']}/{n['n']}, <5 chunks {n['questions_with_fewer_than_5_chunks']} · "
              f"probe hits {probe[s]}/{len(probe_rows)} · regression retrieval pass {regression['pass'][s]}/{regression['n']}")
    print("decision:", json.dumps(report["decision"]))
    out = ROOT / "results" / f"run_{report['run_date']}" / f"version_filter_experiment_{args.source}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
