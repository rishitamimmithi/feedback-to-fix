"""Phase 6 fixes for the baseline RAG's known bugs. Each is switched on by a RagConfig flag.

Parameters are fixed in advance from the docs-agent issues, NOT tuned on the generated tests
(tuning on the tests would make the before/after report meaningless).
"""

import re

from app.rag.retrieve import RetrievedChunk

V1_PENALTY = 0.10   # value tested in kubeflow/docs-agent #331 (took v1 top-1 there from 7/20 to 0/20)
V1_QUESTION = re.compile(r"\bv1\b|\blegacy\b|\bkfp\s*(==\s*)?1\.|\bcontainerop\b|func_to_container_op|\btekton\b|\bargo executor\b",
                         flags=re.IGNORECASE)


def asks_about_v1(question: str) -> bool:
    """Questions that explicitly want old docs keep v1 results un-penalised."""
    return bool(V1_QUESTION.search(question))


def version_aware_rerank(results: list[RetrievedChunk], question: str, k: int,
                         penalty: float = V1_PENALTY) -> list[RetrievedChunk]:
    """Fix A: lower v1-legacy scores by `penalty` for questions that don't ask about v1, then keep the top k."""
    if asks_about_v1(question):
        return results[:k]
    adjusted = [RetrievedChunk(r.id, r.text, round(r.score - penalty, 4) if r.metadata["version"] == "v1-legacy" else r.score,
                               r.metadata) for r in results]
    return sorted(adjusted, key=lambda r: r.score, reverse=True)[:k]


def drop_v1_unless_asked(results: list[RetrievedChunk], question: str, k: int) -> list[RetrievedChunk]:
    """Fix A-hard: remove v1-legacy chunks for questions that don't ask about v1, then keep the top k.

    Stricter than Fix A: a v1 chunk can never win, however good its score. The cost is that a topic
    documented only in v1 pages has no answer unless the question says "v1" (measured by
    scripts/version_filter_experiment.py on data/questions/v1_only_probe.jsonl).
    """
    if asks_about_v1(question):
        return results[:k]
    return [r for r in results if r.metadata["version"] != "v1-legacy"][:k]


def next_chunk_id(chunk_id: str) -> str:
    """Id of the chunk that follows this one on the same page."""
    path, num = chunk_id.rsplit("#", 1)
    return f"{path}#{int(num) + 1:03d}"


def is_lead_in(chunk: RetrievedChunk) -> bool:
    """True for a prose chunk ending in ':' that introduces a code block."""
    return chunk.metadata["kind"] == "prose" and chunk.text.rstrip().endswith(":")


def attach_lead_in_code(results: list[RetrievedChunk], collection) -> list[RetrievedChunk]:
    """Fix B: a retrieved lead-in ("...run the following:") brings the code chunk right after it.

    Done at query time (no re-index), as proposed in docs-agent #342/#343. The attached chunk is placed
    right after its lead-in and marked `attached_to`, with the lead-in's score.
    """
    have = {r.id for r in results}
    out: list[RetrievedChunk] = []
    for r in results:
        out.append(r)
        if not is_lead_in(r):
            continue
        nxt = collection.get(ids=[next_chunk_id(r.id)])
        if nxt["ids"] and nxt["metadatas"][0]["kind"] == "code" and nxt["ids"][0] not in have:
            have.add(nxt["ids"][0])
            out.append(RetrievedChunk(nxt["ids"][0], nxt["documents"][0], r.score,
                                      {**nxt["metadatas"][0], "attached_to": r.id}))
    return out
