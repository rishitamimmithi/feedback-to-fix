"""Retrieval experiment (no LLM): baseline vs Fix A+B+C vs hybrid BM25 + dense vs hybrid + reranker.

Run:  python scripts/retrieval_experiment.py

Same 44 questions and the same measurements as scripts/fix_diagnostic.py (version-neutral, in-scope
questions of data/questions/questions_v1.jsonl). Hybrid and reranker use the BASELINE collection
(no heading prefixes) so they are compared with the baseline, not stacked on the fixes.
Parameters are fixed defaults (app/rag/bm25.py, app/rag/hybrid.py), not tuned on these questions.

Neither metric measures relevance: "a code chunk in the top 5" can rise by retrieving irrelevant code,
and "v1 page first" says nothing about whether the v2 page that replaced it is the right one.
Writes results/run_<date>/retrieval_experiment.json.
"""

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import statistics  # noqa: E402
from collections import Counter  # noqa: E402

from app.rag.bm25 import CANDIDATES, K1, RRF_K, B, index_from_collection, rrf_fuse  # noqa: E402
from app.rag.embed import get_embedder  # noqa: E402
from app.rag.hybrid import (RERANK_MODEL, RERANK_REVISION, candidates, get_reranker,  # noqa: E402
                            hybrid_rerank_retrieve, hybrid_retrieve)
from app.rag.index import COLLECTION  # noqa: E402
from app.rag.pipeline import CONFIGS, _collection, retrieve_for  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
from fix_diagnostic import annotate_next_is_code, measure, neutral_questions, summarise  # noqa: E402


def retrievers() -> dict:
    base = _collection(COLLECTION)
    embedder = get_embedder()
    bm25 = index_from_collection(base)
    scorer = get_reranker()
    return {
        "baseline": (lambda q: retrieve_for(q, CONFIGS["baseline"]), base),
        "fix_abc": (lambda q: retrieve_for(q, CONFIGS["fix_abc"]), _collection(CONFIGS["fix_abc"].collection)),
        # Fix B appends the code after a lead-in, so fix_abc returns MORE than 5 chunks. Same budget as the
        # others: keep only its first 5 (review 2, finding 4).
        "fix_abc_top5": (lambda q: retrieve_for(q, CONFIGS["fix_abc"])[:5], _collection(CONFIGS["fix_abc"].collection)),
        "hybrid": (lambda q: hybrid_retrieve(q, base, embedder, bm25), base),
        "hybrid_rerank": (lambda q: hybrid_rerank_retrieve(q, base, embedder, bm25, score_pairs=scorer), base),
    }


def run(questions: list[str], systems: dict) -> dict:
    out = {}
    for name, (fn, collection) in systems.items():
        per_q = []
        for q in questions:
            chunks = fn(q)
            annotate_next_is_code(chunks, collection)
            m = measure(chunks)
            m.update(question=q, top1=chunks[0].id if chunks else None,
                     top1_version=chunks[0].metadata["version"] if chunks else None,
                     top5=[c.id for c in chunks])
            per_q.append(m)
        out[name] = {"summary": summarise(per_q), "per_question": per_q}
    return out


def kinds_in_top5(results: dict, kind_of: dict[str, dict]) -> dict:
    """kind_of: system name -> {chunk id: kind}, from that system's own collection."""
    return {name: dict(Counter(kind_of[name][i] for p in r["per_question"] for i in p["top5"]))
            for name, r in results.items()}


def rerank_code_analysis(questions, collection, embedder, bm25, scorer) -> dict:
    """Why does the reranker drop code? Score every candidate and compare code chunks with the rest."""
    code, other, code_rel_rank, pool_has_code = [], [], [], 0
    for q in questions:
        dense, sparse = candidates(q, collection, embedder, bm25)
        pool = rrf_fuse([dense, sparse], k=len(dense) + len(sparse))
        scores = scorer([(q, c.text) for c in pool])
        order = sorted(range(len(pool)), key=lambda i: -scores[i])
        pool_has_code += any(c.metadata["kind"] == "code" for c in pool)
        for rank, i in enumerate(order):
            is_code = pool[i].metadata["kind"] == "code"
            (code if is_code else other).append(scores[i])
            if is_code:
                code_rel_rank.append(rank / max(len(pool) - 1, 1))
    return {"questions_with_code_in_candidate_pool": pool_has_code, "n": len(questions),
            "candidates_code": len(code), "candidates_other": len(other),
            "median_rerank_score_code": round(statistics.median(code), 2) if code else None,
            "median_rerank_score_other": round(statistics.median(other), 2) if other else None,
            "median_relative_rank_of_code_0_top_1_bottom": round(statistics.median(code_rel_rank), 2) if code_rel_rank else None}


def main() -> None:
    questions = neutral_questions()
    retrievers_cache = retrievers()
    results = run(questions, retrievers_cache)
    report = {
        "run_date": date.today().isoformat(),
        "status": "development result, small n (44 Claude-written questions); no relevance labels",
        "questions": "version_hint=neutral, scope=in of data/questions/questions_v1.jsonl (same as fix_diagnostic)",
        "parameters": {"bm25_k1": K1, "bm25_b": B, "rrf_k": RRF_K, "candidates_each": CANDIDATES,
                       "reranker": RERANK_MODEL, "reranker_revision": RERANK_REVISION,
                       "hybrid_collection": COLLECTION},
        "systems": results,
    }
    base = _collection(COLLECTION)
    kind_of = {}
    for name, (_, collection) in retrievers_cache.items():
        meta = collection.get(include=["metadatas"])
        kind_of[name] = dict(zip(meta["ids"], (m["kind"] for m in meta["metadatas"])))
    report["chunk_kinds_in_top5"] = kinds_in_top5(results, kind_of)
    report["reranker_code_analysis"] = rerank_code_analysis(questions, base, get_embedder(),
                                                            index_from_collection(base), get_reranker())
    print("chunk kinds in top 5:", report["chunk_kinds_in_top5"])
    print("reranker vs code:", report["reranker_code_analysis"])
    for name, r in results.items():
        s = r["summary"]
        print(f"{name:14s} v1 top-1 {s['top1_v1']}/{s['n']} · v1 slots {s['v1_slots']}/{s['slots']} · "
              f"orphan lead-ins {s['questions_with_orphan_lead_in']}/{s['n']} · "
              f"code retrieved {s['questions_with_code_chunk']}/{s['n']} ({s['slots']} slots)")
    out = ROOT / "results" / f"run_{date.today().isoformat()}" / "retrieval_experiment.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
