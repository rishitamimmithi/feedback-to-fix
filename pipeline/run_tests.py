"""Run regression tests (YAML) against RAG configs with deterministic checks. No LLM judge.

Run:  python -m pipeline.run_tests --source synthetic
      python -m pipeline.run_tests --source synthetic --retrieval-only   # no LLM, no API key (used in CI)

Retrieval checks run for every config (no LLM needed). Answer checks need a generated answer, so they
run only for ANSWER_CONFIGS (baseline and all fixes together), which keeps us inside the free daily budget.
Report: results/run_<date>/phase6_<source>_report.json + a readable flips table in the same folder.
"""

import argparse
import json
from datetime import date
from pathlib import Path

import yaml

from app.textnorm import contains, has_code_block, is_refusal

ROOT = Path(__file__).resolve().parents[1]
RETRIEVAL_CONFIGS = ["baseline", "fix_a", "fix_b", "fix_c", "fix_abc", "fix_a_hard"]   # fix_a_hard: experimental, not the default
ANSWER_CONFIGS = ["baseline", "fix_abc"]
ANSWER_KEYS = ("answer_must_contain_code", "answer_must_contain", "answer_must_not_contain", "must_not_refuse")


def path_of(chunk_id: str) -> str:
    """The page path of a chunk id."""
    return chunk_id.split("#", 1)[0]


def check_retrieval(test: dict, chunk_ids: list[str]) -> list[str]:
    """Return failure reasons (empty = pass) for the retrieval checks."""
    paths = [path_of(c) for c in chunk_ids]
    fails = []
    if test.get("must_retrieve_from") and not any(p.startswith(pre) for p in paths for pre in test["must_retrieve_from"]):
        fails.append(f"nothing retrieved from {test['must_retrieve_from']}")
    for pre in test.get("must_not_retrieve_from") or []:
        bad = [c for c in chunk_ids if path_of(c).startswith(pre)]
        if bad:
            fails.append(f"retrieved {len(bad)} chunk(s) from {pre}")
    return fails


def check_answer(test: dict, answer: str) -> list[str]:
    """Deterministic answer checks; returns the failed ones."""
    fails = []
    if test.get("answer_must_contain_code") and not has_code_block(answer):
        fails.append("no code block in answer")
    fails += [f"answer lacks {s!r}" for s in test.get("answer_must_contain") or [] if not contains(answer, s)]
    fails += [f"answer contains {s!r}" for s in test.get("answer_must_not_contain") or [] if contains(answer, s)]
    if test.get("must_not_refuse") and is_refusal(answer):
        fails.append("answer refused")
    return fails


def has_answer_checks(test: dict) -> bool:
    """True if the test checks the answer text."""
    return any(test.get(k) for k in ANSWER_KEYS)


def has_retrieval_checks(test: dict) -> bool:
    """True if the test checks which pages are retrieved."""
    return bool(test.get("must_retrieve_from") or test.get("must_not_retrieve_from"))


def run_one(test: dict, config_name: str, retrieve_fn, answer_fn) -> dict:
    """retrieve_fn(question, config_name) -> chunks; answer_fn(question, chunks) -> str."""
    chunks = retrieve_fn(test["question"], config_name)
    ids = [c.id for c in chunks]
    r_fails = check_retrieval(test, ids)
    row = {"test": test["id"], "config": config_name, "chunk_ids": ids, "answer": None,
           "generated_at": date.today().isoformat(), "retrieval_fails": r_fails,
           # retrieval verdict alone: comparable across ALL configs
           "retrieval_status": ("fail" if r_fails else "pass") if has_retrieval_checks(test) else "not_run"}
    fails = list(r_fails)
    if has_answer_checks(test) and config_name not in ANSWER_CONFIGS:
        # full test not run here (no answer generated); only retrieval_status is meaningful
        row.update(status="not_run", fails=r_fails)
        return row
    if has_answer_checks(test):
        row["answer"] = answer_fn(test["question"], chunks)
        fails += check_answer(test, row["answer"])
    row.update(status="fail" if fails else "pass", fails=fails)
    return row


def retrieval_reasons(row: dict) -> list[str]:
    """Retrieval failure reasons only. Rows cached before 2026-12-11 mix them with answer reasons in `fails`."""
    if "retrieval_fails" in row:
        return row["retrieval_fails"]
    return [f for f in row["fails"] if f.startswith(("nothing retrieved from", "retrieved "))]


def flips(rows: list[dict], before: str, after: str, key: str = "status") -> list[dict]:
    """Tests whose verdict (`status` = full test, or `retrieval_status`) differs between two configs.

    Only verdicts that were actually run on both sides are compared, so a retrieval-only verdict is
    never compared with a full one.
    """
    by = {(r["test"], r["config"]): r for r in rows}
    out = []
    for test in sorted({r["test"] for r in rows}):
        b, a = by.get((test, before)), by.get((test, after))
        if b and a and "not_run" not in (b[key], a[key]) and b[key] != a[key]:
            reasons = retrieval_reasons if key == "retrieval_status" else (lambda r: r["fails"])
            out.append({"test": test, "from": b[key], "to": a[key], "before_fails": reasons(b),
                        "after_fails": reasons(a)})
    return out


def summarise(rows: list[dict], tests: list[dict], source: str) -> dict:
    """Pass/fail counts per configuration and the tests that flipped."""
    def count(cfg: str, key: str) -> dict:
        rs = [r for r in rows if r["config"] == cfg and r[key] != "not_run"]
        return {"run": len(rs), "pass": sum(r[key] == "pass" for r in rs), "fail": sum(r[key] == "fail" for r in rs)}

    per_config = {cfg: {"retrieval_checks": count(cfg, "retrieval_status"), "full_tests": count(cfg, "status")}
                  for cfg in RETRIEVAL_CONFIGS}
    report = {
        "source": source, "date": date.today().isoformat(), "tests": len(tests),
        "note": ("Retrieval checks run for every config; answer checks only for " + ", ".join(ANSWER_CONFIGS)
                 + ". Fix parameters were set from docs-agent issues before any test was generated."),
        "per_config": per_config,
        # Rows are cached per (test, config), so a re-run reuses earlier answers instead of paying for new ones
        "answers_generated_on": sorted({r.get("generated_at", "before 2026-12-11 (not recorded)")
                                        for r in rows if r.get("answer") is not None}),
        "retrieval_flips_vs_baseline": {cfg: flips(rows, "baseline", cfg, "retrieval_status")
                                        for cfg in RETRIEVAL_CONFIGS[1:]},
        "full_test_flips_vs_baseline": {cfg: flips(rows, "baseline", cfg) for cfg in ANSWER_CONFIGS[1:]},
    }
    if source == "synthetic":
        report["status"] = "SYNTHETIC — not a headline result"
    return report


def retrieval_only(source: str) -> list[dict]:
    """Retrieval verdicts for every config, no LLM. Exit code stays 0: pass rate is tracked, not gated."""
    from app.rag.pipeline import CONFIGS, retrieve_for

    def no_answer(q, chunks):
        raise RuntimeError("answer step must not run in retrieval-only mode")

    tests = [t for t in yaml.safe_load((ROOT / "regression_tests" / source / "tests_v1.yaml").read_text(encoding="utf-8"))["tests"]
             if has_retrieval_checks(t)]
    rows = []
    for t in tests:
        lite = {k: v for k, v in t.items() if k not in ANSWER_KEYS}   # strip answer checks
        rows += [run_one(lite, cfg, lambda q, c: retrieve_for(q, CONFIGS[c]), no_answer) for cfg in RETRIEVAL_CONFIGS]
    for cfg in RETRIEVAL_CONFIGS:
        rs = [r for r in rows if r["config"] == cfg]
        print(f"{cfg:10s} retrieval checks passed: {sum(r['retrieval_status'] == 'pass' for r in rs)}/{len(rs)}")
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["synthetic", "human"], required=True)
    ap.add_argument("--retrieval-only", action="store_true",
                    help="skip answer generation (no LLM); prints results, writes no report")
    ap.add_argument("--cached-only", action="store_true",
                    help="write the full report from saved rows; fail instead of calling the LLM if a row is missing")
    args = ap.parse_args()
    if args.retrieval_only:
        retrieval_only(args.source)
        return
    from app.rag.pipeline import CONFIGS, retrieve_for
    if args.cached_only:
        def generate_answer(question, chunks):
            raise SystemExit("--cached-only: a saved row is missing and would need an LLM call; run without the flag")
    else:
        from app.rag.answer import generate_answer

    doc = yaml.safe_load((ROOT / "regression_tests" / args.source / "tests_v1.yaml").read_text(encoding="utf-8"))
    tests = doc["tests"]
    out_dir = ROOT / "results" / f"run_{date.today().isoformat()}"
    out_dir.mkdir(parents=True, exist_ok=True)
    # Raw rows (with generated answers) live outside the dated folder so a run resumed after midnight finds them.
    rows_path = ROOT / "data" / "processed" / f"phase6_rows_{args.source}_v1.jsonl"
    rows_path.parent.mkdir(parents=True, exist_ok=True)
    done = {}
    if rows_path.exists():   # resumable: answers cost API calls
        for line in rows_path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            done[(r["test"], r["config"])] = r
    from app.ratelimit import exit_if_rate_limited
    exit_if_rate_limited(lambda: _run_all(tests, done, rows_path, CONFIGS, retrieve_for, generate_answer),
                         f"python -m pipeline.run_tests --source {args.source}")
    report = summarise(list(done.values()), tests, args.source)
    (out_dir / f"phase6_{args.source}_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps(report["per_config"], indent=2))


def _run_all(tests, done, rows_path, CONFIGS, retrieve_for, generate_answer) -> None:
    with rows_path.open("a", encoding="utf-8") as f:
        for t in tests:
            for cfg in RETRIEVAL_CONFIGS:
                if (t["id"], cfg) in done:
                    continue
                row = run_one(t, cfg, lambda q, c: retrieve_for(q, CONFIGS[c]), generate_answer)
                done[(t["id"], cfg)] = row
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
            print(f"  {t['id']}: " + " ".join(f"{c}={done[(t['id'], c)]['status']}" for c in RETRIEVAL_CONFIGS), flush=True)


if __name__ == "__main__":
    main()
