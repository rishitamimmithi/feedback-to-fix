"""Measure each Phase 6 fix on the known retrieval bugs, deterministically (no LLM).

Run:  python scripts/fix_diagnostic.py

Questions: the version-neutral, in-scope questions of data/questions/questions_v1.jsonl, NOT the 20 dev
questions used to first observe the bugs. Fix parameters were set from docs-agent issues beforehand.
Writes results/run_<date>/fix_diagnostic.json.
"""

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.rag.fixes import is_lead_in, next_chunk_id  # noqa: E402
from app.rag.pipeline import CONFIGS, _collection, retrieve_for  # noqa: E402

QUESTIONS = ROOT / "data" / "questions" / "questions_v1.jsonl"


def neutral_questions(path: Path = QUESTIONS) -> list[str]:
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    return [r["question"] for r in rows if r["version_hint"] == "neutral" and r["scope"] == "in"]


def measure(chunks) -> dict:
    ids = {c.id for c in chunks}
    return {
        "top1_v1": chunks[0].metadata["version"] == "v1-legacy" if chunks else False,
        "v1_slots": sum(c.metadata["version"] == "v1-legacy" for c in chunks),
        "slots": len(chunks),
        "orphan_lead_in": any(is_lead_in(c) and c.metadata.get("next_is_code") and next_chunk_id(c.id) not in ids
                              for c in chunks),
        "has_code": any(c.metadata["kind"] == "code" for c in chunks),
    }


def annotate_next_is_code(chunks, collection) -> None:
    """Mark lead-ins whose next chunk on the page is code (needed for the orphan metric)."""
    for c in chunks:
        if is_lead_in(c):
            nxt = collection.get(ids=[next_chunk_id(c.id)])
            c.metadata["next_is_code"] = bool(nxt["ids"]) and nxt["metadatas"][0]["kind"] == "code"


def summarise(per_q: list[dict]) -> dict:
    n = len(per_q)
    return {"n": n, "top1_v1": sum(p["top1_v1"] for p in per_q),
            "v1_slots": sum(p["v1_slots"] for p in per_q), "slots": sum(p["slots"] for p in per_q),
            "questions_with_orphan_lead_in": sum(p["orphan_lead_in"] for p in per_q),
            "questions_with_code_chunk": sum(p["has_code"] for p in per_q)}


def main() -> None:
    questions = neutral_questions()
    report = {"run_date": date.today().isoformat(), "questions_file": str(QUESTIONS.relative_to(ROOT)),
              "question_filter": "version_hint=neutral, scope=in (scope labels written by Claude, unverified)",
              "configs": {}}
    for name, cfg in CONFIGS.items():
        per_q = []
        for q in questions:
            chunks = retrieve_for(q, cfg)
            annotate_next_is_code(chunks, _collection(cfg.collection))
            per_q.append(measure(chunks))
        report["configs"][name] = summarise(per_q)
        s = report["configs"][name]
        print(f"{name:9s} v1 top-1 {s['top1_v1']}/{s['n']} · v1 slots {s['v1_slots']}/{s['slots']} · "
              f"orphan lead-ins {s['questions_with_orphan_lead_in']}/{s['n']} · code retrieved {s['questions_with_code_chunk']}/{s['n']}")
    out = ROOT / "results" / f"run_{date.today().isoformat()}" / "fix_diagnostic.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
