"""Turn text into vectors with sentence-transformers.

An "embedder" anywhere in this project is just a function: list of texts -> list of vectors.
Retrieval code takes the embedder as an argument, so tests can pass a tiny fake one
instead of loading a real model.
"""

from functools import lru_cache
from typing import Callable

Embedder = Callable[[list[str]], list[list[float]]]

DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


@lru_cache(maxsize=2)
def _load_model(model_name: str):
    # Imported here so modules that only need the type don't pay the slow torch import.
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(model_name)


def get_embedder(model_name: str = DEFAULT_MODEL) -> Embedder:
    """Return an embedder backed by a sentence-transformers model (loaded once, then cached)."""
    model = _load_model(model_name)

    def embed(texts: list[str]) -> list[list[float]]:
        # normalize_embeddings=True: vectors have length 1, so cosine similarity = dot product.
        return model.encode(texts, batch_size=64, normalize_embeddings=True).tolist()

    return embed
