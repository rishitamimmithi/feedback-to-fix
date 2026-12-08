"""Build the vector index: snapshot pages -> chunks -> embeddings -> Chroma.

Run:  python -m app.rag.index
"""

from pathlib import Path

import chromadb

from app.rag.chunker import Chunk, chunk_pages
from app.rag.embed import Embedder, get_embedder
from app.rag.loader import load_pages

CHROMA_DIR = Path(__file__).resolve().parents[2] / "chroma"
COLLECTION = "docs_v0"  # v0 = baseline chunker, no fixes; fixed variants get new names in Phase 6
BATCH = 256


def get_client(path: Path = CHROMA_DIR):
    return chromadb.PersistentClient(path=str(path))


def build_index(chunks: list[Chunk], embedder: Embedder, client, name: str = COLLECTION):
    """(Re)create the collection from scratch and add every chunk with its metadata."""
    if name in [c.name for c in client.list_collections()]:
        client.delete_collection(name)  # rebuild from the snapshot; the snapshot is the source of truth
    collection = client.create_collection(name, metadata={"hnsw:space": "cosine"})
    for start in range(0, len(chunks), BATCH):
        batch = chunks[start:start + BATCH]
        collection.add(
            ids=[c.id for c in batch],
            documents=[c.text for c in batch],
            embeddings=embedder([c.text for c in batch]),
            metadatas=[c.metadata() for c in batch],
        )
    return collection


def main() -> None:
    chunks = chunk_pages(load_pages())
    collection = build_index(chunks, get_embedder(), get_client())
    print(f"Indexed {collection.count()} chunks into '{COLLECTION}' at {CHROMA_DIR}")


if __name__ == "__main__":
    main()
