"""The only way analysis code should read feedback files.

Every path goes through the quarantine guard (never loads test data such as
e2e_smoke_NOT_HUMAN.db exports), every line is validated against FeedbackItem,
and the caller says which source it expects, so synthetic items can't slip in silently.
"""

import json
from pathlib import Path

from app.data_guard import check_not_quarantined
from app.feedback.schema import FeedbackItem

ROOT = Path(__file__).resolve().parents[2]
HUMAN_DIR = ROOT / "data" / "feedback" / "human"
SYNTHETIC_DIR = ROOT / "data" / "feedback" / "synthetic"


def read_jsonl(path: Path) -> list[FeedbackItem]:
    """Read validated feedback items from a JSONL file."""
    check_not_quarantined(str(path))
    with open(path, encoding="utf-8") as f:
        return [FeedbackItem.model_validate_json(line) for line in f if line.strip()]


def write_jsonl(path: Path, items: list[FeedbackItem]) -> None:
    """Write feedback items to a JSONL file, creating the folder."""
    check_not_quarantined(str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for item in items:
            f.write(item.model_dump_json() + "\n")


def load_feedback(paths: list[Path], expected_source: str) -> list[FeedbackItem]:
    """Load items and fail loudly if any item's source differs from expected_source."""
    items = [item for p in paths for item in read_jsonl(Path(p))]
    wrong = [i.id for i in items if i.source != expected_source]
    if wrong:
        raise ValueError(f"Expected only {expected_source!r} items, found others: {wrong[:5]}")
    ids = [i.id for i in items]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate feedback ids across files")
    return items


def load_human() -> list[FeedbackItem]:
    """Human items whose rater agreed to the consent note; nothing else is analysed or sent to an LLM."""
    return [i for i in load_feedback(sorted(HUMAN_DIR.glob("*.jsonl")), "human") if i.consent is True]


def load_synthetic() -> list[FeedbackItem]:
    """All synthetic feedback items (development data only)."""
    return load_feedback(sorted(SYNTHETIC_DIR.glob("*.jsonl")), "synthetic")
