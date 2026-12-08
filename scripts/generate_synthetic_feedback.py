"""Generate the synthetic feedback set (SYNTHETIC, never for headline numbers).

Run:  python scripts/generate_synthetic_feedback.py [--limit N] [--per-answer 2] [--seed 13] [--temperature 0.9]

Steps (both resumable: already-done work is skipped, so a stop costs nothing):
1. Ask the real RAG each question in data/questions/questions_v1.jsonl; cache in data/rag_answers/answers_v1.jsonl.
2. For each answer, `per_answer` personas write feedback; append to data/feedback/synthetic/synthetic_v1.jsonl.
Writes a run report (valid-first-try / after-retry / failed) to results/run_<date>/synthetic_generation.json.
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.feedback import synthetic  # noqa: E402
from app.feedback.load import SYNTHETIC_DIR, read_jsonl  # noqa: E402
from app.llm import chat  # noqa: E402

QUESTIONS = ROOT / "data" / "questions" / "questions_v1.jsonl"
ANSWERS = ROOT / "data" / "rag_answers" / "answers_v1.jsonl"
OUTPUT = SYNTHETIC_DIR / "synthetic_v1.jsonl"


def read_lines(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def append_line(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(text + "\n")


def ensure_answers(questions: list[dict], ask_fn) -> dict[str, dict]:
    cached = {row["question_id"]: row for row in read_lines(ANSWERS)}
    for q in questions:
        if q["id"] not in cached:
            row = synthetic.answer_row_from_rag(q, ask_fn(q["question"]))
            append_line(ANSWERS, json.dumps(row))
            cached[q["id"]] = row
            print(f"  answered {q['id']}", flush=True)
    return cached


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="only the first N questions")
    ap.add_argument("--per-answer", type=int, default=2)
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--temperature", type=float, default=0.9)
    args = ap.parse_args()

    questions = read_lines(QUESTIONS)[: args.limit]
    from app.rag.pipeline import ask  # slow import (embedding model), only when actually needed
    print(f"Step 1: RAG answers for {len(questions)} questions (cached ones skipped)")
    answers = ensure_answers(questions, ask)

    personas = synthetic.load_personas()
    plan = synthetic.assign_personas([q["id"] for q in questions], sorted(personas), args.per_answer, args.seed)
    existing = read_jsonl(OUTPUT) if OUTPUT.exists() else []
    done = {(i.question_id, i.persona) for i in existing}
    counts = {"attempted": 0, "valid_first_try": 0, "valid_after_retry": 0, "failed": 0}
    n = len(existing)

    print(f"Step 2: synthetic feedback ({len(existing)} already done)")
    for q in questions:
        for persona_name in plan[q["id"]]:
            if (q["id"], persona_name) in done:
                continue
            counts["attempted"] += 1
            messages = synthetic.build_messages(answers[q["id"]], persona_name, personas[persona_name])
            fb, attempts = synthetic.generate_one(messages, chat, args.temperature)
            if fb is None:
                counts["failed"] += 1
                print(f"  FAILED {q['id']} / {persona_name}", flush=True)
                continue
            counts["valid_first_try" if attempts == 1 else "valid_after_retry"] += 1
            n += 1
            item = synthetic.to_item(n, answers[q["id"]], persona_name, fb, args.temperature)
            append_line(OUTPUT, item.model_dump_json())
            print(f"  {item.id} {q['id']} {persona_name} rating={fb.rating}", flush=True)

    report = {**counts, "run_date": date.today().isoformat(), "generator_model": synthetic.GENERATOR_MODEL,
              "prompt_version": synthetic.PROMPT_VERSION, "seed": args.seed, "temperature": args.temperature,
              "per_answer": args.per_answer, "questions": len(questions), "total_items_in_file": n}
    out_dir = ROOT / "results" / f"run_{date.today().isoformat()}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "synthetic_generation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
