import importlib.util
import sys
from pathlib import Path

import chromadb

from app.rag.bm25 import index_from_collection
from app.rag.chunker import Chunk
from app.rag.index import build_index
from tests.fakes import fake_embedder

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("retrieval_experiment", ROOT / "scripts" / "retrieval_experiment.py")
rx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rx)


def test_kinds_in_top5_counts_chunk_kinds():
    results = {"s": {"per_question": [{"top5": ["a", "b"]}, {"top5": ["a"]}]}}
    assert rx.kinds_in_top5(results, {"s": {"a": "code", "b": "prose"}}) == {"s": {"code": 2, "prose": 1}}


def test_rerank_code_analysis_detects_a_scorer_that_buries_code(tmp_path):
    chunks = [Chunk(id=f"c{i}", text=t, path="p.md", version="v2", section="s", title="t", heading="h", kind=k)
              for i, (t, k) in enumerate([("compile pipeline with kfp", "prose"),
                                          ("kfp dsl compile --py pipeline.py", "code"),
                                          ("pipeline compile notes", "prose")])]
    coll = build_index(chunks, fake_embedder, chromadb.PersistentClient(path=str(tmp_path)), name="test")
    bury_code = lambda pairs: [-5.0 if "--py" in t else 1.0 for _, t in pairs]
    r = rx.rerank_code_analysis(["compile pipeline"], coll, fake_embedder, index_from_collection(coll), bury_code)
    assert r["questions_with_code_in_candidate_pool"] == 1 and r["candidates_code"] == 1
    assert r["median_rerank_score_code"] == -5.0 and r["median_rerank_score_other"] == 1.0
    assert r["median_relative_rank_of_code_0_top_1_bottom"] == 1.0          # code ranked last
