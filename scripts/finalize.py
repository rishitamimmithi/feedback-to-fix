"""The human run as a short command sequence: from collected feedback to the filled README table.

    python scripts/finalize.py --list                       # the whole sequence, with the steps only you can do
    python scripts/finalize.py prepare [--purge]            # export, anonymise, share copy, (purge), Phase 3, split
    #   YOU: label the units:  python scripts/label_units.py --source human
    python scripts/finalize.py dev                          # dev evaluation (both setups) + what to check
    python scripts/finalize.py heldout                      # frozen prompts: held-out evaluation, ONCE (refuses a second time)
    python scripts/finalize.py readme                       # fill the README table (safe to repeat)
    python scripts/finalize.py discover                     # Phase 5 proposals
    #   YOU: set accept/reject in results/run_<date>/phase5_proposals_human.yaml
    python scripts/finalize.py tests                        # apply decisions, Phase 6 tests, final checks, README table

Options: --units-file F (after a --reclassify, pass the same file to every stage), --dry-run (print only).
Stops at the first failing command. Exit code 2 is passed on: it means the Groq limit, run the same stage again later (it resumes).
Purging synthetic data deletes files, so it only runs with an explicit --purge. Nothing here pushes or posts.
"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
MIN_ITEMS = 100   # Phase 2 done criterion (CLAUDE.md §8)

STAGES = ("prepare", "dev", "heldout", "readme", "discover", "tests")

AFTER = {
    "prepare": "YOU: read the 'left out' lines above; for flags you checked by hand re-run with --reviewed fb_0007,...\n"
               "     Then label every unit (dev first):  python scripts/label_units.py --source human\n"
               "     and commit data/feedback/human_anonymised/ if you want it in the repo.",
    "dev": "YOU: read the dev numbers and the checks listed in HUMAN_RUN.md (Day 3, step 4). Choose the setup; if you\n"
           "     change the classifier prompt, run --reclassify and pass --units-file to every later stage. Then FREEZE\n"
           "     the prompts (commit) before `heldout`: held-out is looked at once.",
    "heldout": "Held-out looked at (logged). Do not re-run to improve it. Now run the `readme` stage.",
    "readme": "README table rewritten from the human result files; check it, then commit.",
    "discover": "YOU: open results/run_<date>/phase5_proposals_human.yaml and set decision: accept|reject for every proposal\n"
                "     (accept needs label_id_if_accepted). Then run the `tests` stage.",
    "tests": "Done. Skim the human result JSONs you will commit (numbers and ids, not comments), then run the pre-push\n"
             "     check and push. Raw human data, gold labels and human-derived texts stay local.",
}


def proposals_file(root: Path | None = None) -> Path | None:
    """The newest Phase 5 proposals file for human data (run folders are dated, so name order is date order)."""
    found = sorted(((root or ROOT) / "results").glob("run_*/phase5_proposals_human*.yaml"))
    return found[-1] if found else None


def units_args(units_file: str | None) -> list[str]:
    return ["--units-file", units_file] if units_file else []


def plan(stage: str, units_file: str | None = None, purge: bool = False,
         reviewed: str | None = None) -> list[tuple[str, list[str]]]:
    """The commands of one stage, in order. Pure: nothing runs here (so it can be tested)."""
    u = units_args(units_file)
    m = [PY, "-m"]
    if stage == "prepare":
        steps = [("export feedback from the database", [PY, "scripts/export_feedback.py"]),
                 ("pseudonymise raters", [PY, "scripts/anonymise_feedback.py"]),
                 ("write the committable anonymised copy (lists items left out: no consent / CHECK BY HAND)",
                  [PY, "scripts/anonymise_feedback.py", "--share"] + (["--reviewed", reviewed] if reviewed else [])),
                 ("pre-push safety check", ["bash", "scripts/check_before_push.sh"])]
        if purge:
            steps += [("DELETE synthetic files and rows (your explicit --purge)", [PY, "scripts/purge_synthetic.py", "--yes"])]
        steps += [("Phase 3 on human feedback (Groq, resumable)", m + ["pipeline.run_phase3", "--source", "human"]),
                  ("freeze the dev / held-out split BEFORE labelling", m + ["pipeline.split", "--source", "human"])]
        return steps
    if stage == "dev":
        return [("dev evaluation (as often as you like)", m + ["pipeline.evaluate", "--source", "human", "--side", "dev"] + u)]
    if stage == "heldout":
        return [("held-out evaluation, ONCE (logged)", m + ["pipeline.evaluate", "--source", "human", "--side", "heldout", "--final"] + u)]
    if stage == "readme":
        return [("fill the README table from the human result files", [PY, "scripts/fill_readme_tables.py"])]
    if stage == "discover":
        return [("Phase 5: propose new categories (Groq)", m + ["pipeline.discover", "propose", "--source", "human"] + u)]
    if stage == "tests":
        found = proposals_file()
        return [("apply your accept/reject decisions (new taxonomy version only if you accepted one)",
                 m + ["pipeline.discover", "apply", str(found.relative_to(ROOT)) if found else "<proposals file>"]),
                ("Phase 6: generate regression tests (Groq)", m + ["pipeline.testgen", "--source", "human", "--max-questions", "30"] + u),
                ("Phase 6: run them on baseline and fixes (Groq)", m + ["pipeline.run_tests", "--source", "human"]),
                ("proof that no synthetic data is in the final results",
                 ["env", "FINAL_RESULTS=1", PY, "-m", "pytest", "-q", "tests/test_final_results_human_only.py"]),
                ("whole test suite", [PY, "-m", "pytest", "-q"]),
                ("fill the README table from the human result files", [PY, "scripts/fill_readme_tables.py"])]
    raise ValueError(f"unknown stage {stage!r}")


def preflight(stage: str) -> str | None:
    """A reason to stop before running the stage, or None."""
    sys.path.insert(0, str(ROOT))
    if stage == "prepare":
        from app.feedback.load import load_human
        try:
            n = len(load_human())
        except FileNotFoundError:
            n = 0
        # the export step creates the file, so only warn when an old export is already larger than the target
        return None if n == 0 or n >= MIN_ITEMS else f"only {n} consented human items in the last export (target {MIN_ITEMS}); collect more or re-export"
    if stage == "tests":
        import yaml
        found = proposals_file()
        if found is None:
            return "no Phase 5 proposals yet: run the `discover` stage first"
        pending = [p["proposal_id"] for p in yaml.safe_load(found.read_text(encoding="utf-8"))["proposals"]
                   if p["decision"] not in ("accept", "reject")]
        if pending:
            return f"{found.name}: set decision to accept or reject for {', '.join(pending)}"
    if stage == "heldout":
        log = ROOT / "results" / "heldout_access_log.jsonl"
        if log.exists() and log.read_text().strip():
            return ("held-out was already looked at (results/heldout_access_log.jsonl). Looking again to improve the "
                    "number is tuning on the test set")
    if stage in ("dev", "heldout"):
        from pipeline.gold import gold_path
        if not gold_path("human").exists():
            return "no gold labels yet: run `python scripts/label_units.py --source human` first"
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", nargs="?", choices=STAGES)
    ap.add_argument("--list", action="store_true", help="print every stage and the steps only you can do")
    ap.add_argument("--units-file")
    ap.add_argument("--purge", action="store_true", help="prepare: also delete synthetic data (asks nothing more)")
    ap.add_argument("--reviewed", help="prepare: ids whose CHECK BY HAND flag you checked, e.g. fb_0007,fb_0012")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.list or not args.stage:
        for stage in STAGES:
            print(f"\n[{stage}]")
            for name, cmd in plan(stage, args.units_file, purge=(stage == "prepare")):
                print(f"  - {name}: {' '.join(cmd[1:] if cmd[0] == PY else cmd)}")
            print(f"  {AFTER[stage]}")
        return
    if not args.dry_run:
        problem = preflight(args.stage)
        if problem:
            sys.exit(f"stop: {problem}")
    for name, cmd in plan(args.stage, args.units_file, args.purge, args.reviewed):
        print(f"==> {name}: {' '.join(cmd)}", flush=True)
        if args.dry_run:
            continue
        rc = subprocess.run(cmd, cwd=ROOT).returncode
        if rc == 1 and "purge_synthetic.py" in " ".join(cmd):
            # the purge reports leftovers that need a human look (ids quoted in docs); the files are already deleted
            print("purge: manual review needed (see above). Fix those mentions, then run `prepare` again WITHOUT --purge.")
            sys.exit(1)
        if rc == 2:
            print("Groq limit reached: run the same stage again later; finished work is kept.")
        if rc:
            sys.exit(rc)
    print(f"\n{AFTER[args.stage]}")


if __name__ == "__main__":
    main()
