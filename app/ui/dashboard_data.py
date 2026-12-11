"""Data for the dashboard, read from result files only (no API, no LLM). Pure functions so they're testable."""

import json
from collections import Counter
from pathlib import Path

from app.data_guard import check_not_quarantined

ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC_BANNER = "SYNTHETIC — not a headline result"


def read_jsonl(path: Path) -> list[dict]:
    """Read a JSONL result file; an empty list if it doesn't exist."""
    check_not_quarantined(str(path))
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def theme_counts(unit_records: list[dict]) -> list[dict]:
    """Problem units per taxonomy label, most common first (praise excluded: it isn't a theme to fix)."""
    c = Counter(u["label"] for r in unit_records for u in (r.get("units") or [])
                if u.get("label") and u["label"] != "praise" and u.get("polarity") == "problem")
    return [{"label": k, "units": v} for k, v in c.most_common()]


def feedback_per_day(items: list[dict]) -> list[dict]:
    """Feedback items and negative ratings per day (from created_at)."""
    days: dict[str, Counter] = {}
    for it in items:
        d = it["created_at"][:10]
        days.setdefault(d, Counter())["items"] += 1
        days[d]["negative"] += it["rating"] == -1
    return [{"day": d, "items": c["items"], "negative": c["negative"]} for d, c in sorted(days.items())]


def pass_rates(results_dir: Path, source: str) -> list[dict]:
    """Regression pass rate per run and config, so the trend is visible across runs (not a 100% gate)."""
    out = []
    for report in sorted(results_dir.glob(f"run_*/phase6_{source}_report.json")):
        rep = json.loads(report.read_text(encoding="utf-8"))
        for cfg, v in rep["per_config"].items():
            for kind in ("retrieval_checks", "full_tests"):
                if v[kind]["run"]:
                    out.append({"run": report.parent.name.removeprefix("run_"), "config": cfg, "kind": kind,
                                "pass_rate": round(v[kind]["pass"] / v[kind]["run"], 3), "n": v[kind]["run"]})
    return out


def load_all(source: str, root: Path = ROOT) -> dict:
    """Everything the dashboard shows for one source ('human' or 'synthetic')."""
    feedback_file = root / "data" / "feedback" / source / ("synthetic_v1.jsonl" if source == "synthetic" else "feedback.jsonl")
    return {
        "banner": SYNTHETIC_BANNER if source == "synthetic" else None,
        "themes": theme_counts(read_jsonl(root / "data" / "processed" / f"units_{source}_v1.jsonl")),
        "per_day": feedback_per_day(read_jsonl(feedback_file)),
        "pass_rates": pass_rates(root / "results", source),
    }
