"""Which file of LLM units (Phase 3 output) a later step reads.

Default: data/processed/units_<source>_v1.jsonl. After `run_phase3 --reclassify`, pass the
re-classified file (e.g. units_human_v1_classifyv2.jsonl) to evaluate, discover and testgen alike,
so every later phase uses the SAME frozen classifier.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"


def units_path(source: str, units_file: str | None = None, root: Path | None = None) -> Path:
    """Path of a saved units file; refuses a file from another source."""
    path = (root or ROOT) / "data" / "processed" / (units_file or f"units_{source}_v1.jsonl")
    if not path.name.startswith(f"units_{source}_"):
        raise SystemExit(f"{path.name} is not a {source} units file")
    return path


def load_units(source: str, units_file: str | None = None, root: Path | None = None) -> list[dict]:
    """Load the saved Phase 3 records of a source."""
    path = units_path(source, units_file, root)
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def variant(source: str, units_file: str | None) -> str:
    """'' for the default file, else e.g. '_v1_classifyv2': used to name outputs and caches."""
    return "" if units_file is None else "_" + Path(units_file).stem.replace(f"units_{source}", "").lstrip("_")
