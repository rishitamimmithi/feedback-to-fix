"""The whole target RAG in one call: ask(question) -> answer + the chunks it used."""

from functools import lru_cache

from app.config import get_settings
from app.rag.answer import PROMPT_VERSION, generate_answer
from app.rag.embed import get_embedder
from app.rag.index import COLLECTION, get_client
from app.rag.retrieve import TOP_K, retrieve

RAG_VERSION = f"{COLLECTION}+prompt_{PROMPT_VERSION}+k{TOP_K}"  # stored with every answer


@lru_cache(maxsize=1)
def _resources():
    """Load the embedding model and open the index once per process (both are slow)."""
    collection = get_client().get_collection(COLLECTION)
    return collection, get_embedder()


def ask(question: str) -> dict:
    collection, embedder = _resources()
    chunks = retrieve(question, collection, embedder)
    return {
        "answer": generate_answer(question, chunks),
        "chunks": chunks,
        "model": get_settings().llm_model,
        "rag_version": RAG_VERSION,
    }
