"""Turn a question + retrieved chunks into an LLM answer."""

from pathlib import Path
from typing import Callable

from app.llm import chat
from app.rag.retrieve import RetrievedChunk

PROMPT_VERSION = "v1"
PROMPT_DIR = Path(__file__).resolve().parents[2] / "prompts" / PROMPT_VERSION
NO_CONTEXT_ANSWER = "I could not find anything relevant in the documentation."


def load_system_prompt() -> str:
    # Prompts live in prompts/vN/ (not in code) so each experiment can say exactly which prompt it used.
    """The answer prompt, read from prompts/ so each experiment can name its version."""
    return (PROMPT_DIR / "rag_answer_system.txt").read_text(encoding="utf-8").strip()


def build_messages(question: str, chunks: list[RetrievedChunk]) -> list[dict]:
    """System prompt plus the retrieved chunks and the question."""
    context = "\n\n".join(f"[{c.id}]\n{c.text}" for c in chunks)
    return [
        {"role": "system", "content": load_system_prompt()},
        {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"},
    ]


def generate_answer(question: str, chunks: list[RetrievedChunk], chat_fn: Callable = chat) -> str:
    """Ask the LLM. With nothing retrieved, skip the call: there is nothing to ground an answer on."""
    if not chunks:
        return NO_CONTEXT_ANSWER
    return chat_fn(build_messages(question, chunks), purpose="rag_answer")
