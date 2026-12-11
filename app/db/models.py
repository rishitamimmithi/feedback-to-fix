"""Database tables (SQLAlchemy 2.0 style).

Two tables:
- answers:  every question the RAG answered, with the chunk ids it retrieved
- feedback: ratings/comments/edits on an answer (many feedback rows per answer allowed)

The same models work on SQLite now and Postgres in Phase 7: only DATABASE_URL changes.
"""

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, CheckConstraint, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """Current time in UTC, used as the default for created_at columns."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Answer(Base):
    __tablename__ = "answers"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    chunk_ids: Mapped[list] = mapped_column(JSON)       # retrieved chunk ids, best first
    model: Mapped[str] = mapped_column(String(100))
    rag_version: Mapped[str] = mapped_column(String(100))  # which RAG setup produced it (baseline vs fixes)

    feedback: Mapped[list["Feedback"]] = relationship(back_populates="answer")


class Feedback(Base):
    __tablename__ = "feedback"
    # The database itself refuses bad values, not just the API (defence in depth for Phase 2 scripts).
    __table_args__ = (
        CheckConstraint("rating IN (-1, 0, 1)", name="rating_valid"),
        CheckConstraint("source IN ('human', 'synthetic')", name="source_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    answer_id: Mapped[int] = mapped_column(ForeignKey("answers.id"))
    rating: Mapped[int] = mapped_column(Integer)          # -1 bad, 0 neutral, 1 good
    comment: Mapped[str | None] = mapped_column(Text)
    edited_answer: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(20), default="human")  # human | synthetic (CLAUDE.md rule)
    rater: Mapped[str | None] = mapped_column(String(40))  # optional nickname, never a real name; counts distinct raters
    # The rater ticked the consent box (data/feedback/RATER_INSTRUCTIONS.md). Only consented items may be
    # committed, anonymised (scripts/anonymise_feedback.py --share). False for rows from before 2026-12-11.
    consent: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")

    answer: Mapped[Answer] = relationship(back_populates="feedback")
