"""Find the chunks most similar to a question."""

from dataclasses import dataclass

from app.rag.embed import Embedder

TOP_K = 5


@dataclass
class RetrievedChunk:
    id: str
    text: str
    score: float      # cosine similarity, higher = more similar (1.0 = identical direction)
    metadata: dict    # path, version, section, title, heading, kind


def retrieve(question: str, collection, embedder: Embedder, k: int = TOP_K) -> list[RetrievedChunk]:
    """Embed the question and return the k nearest chunks, best first.

    Baseline: no filtering by version. v1-legacy chunks compete with v2 ones
    (that's the "outdated version" bug the fix loop targets).
    """
    if collection.count() == 0:
        return []
    result = collection.query(query_embeddings=embedder([question]), n_results=min(k, collection.count()))
    return [
        RetrievedChunk(id=i, text=doc, score=round(1 - dist, 4), metadata=meta)
        for i, doc, dist, meta in zip(result["ids"][0], result["documents"][0],
                                      result["distances"][0], result["metadatas"][0])
    ]
