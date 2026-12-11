"""The whole target RAG in one call: ask(question, config) -> answer + the chunks it used.

RagConfig switches the Phase 6 fixes on and off. The DEFAULT is the buggy baseline: the API and UI
use it, so human feedback is collected on the system whose bugs we study.
"""

from dataclasses import dataclass
from functools import lru_cache

from app.config import get_settings
from app.rag.answer import PROMPT_VERSION, generate_answer
from app.rag.embed import get_embedder
from app.rag.fixes import attach_lead_in_code, drop_v1_unless_asked, version_aware_rerank
from app.rag.index import COLLECTION, CONTEXT_COLLECTION, get_client
from app.rag.retrieve import TOP_K, RetrievedChunk, retrieve

CANDIDATES_FOR_RERANK = 20


@dataclass(frozen=True)
class RagConfig:
    name: str
    collection: str = COLLECTION
    version_aware: bool = False   # Fix A (soft: v1 scores lowered by 0.10)
    drop_v1: bool = False         # Fix A-hard (v1 chunks removed); experimental, not the default fix
    attach_code: bool = False     # Fix B
    # Fix C = collection=CONTEXT_COLLECTION

    @property
    def rag_version(self) -> str:
        fixes = "".join(f for f, on in (("A", self.version_aware), ("Ahard", self.drop_v1), ("B", self.attach_code),
                                        ("C", self.collection == CONTEXT_COLLECTION)) if on)
        return f"{self.collection}+prompt_{PROMPT_VERSION}+k{TOP_K}" + (f"+fix{fixes}" if fixes else "")


BASELINE = RagConfig("baseline")
CONFIGS = {
    "baseline": BASELINE,
    "fix_a": RagConfig("fix_a", version_aware=True),
    "fix_b": RagConfig("fix_b", attach_code=True),
    "fix_c": RagConfig("fix_c", collection=CONTEXT_COLLECTION),
    "fix_abc": RagConfig("fix_abc", collection=CONTEXT_COLLECTION, version_aware=True, attach_code=True),
    "fix_a_hard": RagConfig("fix_a_hard", drop_v1=True),
}
RAG_VERSION = BASELINE.rag_version  # stored with every answer from the API


@lru_cache(maxsize=4)
def _collection(name: str):
    return get_client().get_collection(name)


def retrieve_for(question: str, config: RagConfig = BASELINE, collection=None, embedder=None) -> list[RetrievedChunk]:
    """Retrieval only (no LLM): what the answer step would see. Used by the deterministic test runner."""
    collection = collection or _collection(config.collection)
    embedder = embedder or get_embedder()
    if config.version_aware and config.drop_v1:
        raise ValueError("Fix A and Fix A-hard are alternatives; switch on one of them")
    if config.drop_v1:
        chunks = drop_v1_unless_asked(retrieve(question, collection, embedder, k=CANDIDATES_FOR_RERANK), question, TOP_K)
    elif config.version_aware:
        chunks = version_aware_rerank(retrieve(question, collection, embedder, k=CANDIDATES_FOR_RERANK), question, TOP_K)
    else:
        chunks = retrieve(question, collection, embedder, k=TOP_K)
    if config.attach_code:
        chunks = attach_lead_in_code(chunks, collection)
    return chunks


def ask(question: str, config: RagConfig = BASELINE) -> dict:
    """Retrieve with the given configuration, then generate the answer."""
    chunks = retrieve_for(question, config)
    return {
        "answer": generate_answer(question, chunks),
        "chunks": chunks,
        "model": get_settings().llm_model,
        "rag_version": config.rag_version,
    }
