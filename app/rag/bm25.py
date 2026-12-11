"""BM25 keyword search and hybrid (BM25 + dense) retrieval, in plain Python (no new dependency).

Why: dense embeddings match meaning but can miss exact tokens (`kfp.dsl`, `--py`, `set_retry`), which
docs questions often contain. BM25 scores exact term overlap. Hybrid search fuses both rankings.

Fixed parameters, chosen BEFORE measuring and not tuned on the 44 evaluation questions:
  k1 = 1.5, b = 0.75 (the usual BM25 defaults), RRF k = 60 (the usual fusion constant),
  20 candidates from each retriever.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass

from app.rag.retrieve import TOP_K, RetrievedChunk

K1, B = 1.5, 0.75
RRF_K = 60
CANDIDATES = 20

_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase word pieces. `kfp.dsl.pipeline` -> kfp, dsl, pipeline; `set_retry` -> set, retry."""
    return _TOKEN.findall(text.lower())


@dataclass
class BM25Index:
    ids: list[str]
    texts: list[str]
    metadatas: list[dict]
    doc_tf: list[Counter]
    doc_len: list[int]
    df: Counter
    avgdl: float

    @classmethod
    def build(cls, ids: list[str], texts: list[str], metadatas: list[dict]) -> "BM25Index":
        tfs = [Counter(tokenize(t)) for t in texts]
        lens = [sum(tf.values()) for tf in tfs]
        df = Counter(term for tf in tfs for term in tf)
        return cls(ids, texts, metadatas, tfs, lens, df, (sum(lens) / len(lens)) if lens else 0.0)

    def idf(self, term: str) -> float:
        # Lucene-style non-negative idf: log(1 + ...) so a term in most docs scores ~0, never below 0
        n, df = len(self.ids), self.df.get(term, 0)
        return math.log(1 + (n - df + 0.5) / (df + 0.5))

    def scores(self, query: str) -> list[float]:
        terms = tokenize(query)
        out = []
        for tf, dl in zip(self.doc_tf, self.doc_len):
            s = 0.0
            for t in terms:
                f = tf.get(t, 0)
                if f:
                    s += self.idf(t) * f * (K1 + 1) / (f + K1 * (1 - B + B * dl / self.avgdl))
            out.append(s)
        return out

    def search(self, query: str, k: int = TOP_K) -> list[RetrievedChunk]:
        scored = sorted(((s, i) for i, s in enumerate(self.scores(query)) if s > 0), key=lambda x: (-x[0], x[1]))
        return [RetrievedChunk(id=self.ids[i], text=self.texts[i], score=round(s, 4), metadata=self.metadatas[i])
                for s, i in scored[:k]]


def index_from_collection(collection) -> BM25Index:
    """Build a keyword (BM25) index from every chunk in a Chroma collection."""
    data = collection.get(include=["documents", "metadatas"])
    return BM25Index.build(data["ids"], data["documents"], data["metadatas"])


def rrf_fuse(rankings: list[list[RetrievedChunk]], k: int = TOP_K, rrf_k: int = RRF_K) -> list[RetrievedChunk]:
    """Reciprocal rank fusion: score(d) = sum over rankings of 1 / (rrf_k + rank). Uses ranks, not raw
    scores, so cosine similarities and BM25 scores (different scales) can be combined without tuning."""
    fused: dict[str, float] = {}
    first: dict[str, RetrievedChunk] = {}
    for ranking in rankings:
        for rank, chunk in enumerate(ranking, 1):
            fused[chunk.id] = fused.get(chunk.id, 0.0) + 1.0 / (rrf_k + rank)
            first.setdefault(chunk.id, chunk)
    order = sorted(fused, key=lambda cid: (-fused[cid], cid))
    return [RetrievedChunk(id=c, text=first[c].text, score=round(fused[c], 5), metadata=first[c].metadata)
            for c in order[:k]]
