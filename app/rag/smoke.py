"""Phase 0 smoke test: does the whole chain (docs on disk -> Groq -> answer) work?

Run:  python -m app.rag.smoke ["your question"]

This is NOT the real RAG yet. Retrieval here is a tiny keyword count over whole
pages, just to prove the plumbing. Phase 1 replaces it with chunking +
sentence-transformers embeddings + Chroma.
"""

import json
import re
import sys
from pathlib import Path

from app.llm import chat

SNAPSHOT_DIR = Path(__file__).resolve().parents[2] / "data" / "docs_snapshot"
DEFAULT_QUESTION = "How do I compile a pipeline with the KFP v2 SDK?"
MAX_CONTEXT_CHARS = 6000  # keep the prompt small for the free tier
STOPWORDS = {"how", "do", "i", "a", "an", "the", "with", "to", "in", "of", "is", "what", "and", "for", "my", "can"}


def tokenize(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS]


def load_pages(snapshot_dir: Path = SNAPSHOT_DIR) -> list[dict]:
    """Read manifest.jsonl and attach each page's text."""
    pages = []
    with open(snapshot_dir / "manifest.jsonl", encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            row["text"] = (snapshot_dir / row["path"]).read_text(encoding="utf-8")
            pages.append(row)
    return pages


def score_page(question_words: list[str], page: dict) -> float:
    """Count question words in the page; the title counts 5x because titles are focused."""
    body = tokenize(page["text"])
    title = tokenize(page["title"])
    return sum(body.count(w) + 5 * title.count(w) for w in question_words)


def pick_best_page(question: str, pages: list[dict]) -> dict:
    words = tokenize(question)
    return max(pages, key=lambda p: score_page(words, p))


def build_messages(question: str, page: dict) -> list[dict]:
    context = page["text"][:MAX_CONTEXT_CHARS]
    return [
        {"role": "system", "content": "Answer using only the documentation provided. If it is not there, say so."},
        {"role": "user", "content": f"Documentation ({page['path']}):\n{context}\n\nQuestion: {question}"},
    ]


def main() -> None:
    question = " ".join(sys.argv[1:]) or DEFAULT_QUESTION
    page = pick_best_page(question, load_pages())
    answer = chat(build_messages(question, page))
    print(f"Question: {question}")
    print(f"Source page: {page['path']} (version: {page['version']})")
    print(f"Answer:\n{answer}")


if __name__ == "__main__":
    main()
