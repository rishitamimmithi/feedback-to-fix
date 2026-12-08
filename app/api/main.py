"""REST API for the target RAG and its feedback.

Run:  uvicorn app.api.main:app --reload
Docs: http://localhost:8000/docs (FastAPI generates them from the pydantic models below)
"""

from functools import lru_cache
from typing import Callable, Literal

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.config import get_database_url
from app.db.models import Answer, Feedback
from app.db.session import init_db, make_engine, make_session_factory

app = FastAPI(title="Feedback-to-Fix: Kubeflow docs RAG")


# ---------- dependencies (tests replace these with fakes) ----------

@lru_cache(maxsize=1)
def _session_factory():
    engine = make_engine(get_database_url())
    init_db(engine)
    return make_session_factory(engine)


def get_db():
    session = _session_factory()()
    try:
        yield session
    finally:
        session.close()


def get_rag() -> Callable[[str], dict]:
    # Imported lazily: loading the embedding model is slow and not needed for /feedback or tests.
    from app.rag.pipeline import ask
    return ask


# ---------- request / response shapes ----------

class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


class ChunkOut(BaseModel):
    id: str
    path: str
    version: str
    kind: str
    score: float


class AskResponse(BaseModel):
    answer_id: int
    answer: str
    chunks: list[ChunkOut]
    model: str
    rag_version: str


class FeedbackRequest(BaseModel):
    answer_id: int
    rating: Literal[-1, 0, 1]
    comment: str | None = Field(default=None, max_length=4000)
    edited_answer: str | None = Field(default=None, max_length=20000)
    source: Literal["human", "synthetic"] = "human"


class FeedbackResponse(BaseModel):
    feedback_id: int


# ---------- routes ----------

@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest, db=Depends(get_db), rag=Depends(get_rag)):
    result = rag(req.question)
    chunks = result["chunks"]
    row = Answer(question=req.question, answer=result["answer"], chunk_ids=[c.id for c in chunks],
                 model=result["model"], rag_version=result["rag_version"])
    db.add(row)
    db.commit()
    return AskResponse(
        answer_id=row.id, answer=row.answer, model=row.model, rag_version=row.rag_version,
        chunks=[ChunkOut(id=c.id, path=c.metadata["path"], version=c.metadata["version"],
                         kind=c.metadata["kind"], score=c.score) for c in chunks],
    )


@app.post("/feedback", response_model=FeedbackResponse, status_code=201)
def feedback(req: FeedbackRequest, db=Depends(get_db)):
    if db.get(Answer, req.answer_id) is None:
        raise HTTPException(status_code=404, detail=f"answer {req.answer_id} not found")
    # Empty strings from the UI mean "no comment"; store NULL so later phases can count real comments.
    row = Feedback(answer_id=req.answer_id, rating=req.rating, source=req.source,
                   comment=(req.comment or "").strip() or None,
                   edited_answer=(req.edited_answer or "").strip() or None)
    db.add(row)
    db.commit()
    return FeedbackResponse(feedback_id=row.id)
