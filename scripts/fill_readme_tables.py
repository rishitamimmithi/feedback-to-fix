"""Fill the README's headline results table from the HUMAN result files. Nothing is typed by hand.

Run:  python scripts/fill_readme_tables.py                       # rewrite the block between the markers in README.md
      python scripts/fill_readme_tables.py --setup zero_shot     # report the other classifier setup
      python scripts/fill_readme_tables.py --print               # show the table, change nothing

Reads (newest file of each kind under results/run_*/): phase4_human_heldout*.json, phase3_human_report.json,
phase5_proposals_human*.yaml, phase6_human_report.json, and results/heldout_access_log.jsonl.
Anything missing is shown as "pending human run". Refuses any input whose "source" is not exactly "human", so a synthetic
number can't end up in the headline table. Every row names its file and date (CLAUDE.md §13 rule 1).
"""

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
START, END = "<!-- HUMAN_RESULTS:START -->", "<!-- HUMAN_RESULTS:END -->"
PENDING = "pending human run"


def latest(pattern: str, root: Path = ROOT) -> Path | None:
    """Newest file matching results/run_*/<pattern>; run folders are dated, so name order is date order."""
    found = sorted((root / "results").glob(f"run_*/{pattern}"))
    return found[-1] if found else None


def load(path: Path | None):
    if path is None:
        return None
    text = path.read_text(encoding="utf-8")
    return yaml.safe_load(text) if path.suffix in (".yaml", ".yml") else json.loads(text)


def refuse_non_human(doc: dict | None, path: Path | None) -> None:
    if doc and (doc.get("source") != "human" or "SYNTHETIC" in str(doc.get("status", ""))):
        raise SystemExit(f"{path}: not human data (source={doc.get('source')!r}, status={doc.get('status')!r}); refusing")


def pct(x: float | None) -> str:
    return PENDING if x is None else f"{x * 100:.1f}%"


def ci(interval: list[float] | None, as_percent: bool = True) -> str:
    if not interval:
        return "CI n/a"
    lo, hi = interval
    return f"95% CI {lo * 100:.1f}–{hi * 100:.1f}%" if as_percent else f"95% CI {lo:.2f}–{hi:.2f}"


def where(path: Path | None, root: Path = ROOT) -> str:
    return f"`{path.relative_to(root)}`" if path else "—"


def classifier_rows(heldout: dict | None, path: Path | None, setup: str, root: Path = ROOT) -> list[tuple[str, str, str]]:
    if not heldout:
        return [(m, PENDING, "—") for m in ("Held-out problem-label accuracy / κ", "Majority-class baseline",
                                            "Accuracy minus baseline", "Praise agreement (reported separately)",
                                            "Decomposition precision / recall")]
    s = heldout["setups"][setup]
    h = s["headline_problem_labels"]
    c = h["ci95_question_bootstrap"]
    src = f"{where(path, root)} ({heldout['report_date']}, {setup.replace('_', '-')})"
    small = " **small sample (n < 100)**" if h.get("small_sample") else ""
    base = h["majority_baseline"] or {"label": "n/a", "accuracy": None}
    praise = s["praise"]
    kappa_text = "n/a" if h["cohen_kappa"] is None else h["cohen_kappa"]
    dec = heldout.get("decomposition", {})
    return [
        ("Held-out problem-label accuracy / κ",
         f"{pct(h['accuracy'])} ({ci(c['accuracy'])}) / κ = {kappa_text} ({ci(c['cohen_kappa'], False)}); "
         f"n = {h['n']} units from {h['questions']} questions{small}", src),
        ("Majority-class baseline", f"{pct(base['accuracy'])} (always `{base['label']}`, chosen on dev; "
                                    f"{ci(c['majority_baseline_accuracy'])})", src),
        ("Accuracy minus baseline", ci(c["accuracy_minus_baseline"]), src),
        ("Praise agreement (reported separately)",
         f"recall {pct(praise['recall'])}, precision {pct(praise['precision'])} "
         f"({praise['gold_praise']} gold / {praise['predicted_praise']} predicted praise units)", src),
        ("Decomposition precision / recall",
         f"{pct(dec.get('precision'))} / {pct(dec.get('recall'))} ({dec.get('units_reviewed', 0)} units, "
         f"{dec.get('items_finished', 0)} items; held-out side)", src),
    ]


def discovery_row(proposals: dict | None, path: Path | None, root: Path = ROOT) -> tuple[str, str, str]:
    name = "Discovery: new categories proposed / accepted"
    if not proposals:
        return name, PENDING, "—"
    ps = proposals["proposals"]
    accepted = [p for p in ps if p["decision"] == "accept"]
    pending = sum(p["decision"] == "pending" for p in ps)
    note = f" ({pending} still pending: decide before reporting)" if pending else ""
    return name, f"proposed {len(ps)}, accepted {len(accepted)}{note}", f"{where(path, root)} ({proposals['created']})"


def tests_row(report: dict | None, path: Path | None, root: Path = ROOT) -> tuple[str, str, str]:
    name = "Regression tests: generated / failing on baseline / fixed by A+B+C"
    if not report:
        return name, PENDING, "—"
    base = report["per_config"]["baseline"]["full_tests"]
    fixed = [f for f in report["full_test_flips_vs_baseline"].get("fix_abc", []) if f["to"] == "pass"]
    return (name, f"{report['tests']} / {base['fail']} of {base['run']} run / {len(fixed)}", f"{where(path, root)} ({report['date']})")


def render(rows: list[tuple[str, str, str]], today: str) -> str:
    lines = [f"_Filled by `scripts/fill_readme_tables.py` on {today} from the files named in each row; do not edit by hand._", "",
             "| Result | Value | Source (file, run date) |", "|---|---|---|"]
    lines += [f"| {a} | {b} | {c} |" for a, b, c in rows]
    return "\n".join(lines)


def build(root: Path, setup: str, today: str) -> str:
    heldout_path = latest("phase4_human_heldout*.json", root)
    p3_path = latest("phase3_human_report.json", root)
    p5_path = latest("phase5_proposals_human*.yaml", root)
    p6_path = latest("phase6_human_report.json", root)
    docs = {p: load(p) for p in (heldout_path, p3_path, p5_path, p6_path)}
    for p, d in docs.items():
        refuse_non_human(d, p)
    heldout, p3, p5, p6 = (docs[p] for p in (heldout_path, p3_path, p5_path, p6_path))
    if heldout and heldout.get("side") != "heldout":
        raise SystemExit(f"{heldout_path}: side is {heldout.get('side')!r}, not 'heldout'; refusing")
    rows = classifier_rows(heldout, heldout_path, setup, root)
    rows.append(("Feedback items → atomic units (Phase 3)",
                 f"{p3['items']} → {p3['units']}; invalid JSON on first try (decompose) "
                 f"{pct(p3['json_validity']['decompose']['invalid_first_try_rate'])}" if p3 else PENDING,
                 f"{where(p3_path, root)} ({p3_path.parent.name.removeprefix('run_')})" if p3 else "—"))
    rows += [discovery_row(p5, p5_path, root), tests_row(p6, p6_path, root)]
    log = root / "results" / "heldout_access_log.jsonl"
    looks = len([l for l in log.read_text().splitlines() if l.strip()]) if log.exists() else None
    rows.append(("Held-out set looked at (times)", PENDING if looks is None else str(looks),
                 "`results/heldout_access_log.jsonl`" if looks is not None else "—"))
    return render(rows, today)


def replace_block(readme: str, table: str) -> str:
    if START not in readme or END not in readme:
        raise SystemExit(f"README.md needs the markers {START} and {END}")
    return re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: f"{START}\n{table}\n{END}", readme, flags=re.S)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--setup", choices=["few_shot", "zero_shot"], default="few_shot")
    ap.add_argument("--print", action="store_true", dest="show")
    args = ap.parse_args()
    from datetime import date
    table = build(ROOT, args.setup, date.today().isoformat())
    if args.show:
        print(table)
        return
    README.write_text(replace_block(README.read_text(encoding="utf-8"), table), encoding="utf-8")
    print(table)


if __name__ == "__main__":
    sys.exit(main())
