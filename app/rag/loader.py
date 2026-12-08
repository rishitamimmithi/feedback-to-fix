"""Load the docs snapshot (data/docs_snapshot) as a list of page dicts."""

import json
from pathlib import Path

SNAPSHOT_DIR = Path(__file__).resolve().parents[2] / "data" / "docs_snapshot"


def load_pages(snapshot_dir: Path = SNAPSHOT_DIR) -> list[dict]:
    """Read manifest.jsonl and attach each page's raw markdown as `text`.

    Each dict has: path, section, version, title, bytes, text.
    """
    pages = []
    with open(Path(snapshot_dir) / "manifest.jsonl", encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            row["text"] = (Path(snapshot_dir) / row["path"]).read_text(encoding="utf-8")
            pages.append(row)
    return pages
