"""Pseudonymise rater nicknames and flag personal details in human feedback, before any analysis.

Run after scripts/export_feedback.py (the export writes nicknames back, so run this after every export):
    python scripts/anonymise_feedback.py            # rewrite data/feedback/human/feedback.jsonl
    python scripts/anonymise_feedback.py --check    # change nothing; exit 1 if nicknames or flags remain
    python scripts/anonymise_feedback.py --share [--reviewed fb_0003,fb_0010]
        # write the copy that may be committed: data/feedback/human_anonymised/feedback.jsonl
    python scripts/anonymise_feedback.py --verify-shared   # used by the pre-push check

1. Nicknames -> rater_01, rater_02, ... in order of first appearance. The mapping is kept ONLY in
   data/feedback/human/rater_map.json, which is gitignored and blocked by the pre-push hook
   (Rishita's rule: the rater nickname mapping is never pushed). Re-running is stable: known nicknames
   keep their pseudonym, and pseudonyms already in the file are left alone.
2. Comments and edited answers are scanned for emails, links, phone numbers and @handles. They are
   only REPORTED, not edited: whether "@kubeflow" or a docs link is personal needs a human decision.
3. --share (Rishita, 2026-12-11: human feedback is committed only anonymised and with consent) writes a
   separate copy with only items whose rater ticked the consent box, whose rater field is a pseudonym (or
   empty), and that have no possible personal detail, unless Rishita checked the item by hand and listed
   it with --reviewed. Nicknames from the private map are also searched for inside the text.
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
SHARED_DIR = ROOT / "data" / "feedback" / "human_anonymised"   # relative to this script, like the hook
SHARED = SHARED_DIR / "feedback.jsonl"
REVIEWED = SHARED_DIR / "reviewed_by_hand.json"   # ids whose flags Rishita checked; holds no text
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


def personal_details(items, nicknames: list[str] = ()) -> list[tuple[str, str, str]]:
    """(item id, field, kind) for every possible personal detail found, including a known nickname."""
    found = []
    names = [re.compile(rf"(?<!\w){re.escape(n)}(?!\w)", re.IGNORECASE) for n in nicknames if len(n) >= 2]
    for item in items:
        for field in ("question", "comment", "edited_answer"):
            text = getattr(item, field) or ""
            for kind, pattern in PATTERNS.items():
                if pattern.search(text):
                    found.append((item.id, field, kind))
            if any(n.search(text) for n in names):
                found.append((item.id, field, "nickname"))
    return found


def shareable(items, nicknames: list[str], reviewed: set[str]) -> tuple[list, dict[str, list[str]]]:
    """Items that may be committed, and why each other item was left out."""
    flagged = {fid for fid, _, _ in personal_details(items, nicknames)} - reviewed
    keep, left_out = [], {}
    for item in items:
        why = []
        if item.source != "human":
            why.append("not human")
        if item.consent is not True:
            why.append("no consent")
        if item.rater and not PSEUDONYM.match(item.rater):
            why.append("rater not pseudonymised")
        if item.id in flagged:
            why.append("possible personal detail, not checked by hand")
        if why:
            left_out[item.id] = why
        else:
            keep.append(item)
    return keep, left_out


def verify_shared(items, nicknames: list[str], reviewed: set[str]) -> list[str]:
    """Problems in the committed copy (empty = fine). The pre-push check refuses to push otherwise."""
    _, left_out = shareable(items, nicknames, reviewed)
    return [f"{fid}: {', '.join(why)}" for fid, why in left_out.items()]


def load_reviewed() -> set[str]:
    return set(json.loads(REVIEWED.read_text(encoding="utf-8"))) if REVIEWED.exists() else set()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="report only; exit 1 if anything needs attention")
    ap.add_argument("--share", action="store_true", help="write the committable copy (consented, anonymised)")
    ap.add_argument("--reviewed", default="", help="comma-separated ids whose flags you checked by hand")
    ap.add_argument("--verify-shared", action="store_true", help="check the committed copy; exit 1 on problems")
    args = ap.parse_args()
    mapping = json.loads(MAP_FILE.read_text(encoding="utf-8")) if MAP_FILE.exists() else {}
    if args.verify_shared:
        if not SHARED.exists():
            return
        problems = verify_shared(read_jsonl(SHARED), list(mapping), load_reviewed())
        for p in problems:
            print(f"shared human feedback not allowed: {p}", file=sys.stderr)
        sys.exit(1 if problems else 0)
    if not FEEDBACK.exists():
        sys.exit(f"{FEEDBACK} not found: run scripts/export_feedback.py first")
    items = read_jsonl(FEEDBACK)
    if args.share:
        return share(items, mapping, args.reviewed)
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


def share(items, mapping: dict[str, str], reviewed_arg: str) -> None:
    if any(i.rater and not PSEUDONYM.match(i.rater) for i in items):
        sys.exit("Nicknames remain: run scripts/anonymise_feedback.py (without --share) first")
    reviewed = load_reviewed() | {x.strip() for x in reviewed_arg.split(",") if x.strip()}
    keep, left_out = shareable(items, list(mapping), reviewed)
    SHARED_DIR.mkdir(parents=True, exist_ok=True)
    write_jsonl(SHARED, keep)
    REVIEWED.write_text(json.dumps(sorted(reviewed), indent=2) + "\n", encoding="utf-8")
    for fid, why in left_out.items():
        print(f"left out {fid}: {', '.join(why)}")
    print(f"Wrote {len(keep)} of {len(items)} items to {SHARED} ({len(left_out)} left out). "
          f"Analysis still uses all consented items in {FEEDBACK}.")


if __name__ == "__main__":
    main()
