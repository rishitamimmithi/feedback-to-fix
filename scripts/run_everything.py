"""Reproduce every number from scratch, in order, then write the main results table.

Run:  python scripts/run_everything.py --source human        # the real numbers (after human data exists)
      python scripts/run_everything.py --source synthetic    # development run, SYNTHETIC — not a headline result
      python scripts/run_everything.py --source human --dry-run   # list the steps only
      python scripts/run_everything.py --source synthetic --no-llm   # rebuild every development result from saved
                                                                     # outputs: no Groq call, no key (see SKIPPED_NO_LLM)

Steps that call the LLM are resumable (they skip items already done), so a run interrupted by the
free-plan daily limit can be continued by running this again. LLM outputs vary between runs even at
temperature 0, so exact numbers reproduce from the saved outputs, not from re-calling the API.
"""

import argparse
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
SYNTHETIC_BANNER = "SYNTHETIC — not a headline result"


# Steps --no-llm leaves out, with the reason. The results they produced are saved in the repo.
SKIPPED_NO_LLM = {
    "phase 3: decompose + classify": "its LLM calls are done (units file is committed); --no-llm only rewrites the report",
    "phase 5: discovery proposals": "naming clusters needs Groq; proposals are committed (results/run_2026-12-09/)",
    "phase 6: generate regression tests": "test generation needs Groq; the 6 tests are committed (regression_tests/synthetic/)",
}


def steps_no_llm(source: str) -> list[tuple[str, list[str]]]:
    """Every step that needs neither Groq nor new human data, so a fresh clone reproduces the dev results."""
    if source != "synthetic":
        raise SystemExit("--no-llm rebuilds the saved synthetic development results; human data needs the real run")
    return [
        ("build baseline index", [PY, "-m", "app.rag.index"]),
        ("build Fix C index", [PY, "-m", "app.rag.index", "--context-headers"]),
        ("unit tests", [PY, "-m", "pytest", "-q"]),
        ("retrieval diagnostic (dev questions)", [PY, "scripts/retrieval_diagnostic.py"]),
        ("fix diagnostic (44 questions)", [PY, "scripts/fix_diagnostic.py"]),
        ("Fix C investigation", [PY, "scripts/fixc_investigation.py"]),
        ("retrieval experiment (hybrid, reranker)", [PY, "scripts/retrieval_experiment.py"]),
        ("soft vs hard v1 filter", [PY, "scripts/version_filter_experiment.py", "--source", source]),
        ("answer and chunk checks", [PY, "scripts/answer_and_chunk_checks.py"]),
        ("style stats", [PY, "scripts/style_stats.py"]),
        ("phase 3 report from saved units", [PY, "-m", "pipeline.run_phase3", "--source", source, "--report-only"]),
        ("phase 6 report from saved rows", [PY, "-m", "pipeline.run_tests", "--source", source, "--cached-only"]),
    ]


def steps(source: str) -> list[tuple[str, list[str]]]:
    return [
        ("build baseline index", [PY, "-m", "app.rag.index"]),
        ("build Fix C index", [PY, "-m", "app.rag.index", "--context-headers"]),
        ("unit tests", [PY, "-m", "pytest", "-q"]),
        ("retrieval diagnostic (dev questions)", [PY, "scripts/retrieval_diagnostic.py"]),
        ("phase 3: decompose + classify", [PY, "-m", "pipeline.run_phase3", "--source", source]),
        ("phase 5: discovery proposals", [PY, "-m", "pipeline.discover", "propose", "--source", source]),
        ("phase 6: generate regression tests", [PY, "-m", "pipeline.testgen", "--source", source]),
        ("phase 6: run tests on all configs", [PY, "-m", "pipeline.run_tests", "--source", source]),
    ]


def main_table(source: str, run_dir: Path) -> str:
    """Markdown table from the report files of this run. Missing reports are shown as 'not run'."""
    def load(name: str) -> dict | None:
        p = run_dir / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    rows = []
    p3 = load(f"phase3_{source}_report.json")
    if p3:
        rows.append(("Atomic units / feedback items", f"{p3['units']} / {p3['items']}"))
        rows.append(("Invalid JSON on first try (decompose)", f"{p3['json_validity']['decompose']['invalid_first_try_rate']:.1%}"))
        agree = p3["setup_agreement"]
        rows.append(("Zero- vs few-shot agreement (stability, not accuracy)",
                     f"{agree['percent']}% (κ = {agree['cohen_kappa']}, n = {agree['n']})"))
    p6 = load(f"phase6_{source}_report.json")
    if p6:
        for cfg, v in p6["per_config"].items():
            r, f = v["retrieval_checks"], v["full_tests"]
            full = f"{f['pass']}/{f['run']}" if f["run"] else "not run"
            rows.append((f"Regression tests passed: {cfg}", f"retrieval {r['pass']}/{r['run']} · full {full}"))
    lines = [f"# Main table ({source}, {run_dir.name})", ""]
    if source == "synthetic":
        lines += [f"**{SYNTHETIC_BANNER}.**", ""]
    lines += ["| Metric | Value |", "|---|---|"] + [f"| {m} | {v} |" for m, v in rows] if rows else ["No reports found."]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["human", "synthetic"], required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-llm", action="store_true",
                    help="rebuild the saved synthetic dev results only: no Groq calls, no API key")
    args = ap.parse_args()
    plan = steps_no_llm(args.source) if args.no_llm else steps(args.source)
    for name, cmd in plan:
        print(f"==> {name}: {' '.join(cmd[1:])}", flush=True)
        if not args.dry_run:
            subprocess.run(cmd, cwd=ROOT, check=True)   # stop at the first failing step
    if args.dry_run:
        return
    run_dir = ROOT / "results" / f"run_{date.today().isoformat()}"
    out = run_dir / f"main_table_{args.source}.md"
    table = main_table(args.source, run_dir)
    if args.no_llm:
        table += "\nSkipped with --no-llm (results already saved in the repo):\n" + "".join(
            f"- {n}: {why}\n" for n, why in SKIPPED_NO_LLM.items())
    out.write_text(table, encoding="utf-8")
    print(out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
