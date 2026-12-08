"""Remove synthetic feedback and everything computed from it (run when human data replaces it).

Run:  python scripts/purge_synthetic.py          # dry run: lists what would be deleted/edited
      python scripts/purge_synthetic.py --yes    # actually delete/edit
Then: python -m pytest tests/test_purge_synthetic.py and FINAL_RESULTS=1 python -m pytest tests/test_final_results_human_only.py

How synthetic artifacts are recognised (convention used by every script since 2026-12-08):
1. PATH: any file under data/, results/ or regression_tests/ whose path contains "synthetic"
   (a file name like units_synthetic_v1.jsonl or a folder like regression_tests/synthetic/). Deleted.
2. TABLE ROWS: rows marked "SYNTHETIC — not a headline result" in the TEXT_FILES below. Removed.
3. CONTENT: taxonomy.yaml labels with `discovered_from: synthetic` (re-run discovery on human data instead), and any other result file that still mentions synthetic items ("source": "synthetic", syn_0001-style ids,
   or the SYNTHETIC marker) is reported as a remnant. It is NOT auto-edited: a person must decide,
   so the purge fails loudly instead of silently leaving mixed results.

Kept on purpose: the generator code and prompts (app/feedback/synthetic.py, prompts/*/synthetic_*), which are
code, not data; and data/rag_answers/ (real RAG answers to LLM-written questions, not feedback).
"""

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCAN_DIRS = ("data", "results", "regression_tests")
# Files that report numbers. NOTES.md and AUDIT.md are process logs (they name synthetic items as history,
# report no results), so they are not scanned.
TEXT_FILES = ("README.md", "PROGRESS.md", "results/RESULTS_LOG.md", "taxonomy.yaml", "STUDY.md", "RESEARCH.md")
# Things the scan can't detect from text; printed on every run so a person checks them.
MANUAL_REVIEW = (
    ("STUDY.md", "Phase 2-3 sections quote synthetic numbers in prose: rewrite them with human results"),
    ("prompts/v2/decompose_system.txt", "tuned on synthetic pilot items syn_0001-0003 (and its examples echo "
                                        "syn_0003/syn_0061): re-check on the human dev set or use prompts/v3"),
)
MARKER = "SYNTHETIC — not a headline result"
CONTENT_PATTERNS = [re.compile(r'"source":\s*"synthetic"'), re.compile(r"\bsyn_\d{4}\b"), re.compile(re.escape(MARKER)),
                    re.compile(r"discovered_from:\s*synthetic")]  # labels discovered on synthetic data
TEXT_SUFFIXES = {".json", ".jsonl", ".md", ".yaml", ".yml", ".txt", ".csv"}


def synthetic_paths(root: Path) -> list[Path]:
    """Files whose path marks them as synthetic-derived."""
    found = []
    for d in SCAN_DIRS:
        base = root / d
        if base.exists():
            found += [p for p in base.rglob("*") if p.is_file() and "synthetic" in p.relative_to(root).as_posix().lower()]
    return sorted(found)


def strip_marked_rows(text: str) -> tuple[str, int]:
    """Remove markdown table rows that carry the SYNTHETIC marker."""
    kept, removed = [], 0
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("|") and MARKER in line:
            removed += 1
        else:
            kept.append(line)
    return "".join(kept), removed


def find_synthetic_remnants(root: Path) -> list[tuple[str, str]]:
    """Everything that still ties final results to synthetic data. Empty list = clean."""
    remnants = [(p.relative_to(root).as_posix(), "synthetic path") for p in synthetic_paths(root)]
    candidates = [root / f for f in TEXT_FILES]
    for d in SCAN_DIRS:
        if (root / d).exists():
            candidates += [p for p in (root / d).rglob("*") if p.is_file() and p.suffix in TEXT_SUFFIXES]
    for p in sorted(set(candidates)):
        if not p.exists() or "synthetic" in p.relative_to(root).as_posix().lower():
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        # The marker counts only in table rows: explanation text ("rows marked ... are synthetic") may mention it.
        table_rows = "\n".join(line for line in text.splitlines() if line.lstrip().startswith("|"))
        for pat in CONTENT_PATTERNS:
            haystack = table_rows if pat.pattern == re.escape(MARKER) else text
            if pat.search(haystack):
                remnants.append((p.relative_to(root).as_posix(), f"content matches {pat.pattern!r}"))
                break
    return remnants


def purge(root: Path, dry_run: bool = True) -> list[tuple[str, str]]:
    """Delete synthetic files, strip marked rows; return the remnants that still need a human decision."""
    for p in synthetic_paths(root):
        print(("would delete " if dry_run else "deleted ") + p.relative_to(root).as_posix())
        if not dry_run:
            p.unlink()
    for f in TEXT_FILES:
        p = root / f
        if p.exists():
            new_text, n = strip_marked_rows(p.read_text(encoding="utf-8"))
            if n:
                print(("would remove " if dry_run else "removed ") + f"{n} SYNTHETIC row(s) from {f}")
                if not dry_run:
                    p.write_text(new_text, encoding="utf-8")
    if dry_run:
        return []
    for d in SCAN_DIRS:  # tidy up folders the purge emptied
        for folder in sorted((root / d).rglob("*"), reverse=True) if (root / d).exists() else []:
            if folder.is_dir() and not any(folder.iterdir()) and "synthetic" in folder.name.lower():
                folder.rmdir()
    return find_synthetic_remnants(root)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--yes", action="store_true", help="really delete (default is a dry run)")
    args = ap.parse_args()
    remnants = purge(ROOT, dry_run=not args.yes)
    print_manual_review()
    if not args.yes:
        print("\nDry run only. Re-run with --yes to apply.")
        return
    if remnants:
        print("\nRemnants that need a manual decision:")
        for path, why in remnants:
            print(f"  {path}: {why}")
        sys.exit(1)
    print("\nClean: no synthetic data or synthetic-derived results remain.")


def print_manual_review() -> None:
    print("\nAlso check by hand (the scan can't see these):")
    for path, why in MANUAL_REVIEW:
        print(f"  {path}: {why}")


if __name__ == "__main__":
    main()
