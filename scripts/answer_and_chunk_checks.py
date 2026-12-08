"""Recompute three numbers that were first counted by hand (independent review, finding 10). No LLM.

Run:  python scripts/answer_and_chunk_checks.py

1. Short lead-in chunks in the baseline index: prose chunks ending in ":" with <= 80 characters,
   counted two ways (body only, and with the heading line the chunker prepends).
2. Refusals in the saved RAG answers (data/rag_answers/answers_v1.jsonl), split by the questions'
   scope hint (in / out of the corpus), using app.textnorm.is_refusal (Unicode-normalised).
Writes results/run_<date>/answer_and_chunk_checks.json.
"""

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.rag.chunker import chunk_pages  # noqa: E402
from app.rag.loader import load_pages  # noqa: E402
from app.textnorm import is_refusal  # noqa: E402

SHORT = 80


def body(chunk) -> str:
    """Chunk text without the heading line the baseline chunker puts in front of prose."""
    if chunk.heading and chunk.text.startswith(chunk.heading + "\n"):
        return chunk.text[len(chunk.heading) + 1:]
    return chunk.text


def short_lead_ins(chunks) -> dict:
    prose = [c for c in chunks if c.kind == "prose"]
    ends = [c for c in prose if c.text.rstrip().endswith(":")]
    return {"prose_chunks": len(prose), "prose_ending_in_colon": len(ends),
            f"body_le_{SHORT}_chars": sum(len(body(c).strip()) <= SHORT for c in ends),
            f"with_heading_le_{SHORT}_chars": sum(len(c.text.strip()) <= SHORT for c in ends)}


def refusals(answers: list[dict], questions: dict[str, dict]) -> dict:
    out = {}
    for scope in ("in", "out"):
        rows = [a for a in answers if questions[a["question_id"]]["scope"] == scope]
        out[scope] = {"answers": len(rows), "refusals": sum(is_refusal(a["answer"]) for a in rows),
                      "refused_ids": [a["question_id"] for a in rows if is_refusal(a["answer"])]}
    return out


def main() -> None:
    questions = {q["id"]: q for q in map(json.loads, (ROOT / "data/questions/questions_v1.jsonl").read_text().splitlines())}
    answers = [json.loads(l) for l in (ROOT / "data/rag_answers/answers_v1.jsonl").read_text().splitlines() if l.strip()]
    report = {"run_date": date.today().isoformat(),
              "short_lead_ins": short_lead_ins(chunk_pages(load_pages())),
              "refusals_by_scope": refusals(answers, questions),
              "notes": "Scope labels are unverified LLM hints, so in-scope refusals are an upper bound on false refusals."}
    out = ROOT / "results" / f"run_{date.today().isoformat()}" / "answer_and_chunk_checks.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
