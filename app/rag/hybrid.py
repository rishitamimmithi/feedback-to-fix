"""Experimental retrieval modes (development experiment, 2026-12-09): hybrid BM25 + dense, and a
cross-encoder reranker on top. Not used by the API: the baseline RAG stays deliberately naive.

  hybrid         dense top-20 + BM25 top-20, fused by reciprocal rank fusion, keep top 5
  hybrid_rerank  the same 20 + 20 candidates (deduplicated), rescored by a local cross-encoder, keep top 5

A cross-encoder reads question and chunk TOGETHER (one transformer pass per pair), so it can judge
relevance more precisely than comparing two separately computed embeddings, at the cost of one model
call per candidate. That's why it only reranks a short candidate list.
"""

from functools import lru_cache

from app.rag.bm25 import CANDIDATES, BM25Index, rrf_fuse
from app.rag.retrieve import TOP_K, RetrievedChunk, retrieve

RERANK_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"    # Apache-2.0; MS MARCO passage ranking
RERANK_REVISION = "233902d25c440f23af6f7d6e94d2946bac0bee0a"  # pinned for reproducibility


@lru_cache(maxsize=1)
def get_reranker():
    """Load the cross-encoder reranker (slow, so only when used)."""
    from sentence_transformers import CrossEncoder
    model = CrossEncoder(RERANK_MODEL, revision=RERANK_REVISION)
    return lambda pairs: [float(s) for s in model.predict(pairs)]


def candidates(question: str, collection, embedder, bm25: BM25Index, n: int = CANDIDATES):
    """(dense ranking, BM25 ranking), each up to n chunks."""
    return retrieve(question, collection, embedder, k=n), bm25.search(question, k=n)


def hybrid_retrieve(question: str, collection, embedder, bm25: BM25Index, k: int = TOP_K) -> list[RetrievedChunk]:
    """Dense and keyword search fused by reciprocal rank."""
    dense, sparse = candidates(question, collection, embedder, bm25)
    return rrf_fuse([dense, sparse], k=k)


def rerank(question: str, chunks: list[RetrievedChunk], score_pairs, k: int = TOP_K) -> list[RetrievedChunk]:
    """Rescore (question, chunk text) pairs and keep the k best. score_pairs is injectable for tests."""
    if not chunks:
        return []
    scores = score_pairs([(question, c.text) for c in chunks])
    order = sorted(range(len(chunks)), key=lambda i: (-scores[i], chunks[i].id))
    return [RetrievedChunk(id=chunks[i].id, text=chunks[i].text, score=round(scores[i], 4),
                           metadata=chunks[i].metadata) for i in order[:k]]


def hybrid_rerank_retrieve(question: str, collection, embedder, bm25: BM25Index, score_pairs=None,
                           k: int = TOP_K) -> list[RetrievedChunk]:
    """Hybrid candidates re-scored by a cross-encoder."""
    dense, sparse = candidates(question, collection, embedder, bm25)
    pool = rrf_fuse([dense, sparse], k=len(dense) + len(sparse))   # union, deduplicated
    return rerank(question, pool, score_pairs or get_reranker(), k=k)
