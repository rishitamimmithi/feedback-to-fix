import chromadb
import pytest

from app.rag.answer import NO_CONTEXT_ANSWER, build_messages, generate_answer
from app.rag.chunker import Chunk
from app.rag.index import build_index
from app.rag.retrieve import retrieve
from tests.fakes import fake_embedder


def make_chunk(i, text, version="v2"):
    return Chunk(id=f"p{i}.md#000", text=text, path=f"p{i}.md", version=version, section="pipelines",
                 title=f"T{i}", heading="", kind="prose")


@pytest.fixture
def collection(tmp_path):
    chunks = [
        make_chunk(1, "compile the pipeline with the compiler to yaml"),
        make_chunk(2, "distributed training jobs with pytorch on kubernetes"),
        make_chunk(3, "compile pipeline using dsl compiler in kfp v1", version="v1-legacy"),
    ]
    return build_index(chunks, fake_embedder, chromadb.PersistentClient(path=str(tmp_path)), name="test")


def test_index_stores_all_chunks_with_metadata(collection):
    assert collection.count() == 3
    got = collection.get(ids=["p3.md#000"])
    assert got["metadatas"][0]["version"] == "v1-legacy"


def test_rebuild_replaces_old_collection(tmp_path):
    client = chromadb.PersistentClient(path=str(tmp_path))
    build_index([make_chunk(1, "a"), make_chunk(2, "b")], fake_embedder, client, name="tmp")
    rebuilt = build_index([make_chunk(9, "c")], fake_embedder, client, name="tmp")
    assert rebuilt.count() == 1


def test_retrieve_ranks_relevant_chunks_first(collection):
    results = retrieve("how to compile a pipeline to yaml", collection, fake_embedder, k=2)
    assert len(results) == 2
    assert results[0].id == "p1.md#000"
    assert results[0].score >= results[1].score
    assert "training" not in results[0].text


def test_baseline_retrieval_does_not_filter_old_versions(collection):
    # On purpose: v1-legacy chunks can be returned for a v2 question (the "outdated version" bug).
    ids = [r.id for r in retrieve("compile pipeline", collection, fake_embedder, k=3)]
    assert "p3.md#000" in ids


def test_retrieve_from_empty_collection(tmp_path):
    empty = chromadb.PersistentClient(path=str(tmp_path)).create_collection("empty")
    assert retrieve("anything", empty, fake_embedder) == []


def test_prompt_contains_chunk_ids_and_question(collection):
    chunks = retrieve("compile", collection, fake_embedder, k=2)
    msgs = build_messages("How do I compile?", chunks)
    assert msgs[0]["role"] == "system" and "cite" in msgs[0]["content"].lower()
    assert all(f"[{c.id}]" in msgs[1]["content"] for c in chunks)
    assert msgs[1]["content"].endswith("Question: How do I compile?")


def test_answer_skips_llm_when_nothing_retrieved():
    def must_not_be_called(*args, **kwargs):
        raise AssertionError("LLM should not be called without context")
    assert generate_answer("q", [], chat_fn=must_not_be_called) == NO_CONTEXT_ANSWER


def test_answer_sends_the_retrieved_chunks_and_question_to_the_llm(collection):
    # What matters is what reaches the model: the chunks retrieval actually found (ids for citations,
    # full text for grounding) and the question; not what a fake returns.
    seen = {}
    def recording_chat(messages, purpose):
        seen.update(messages=messages, purpose=purpose)
        return "unused"
    chunks = retrieve("compile the pipeline", collection, fake_embedder, k=2)
    generate_answer("How do I compile the pipeline?", chunks, chat_fn=recording_chat)
    sent = "\n".join(m["content"] for m in seen["messages"])
    assert seen["purpose"] == "rag_answer"
    for c in chunks:                                    # every retrieved chunk, by id and full text
        assert c.id in sent and c.text in sent
    assert "How do I compile the pipeline?" in sent
    not_retrieved = {"p1.md#000", "p2.md#000", "p3.md#000"} - {c.id for c in chunks}
    assert all(cid not in sent for cid in not_retrieved)   # nothing that wasn't retrieved


def test_diagnostic_counts_versions_and_orphan_lead_ins(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("diag", "scripts/retrieval_diagnostic.py")
    diag = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(diag)

    chunks = [
        Chunk(id="a.md#000", text="compile the pipeline with:", path="a.md", version="v2",
              section="pipelines", title="A", heading="", kind="prose"),
        Chunk(id="a.md#001", text="```python\nzzz()\n```", path="a.md", version="v2",
              section="pipelines", title="A", heading="", kind="code"),
        make_chunk(5, "compile pipeline old way", version="v1-legacy"),
    ]
    col = build_index(chunks, fake_embedder, chromadb.PersistentClient(path=str(tmp_path)), name="diag")
    report = diag.run(["compile the pipeline"], col, fake_embedder, k=2)
    assert report["topk_slots"] == 2
    assert report["topk_v1_legacy_slots"] == 1          # p5 (v1) is in the top-2, the code chunk is not
    assert report["per_question"][0]["orphan_lead_ins"] == ["a.md#000"]
    assert diag.next_chunk_id("x/y.md#009") == "x/y.md#010"
