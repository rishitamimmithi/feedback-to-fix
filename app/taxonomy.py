"""Load taxonomy.yaml and render it for prompts."""

from functools import lru_cache
from pathlib import Path

import yaml

TAXONOMY_PATH = Path(__file__).resolve().parents[1] / "taxonomy.yaml"


@lru_cache(maxsize=4)
def load_taxonomy(path: Path = TAXONOMY_PATH) -> dict:
    """Load taxonomy.yaml and check ids are unique and 'other' exists."""
    tax = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    ids = [label["id"] for label in tax["labels"]]
    if len(ids) != len(set(ids)) or "other" not in ids:
        raise ValueError("taxonomy needs unique ids and an 'other' label")
    return tax


def label_ids(tax: dict) -> list[str]:
    """All label ids of a taxonomy."""
    return [label["id"] for label in tax["labels"]]


def render_for_prompt(tax: dict) -> str:
    """One line per label: `id` (Level1 › level2): definition."""
    return "\n".join(f"- {l['id']} ({l['level1']} › {l['level2']}): {l['definition']}" for l in tax["labels"])
