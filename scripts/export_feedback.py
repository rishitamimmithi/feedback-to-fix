"""Export human feedback from the database to data/feedback/human/feedback.jsonl.

Run:  python scripts/export_feedback.py
Reads DATABASE_URL (default sqlite:///feedback.db). Quarantined DBs are refused by make_engine.
Only rows with source='human' are exported; the file is rewritten each time (the DB is the source of truth).
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from app.config import get_database_url  # noqa: E402
from app.db.models import Answer, Feedback  # noqa: E402
from app.db.session import init_db, make_engine, make_session_factory  # noqa: E402
from app.feedback.load import HUMAN_DIR, write_jsonl  # noqa: E402
from app.feedback.schema import FeedbackItem  # noqa: E402


def export_human(session) -> list[FeedbackItem]:
    rows = session.execute(
        select(Feedback, Answer).join(Answer, Feedback.answer_id == Answer.id)
        .where(Feedback.source == "human").order_by(Feedback.id)
    ).all()
    return [
        FeedbackItem(
            id=f"fb_{fb.id:04d}", source="human", question=ans.question, answer=ans.answer,
            chunk_ids=ans.chunk_ids, rag_version=ans.rag_version, answer_model=ans.model,
            rating=fb.rating, comment=fb.comment, edited_answer=fb.edited_answer,
            created_at=fb.created_at.isoformat(), rater=fb.rater, consent=fb.consent,
        )
        for fb, ans in rows
    ]


def main() -> None:
    """Export the consented human feedback from the database to data/feedback/human/feedback.jsonl."""
    import argparse
    argparse.ArgumentParser(description=main.__doc__).parse_args()   # so --help explains instead of exporting
    engine = make_engine(get_database_url())
    init_db(engine)
    with make_session_factory(engine)() as session:
        items = export_human(session)
    out = HUMAN_DIR / "feedback.jsonl"
    write_jsonl(out, items)
    print(f"Exported {len(items)} human feedback items to {out}")


if __name__ == "__main__":
    main()
