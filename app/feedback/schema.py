"""One shape for every feedback item, human or synthetic.

Phase 3+ code reads only FeedbackItem objects, so it never needs to know where
an item came from, except through `source`, which must always be checked before
anything goes into an evaluation set (CLAUDE.md: synthetic never in the gold set).
"""

from typing import Literal

from pydantic import BaseModel, Field


class FeedbackItem(BaseModel):
    id: str                                  # fb_0001 (human, from the DB) or syn_0001 (synthetic)
    source: Literal["human", "synthetic"]
    question: str
    answer: str
    chunk_ids: list[str]
    rag_version: str
    answer_model: str                        # model that wrote the RAG answer
    rating: Literal[-1, 0, 1]
    comment: str | None = None
    edited_answer: str | None = None
    created_at: str
    # Human only
    rater: str | None = None
    consent: bool | None = None              # rater agreed to the consent note (None: synthetic)
    # Synthetic only: how it was generated, so runs can be reproduced and compared
    question_id: str | None = None
    generator_model: str | None = None
    generator_prompt: str | None = None
    persona: str | None = None
    temperature: float | None = None
    extra: dict = Field(default_factory=dict)
