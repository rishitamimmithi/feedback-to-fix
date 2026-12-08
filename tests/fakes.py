"""Small fakes shared by tests: no model download, no network."""

import hashlib
import math
import re


def fake_embedder(texts: list[str], dim: int = 64) -> list[list[float]]:
    """Bag-of-words hashed into `dim` buckets, normalised. Texts sharing words get similar vectors."""
    vectors = []
    for text in texts:
        v = [0.0] * dim
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            v[int(hashlib.md5(word.encode()).hexdigest(), 16) % dim] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        vectors.append([x / norm for x in v])
    return vectors
