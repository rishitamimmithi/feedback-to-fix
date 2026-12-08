import math

import chromadb
import pytest

from app.rag.bm25 import BM25Index, index_from_collection, rrf_fuse, tokenize
from app.rag.chunker import Chunk
from app.rag.hybrid import hybrid_rerank_retrieve, hybrid_retrieve, rerank
from app.rag.index import build_index
from app.rag.retrieve import RetrievedChunk
from tests.fakes import fake_embedder


def rc(cid):
    return RetrievedChunk(id=cid, text=cid, score=0.0, metadata={})


def test_tokenize_splits_code_identifiers():
    assert tokenize("Use kfp.dsl.pipeline and set_retry(--py)") == ["use", "kfp", "dsl", "pipeline", "and", "set", "retry", "py"]


def test_bm25_score_by_hand():
    idx = BM25Index.build(["d0", "d1", "d2"], ["apple banana", "apple apple cherry", "cherry"], [{}] * 3)
    # "banana": N=3, df=1 -> idf = ln(1 + 2.5/1.5) = 0.98083
    # d0: f=1, dl=2, avgdl=2 -> f*(k1+1) / (f + k1*(1-b+b*dl/avgdl)) = 2.5 / 2.5 = 1
    s = idx.scores("banana")
    assert s[0] == pytest.approx(math.log(1 + 2.5 / 1.5)) and s[1] == 0 and s[2] == 0


def test_bm25_rewards_term_frequency_and_rare_terms():
    idx = BM25Index.build(["d0", "d1", "d2"], ["apple banana", "apple apple cherry", "cherry"], [{}] * 3)
    s = idx.scores("apple")
    assert s[1] > s[0] > 0                                   # two "apple"s beat one
    # banana (df 1) is rarer than cherry (df 2): d0 = 0.981 beats d2 = ln(1.6) * 2.5/1.9375 = 0.606
    assert [c.id for c in idx.search("banana cherry", k=3)][0] == "d0"
    assert idx.search("zebra") == []                          # no overlap -> nothing returned


def test_bm25_finds_exact_identifier_a_paraphrase_would_miss():
    idx = BM25Index.build(["a", "b"], ["Retry a failed task with set_retry(num_retries=3).",
                                       "Tasks can be configured to run again when they fail."], [{}] * 2)
    assert idx.search("how to use set_retry", k=1)[0].id == "a"


def test_rrf_fusion_order_by_hand():
    # A: 1/61; B: 1/62 + 1/61; C: 1/63; D: 1/62  -> B, A, D, C
    fused = rrf_fuse([[rc("A"), rc("B"), rc("C")], [rc("B"), rc("D")]], k=4)
    assert [c.id for c in fused] == ["B", "A", "D", "C"]
    assert fused[0].score == pytest.approx(1 / 62 + 1 / 61, abs=1e-5)


def test_rerank_orders_by_cross_encoder_score():
    chunks = [rc("x"), rc("y"), rc("z")]
    out = rerank("q", chunks, lambda pairs: [{"x": 0.1, "y": 2.0, "z": -1.0}[t] for _, t in pairs], k=2)
    assert [c.id for c in out] == ["y", "x"]
    assert rerank("q", [], lambda p: []) == []


@pytest.fixture
def collection(tmp_path):
    texts = ["Compile a pipeline with kfp dsl compile --py pipeline.py.",
             "The v1 SDK used dsl-compile to build pipelines.",
             "Katib runs hyperparameter tuning experiments.",
             "Use set_retry on a task to retry it when it fails.",
             "Caching reuses outputs of earlier runs."]
    chunks = [Chunk(id=f"c{i}", text=t, path=f"p{i}.md", version="v2", section="s", title="t", heading="h",
                    kind="prose") for i, t in enumerate(texts)]
    return build_index(chunks, fake_embedder, chromadb.PersistentClient(path=str(tmp_path)), name="test")


def test_hybrid_returns_k_unique_chunks_from_both_retrievers(collection):
    bm25 = index_from_collection(collection)
    out = hybrid_retrieve("set_retry when a task fails", collection, fake_embedder, bm25, k=3)
    assert len(out) == 3 and len({c.id for c in out}) == 3 and out[0].id == "c3"


def test_hybrid_rerank_uses_the_scorer_over_the_candidate_union(collection):
    bm25 = index_from_collection(collection)
    seen = []

    def scorer(pairs):
        seen.extend(t for _, t in pairs)
        return [1.0 if "Katib" in t else 0.0 for _, t in pairs]

    out = hybrid_rerank_retrieve("compile pipeline", collection, fake_embedder, bm25, score_pairs=scorer, k=2)
    assert len(seen) == len(set(seen)) == 5                  # every candidate scored once (tiny corpus = all 5)
    assert out[0].text.startswith("Katib")                   # the scorer, not the first-stage rank, decides
