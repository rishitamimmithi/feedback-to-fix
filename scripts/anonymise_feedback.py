"""Pseudonymise rater nicknames and flag personal details in human feedback, before any analysis.

Run after scripts/export_feedback.py (the export writes nicknames back, so run this after every export):
    python scripts/anonymise_feedback.py            # rewrite data/feedback/human/feedback.jsonl
    python scripts/anonymise_feedback.py --check    # change nothing; exit 1 if nicknames or flags remain

1. Nicknames -> rater_01, rater_02, ... in order of first appearance. The mapping is kept ONLY in
   data/feedback/human/rater_map.json, which is gitignored and blocked by the pre-push hook
   (Rishita's rule: the rater nickname mapping is never pushed). Re-running is stable: known nicknames
   keep their pseudonym, and pseudonyms already in the file are left alone.
2. Comments and edited answers are scanned for emails, links, phone numbers and @handles. They are
   only REPORTED, not edited: whether "@kubeflow" or a docs link is personal needs a human decision.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.feedback.load import HUMAN_DIR, read_jsonl, write_jsonl  # noqa: E402

FEEDBACK = HUMAN_DIR / "feedback.jsonl"
MAP_FILE = HUMAN_DIR / "rater_map.json"
PSEUDONYM = re.compile(r"^rater_\d{2,}$")
PATTERNS = {
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "link": re.compile(r"https?://\S+|www\.\S+"),
    "phone": re.compile(r"\+?\d[\d\s().-]{8,}\d"),
    "handle": re.compile(r"(?<![\w@])@[A-Za-z0-9_]{2,}"),
}


def pseudonymise(items, mapping: dict[str, str]) -> tuple[list, dict[str, str]]:
    mapping = dict(mapping)
    out = []
    for item in items:
        name = item.rater
        if name and not PSEUDONYM.match(name):
            key = name.strip().lower()
            if key not in mapping:
                mapping[key] = f"rater_{len(mapping) + 1:02d}"
            item = item.model_copy(update={"rater": mapping[key]})
        out.append(item)
    return out, mapping


def personal_details(items) -> list[tuple[str, str, str]]:
    """(item id, field, kind) for every possible personal detail found."""
    found = []
    for item in items:
        for field in ("comment", "edited_answer"):
            text = getattr(item, field) or ""
            for kind, pattern in PATTERNS.items():
                if pattern.search(text):
                    found.append((item.id, field, kind))
    return found


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="report only; exit 1 if anything needs attention")
    args = ap.parse_args()
    if not FEEDBACK.exists():
        sys.exit(f"{FEEDBACK} not found: run scripts/export_feedback.py first")
    items = read_jsonl(FEEDBACK)
    mapping = json.loads(MAP_FILE.read_text(encoding="utf-8")) if MAP_FILE.exists() else {}
    new_items, new_mapping = pseudonymise(items, mapping)
    flags = personal_details(new_items)
    changed = sum(a.rater != b.rater for a, b in zip(items, new_items))
    for fid, field, kind in flags:
        print(f"CHECK BY HAND: {fid} {field} may contain a {kind}")
    if args.check:
        print(f"{changed} nicknames not yet pseudonymised; {len(flags)} possible personal details")
        sys.exit(1 if changed or flags else 0)
    write_jsonl(FEEDBACK, new_items)
    MAP_FILE.write_text(json.dumps(new_mapping, indent=2) + "\n", encoding="utf-8")
    print(f"Pseudonymised {changed} items ({len(new_mapping)} raters); mapping in {MAP_FILE} (never pushed). "
          f"{len(flags)} possible personal details listed above.")


if __name__ == "__main__":
    main()
