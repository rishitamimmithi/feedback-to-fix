"""REST API for the target RAG and its feedback.

Run:  uvicorn app.api.main:app --reload
Docs: http://localhost:8000/docs (FastAPI generates them from the pydantic models below)
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Callable, Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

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
    """One database session per request, closed afterwards."""
    session = _session_factory()()
    try:
        yield session
    finally:
        session.close()


def get_results_root() -> Path:
    """Repo root; /themes and /tests/report read pipeline outputs from files under it (tests use a temp dir)."""
    return Path(__file__).resolve().parents[2]


def get_rag() -> Callable[[str], dict]:
    # Imported lazily: loading the embedding model is slow and not needed for /feedback or tests.
    """The RAG entry point, imported lazily and replaceable in tests."""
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
    # The API only ever stores human feedback; synthetic items live in data/feedback/synthetic/ files.
    source: Literal["human"] = "human"
    rater: str | None = Field(default=None, max_length=40)
    # Human feedback is stored only with the rater's consent (ticked in the UI; RATER_INSTRUCTIONS.md)
    consent: bool = False


class FeedbackResponse(BaseModel):
    feedback_id: int


class StatsResponse(BaseModel):
    answers: int
    human_feedback: int
    human_feedback_with_comment: int
    human_raters: int   # distinct nicknames (feedback without a nickname is not counted here)


# ---------- routes ----------

@app.get("/health")
def health() -> dict:
    """Liveness check for Docker and CI."""
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest, db=Depends(get_db), rag=Depends(get_rag)):
    """Answer a question with the RAG and store the answer so feedback can refer to it."""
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
    """Store one piece of feedback for an answer; refused (422) without the rater's consent."""
    if db.get(Answer, req.answer_id) is None:
        raise HTTPException(status_code=404, detail=f"answer {req.answer_id} not found")
    if not req.consent:
        raise HTTPException(status_code=422, detail="feedback is stored only after the rater agrees to the consent note")
    # Empty strings from the UI mean "no comment"; store NULL so later phases can count real comments.
    row = Feedback(answer_id=req.answer_id, rating=req.rating, source=req.source,
                   rater=(req.rater or "").strip() or None, consent=req.consent,
                   comment=(req.comment or "").strip() or None,
                   edited_answer=(req.edited_answer or "").strip() or None)
    db.add(row)
    db.commit()
    return FeedbackResponse(feedback_id=row.id)


@app.get("/stats", response_model=StatsResponse)
def stats(db=Depends(get_db)):
    """Progress counter for Phase 2 (target: 100 human feedback items)."""
    # Only consented rows count towards the target: the others are never analysed (app/feedback/load.py)
    human = select(Feedback).where(Feedback.source == "human", Feedback.consent.is_(True)).subquery()
    return StatsResponse(
        answers=db.scalar(select(func.count()).select_from(Answer)),
        human_feedback=db.scalar(select(func.count()).select_from(human)),
        human_feedback_with_comment=db.scalar(select(func.count()).select_from(human).where(human.c.comment.is_not(None))),
        human_raters=db.scalar(select(func.count(func.distinct(human.c.rater)))),
    )


# ---------- pipeline outputs (read from files written by pipeline/*; no LLM, no DB) ----------

Source = Literal["human", "synthetic"]


def _status(source: str) -> str | None:
    from app.ui.dashboard_data import SYNTHETIC_BANNER
    return SYNTHETIC_BANNER if source == "synthetic" else None


@app.get("/themes")
def themes(source: Source = Query("human"), root: Path = Depends(get_results_root)) -> dict:
    """Problem units per taxonomy label, most common first (Phase 3 output; praise excluded)."""
    from app.ui.dashboard_data import read_jsonl, theme_counts
    path = root / "data" / "processed" / f"units_{source}_v1.jsonl"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"no Phase 3 output for {source} yet ({path.name})")
    counts = theme_counts(read_jsonl(path))
    return {"source": source, "status": _status(source), "units_file": path.name,
            "problem_units": sum(t["units"] for t in counts), "themes": counts}


@app.get("/tests/report")
def tests_report(source: Source = Query("human"), root: Path = Depends(get_results_root)) -> dict:
    """The latest Phase 6 report (pass/fail per config, flips vs baseline) plus the pass-rate trend over runs."""
    from app.ui.dashboard_data import pass_rates
    reports = sorted((root / "results").glob(f"run_*/phase6_{source}_report.json"))
    if not reports:
        raise HTTPException(status_code=404, detail=f"no Phase 6 report for {source} yet")
    latest = json.loads(reports[-1].read_text(encoding="utf-8"))
    return {"source": source, "status": _status(source), "run": reports[-1].parent.name.removeprefix("run_"),
            "tests": latest["tests"], "per_config": latest["per_config"],
            "retrieval_flips_vs_baseline": latest["retrieval_flips_vs_baseline"],
            "full_test_flips_vs_baseline": latest["full_test_flips_vs_baseline"],
            "trend": pass_rates(root / "results", source)}
