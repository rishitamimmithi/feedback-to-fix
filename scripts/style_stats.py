"""Compare the writing style of human vs synthetic feedback (no LLM).

Run:  python scripts/style_stats.py
LLM-simulated users write longer, more polite, more structured text than real users
(RealUserSim, arXiv 2605.20204). These numbers show how big that gap is in our data.
"""

import json
import statistics
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.feedback.load import HUMAN_DIR, SYNTHETIC_DIR, load_feedback  # noqa: E402


def style_stats(items) -> dict:
    comments = [i.comment for i in items if i.comment]
    lengths = [len(c) for c in comments]
    pct = lambda n, d: round(100 * n / d, 1) if d else None  # noqa: E731
    ratings = Counter(i.rating for i in items)
    return {
        "n_items": len(items),
        "pct_with_comment": pct(len(comments), len(items)),
        "comment_chars_median": statistics.median(lengths) if lengths else None,
        "comment_chars_mean": round(statistics.mean(lengths), 1) if lengths else None,
        "pct_comments_with_please": pct(sum("please" in c.lower() for c in comments), len(comments)),
        "pct_comments_multiline": pct(sum("\n" in c.strip() for c in comments), len(comments)),
        "pct_comments_all_lowercase": pct(sum(c == c.lower() for c in comments), len(comments)),
        "pct_with_edited_answer": pct(sum(bool(i.edited_answer) for i in items), len(items)),
        "ratings": {str(r): ratings.get(r, 0) for r in (-1, 0, 1)},
    }


def main() -> None:
    # One file per source, named after it: anything synthetic-derived must have "synthetic"
    # in its path so scripts/purge_synthetic.py can find and delete it later.
    out_dir = ROOT / "results" / f"run_{date.today().isoformat()}"
    out_dir.mkdir(parents=True, exist_ok=True)
    for source, folder in (("human", HUMAN_DIR), ("synthetic", SYNTHETIC_DIR)):
        files = sorted(folder.glob("*.jsonl"))
        if not files:
            print(f"{source}: no data yet")
            continue
        report = {"run_date": date.today().isoformat(), "source": source,
                  **style_stats(load_feedback(files, source))}
        (out_dir / f"style_stats_{source}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
