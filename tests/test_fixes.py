import pytest
import chromadb

from app.rag.chunker import Chunk, chunk_page
from app.rag.fixes import asks_about_v1, attach_lead_in_code, drop_v1_unless_asked, version_aware_rerank
from app.rag.index import build_index
from app.rag.pipeline import CONFIGS, RagConfig, retrieve_for
from app.rag.retrieve import RetrievedChunk
from tests.fakes import fake_embedder


def rc(i, score, version="v2", kind="prose", text="t"):
    return RetrievedChunk(f"p.md#{i:03d}", text, score, {"version": version, "kind": kind, "path": "p.md"})


def test_asks_about_v1():
    assert asks_about_v1("How do I use func_to_container_op in KFP v1?")
    assert asks_about_v1("ContainerOp example please")
    assert not asks_about_v1("How do I compile a pipeline?")


def test_fix_a_demotes_v1_unless_asked():
    results = [rc(1, 0.80, "v1-legacy"), rc(2, 0.75), rc(3, 0.60)]
    assert [r.id for r in version_aware_rerank(results, "compile a pipeline", k=2)] == ["p.md#002", "p.md#001"]
    assert version_aware_rerank(results, "compile a pipeline", k=3)[1].score == 0.70
    assert [r.id for r in version_aware_rerank(results, "compile in kfp v1", k=2)] == ["p.md#001", "p.md#002"]


def test_fix_a_hard_drops_v1_unless_asked():
    results = [rc(1, 0.95, "v1-legacy"), rc(2, 0.60), rc(3, 0.50, "v1-legacy"), rc(4, 0.40)]
    # soft Fix A keeps a strong v1 chunk first (0.95 - 0.10 > 0.60); the hard filter never does
    assert version_aware_rerank(results, "compile a pipeline", k=2)[0].id == "p.md#001"
    assert [r.id for r in drop_v1_unless_asked(results, "compile a pipeline", k=5)] == ["p.md#002", "p.md#004"]
    assert [r.id for r in drop_v1_unless_asked(results, "compile in kfp v1", k=2)] == ["p.md#001", "p.md#002"]
    only_v1 = [rc(1, 0.9, "v1-legacy")]
    assert drop_v1_unless_asked(only_v1, "how do I use graph_component?", k=5) == []   # the known cost


def make_lead_in_collection(tmp_path):
    chunks = [Chunk(id=f"a.md#{i:03d}", text=t, path="a.md", version="v2", section="pipelines", title="A",
                    heading="H", kind=k)
              for i, (t, k) in enumerate([("Compile it with:", "prose"), ("```\nkfp dsl compile\n```", "code"),
                                          ("Other text.", "prose")])]
    return build_index(chunks, fake_embedder, chromadb.PersistentClient(path=str(tmp_path)), name="leadin")


def test_fix_b_attaches_the_code_after_a_lead_in(tmp_path):
    col = make_lead_in_collection(tmp_path)
    lead = RetrievedChunk("a.md#000", "Compile it with:", 0.9, {"kind": "prose", "version": "v2"})
    out = attach_lead_in_code([lead, rc(9, 0.5)], col)
    assert [r.id for r in out] == ["a.md#000", "a.md#001", "p.md#009"]
    assert out[1].metadata["attached_to"] == "a.md#000" and "kfp dsl compile" in out[1].text


def test_fix_b_does_not_duplicate_already_retrieved_code(tmp_path):
    col = make_lead_in_collection(tmp_path)
    lead = RetrievedChunk("a.md#000", "Compile it with:", 0.9, {"kind": "prose", "version": "v2"})
    code = RetrievedChunk("a.md#001", "```kfp```", 0.8, {"kind": "code", "version": "v2"})
    assert len(attach_lead_in_code([lead, code], col)) == 2


def test_fix_c_headers_on_every_chunk_including_code():
    page = {"path": "p.md", "version": "v2", "section": "pipelines", "title": "Compile a Pipeline",
            "text": "+++\ntitle = \"x\"\n+++\nIntro.\n\n## Overview\n\nRun:\n\n```\nkfp dsl compile\n```\n"}
    base = chunk_page(page)
    ctx = chunk_page(page, context_headers=True)
    assert base[-1].kind == "code" and base[-1].text.startswith("```")
    assert ctx[-1].text.startswith("Compile a Pipeline › Overview\n```")
    assert ctx[0].text.startswith("Compile a Pipeline\nIntro.")
    assert [c.id for c in base] == [c.id for c in ctx]          # same ids, so tests can compare configs


def test_configs_and_versions():
    assert CONFIGS["baseline"].rag_version == "docs_v0+prompt_v1+k5"
    assert CONFIGS["fix_abc"].rag_version == "docs_v1_ctx+prompt_v1+k5+fixABC"
    assert CONFIGS["fix_a_hard"].rag_version == "docs_v0+prompt_v1+k5+fixAhard"


def test_retrieve_for_with_fixes(tmp_path):
    chunks = [Chunk(id="old.md#000", text="compile pipeline yaml compile", path="old.md", version="v1-legacy",
                    section="pipelines", title="O", heading="", kind="prose"),
              Chunk(id="new.md#000", text="compile pipeline yaml", path="new.md", version="v2",
                    section="pipelines", title="N", heading="", kind="prose")]
    col = build_index(chunks, fake_embedder, chromadb.PersistentClient(path=str(tmp_path)), name="cfg")
    base = retrieve_for("compile pipeline", RagConfig("b"), collection=col, embedder=fake_embedder)
    fixed = retrieve_for("compile pipeline", RagConfig("a", version_aware=True), collection=col, embedder=fake_embedder)
    assert base[0].id == "old.md#000" and fixed[0].id == "new.md#000"
    hard = retrieve_for("compile pipeline", CONFIGS["fix_a_hard"], collection=col, embedder=fake_embedder)
    assert [c.id for c in hard] == ["new.md#000"]
    with pytest.raises(ValueError):
        retrieve_for("compile pipeline", RagConfig("x", version_aware=True, drop_v1=True), collection=col,
                     embedder=fake_embedder)
