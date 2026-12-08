"""Deterministic retrieval checks on version-neutral questions (no LLM involved).

Run:  python scripts/retrieval_diagnostic.py [questions_file]

Measures two known bugs of the baseline RAG:
1. Outdated version: how often v1-legacy chunks are the top-1 result, and their share of all top-5 slots
   (same metric as kubeflow/docs-agent #331).
2. Lead-in without code: retrieved prose chunks that end with ":" and are directly followed by a code
   chunk on the same page, where that code chunk was NOT retrieved (docs-agent #342).

Writes results/run_<date>/retrieval_diagnostic.json and prints a summary.
"""

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.rag.embed import get_embedder  # noqa: E402
from app.rag.index import COLLECTION, get_client  # noqa: E402
from app.rag.retrieve import TOP_K, retrieve  # noqa: E402

DEFAULT_QUESTIONS = ROOT / "data" / "questions" / "diagnostic_dev.txt"


def read_questions(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [q.strip() for q in lines if q.strip() and not q.startswith("#")]


def next_chunk_id(chunk_id: str) -> str:
    path, num = chunk_id.rsplit("#", 1)
    return f"{path}#{int(num) + 1:03d}"


def orphan_lead_ins(results, collection) -> list[str]:
    """Retrieved prose lead-ins whose following code chunk was not retrieved."""
    retrieved = {r.id for r in results}
    orphans = []
    for r in results:
        if r.metadata["kind"] != "prose" or not r.text.rstrip().endswith(":"):
            continue
        nxt = collection.get(ids=[next_chunk_id(r.id)])
        if nxt["ids"] and nxt["metadatas"][0]["kind"] == "code" and nxt["ids"][0] not in retrieved:
            orphans.append(r.id)
    return orphans


def run(questions: list[str], collection, embedder, k: int = TOP_K) -> dict:
    per_question = []
    for q in questions:
        results = retrieve(q, collection, embedder, k=k)
        per_question.append({
            "question": q,
            "top_ids": [r.id for r in results],
            "versions": [r.metadata["version"] for r in results],
            "orphan_lead_ins": orphan_lead_ins(results, collection),
        })
    n = len(per_question)
    slots = sum(len(p["versions"]) for p in per_question)
    return {
        "n_questions": n,
        "k": k,
        "top1_v1_legacy": sum(p["versions"][0] == "v1-legacy" for p in per_question if p["versions"]),
        "topk_v1_legacy_slots": sum(v == "v1-legacy" for p in per_question for v in p["versions"]),
        "topk_slots": slots,
        "questions_with_orphan_lead_in": sum(bool(p["orphan_lead_ins"]) for p in per_question),
        "per_question": per_question,
    }


def main() -> None:
    qfile = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_QUESTIONS
    collection = get_client().get_collection(COLLECTION)
    report = run(read_questions(qfile), collection, get_embedder())
    report.update(run_date=date.today().isoformat(), collection=COLLECTION, questions_file=str(qfile.relative_to(ROOT)))
    out_dir = ROOT / "results" / f"run_{date.today().isoformat()}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "retrieval_diagnostic.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    n = report["n_questions"]
    print(f"Questions: {n} ({report['questions_file']}), collection {COLLECTION}, k={report['k']}")
    print(f"v1-legacy is top-1: {report['top1_v1_legacy']}/{n}")
    print(f"v1-legacy share of top-{report['k']} slots: {report['topk_v1_legacy_slots']}/{report['topk_slots']}")
    print(f"Questions with a lead-in retrieved without its code: {report['questions_with_orphan_lead_in']}/{n}")
    print(f"Saved {out_dir / 'retrieval_diagnostic.json'}")


if __name__ == "__main__":
    main()
