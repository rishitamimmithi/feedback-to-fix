import pytest
from sqlalchemy.exc import IntegrityError

from app.db.models import Answer, Feedback
from app.db.session import init_db, make_engine, make_session_factory


@pytest.fixture
def session():
    engine = make_engine("sqlite://")
    init_db(engine)
    with make_session_factory(engine)() as s:
        yield s


def add_answer(session):
    a = Answer(question="q", answer="a", chunk_ids=["x#000"], model="m", rag_version="v")
    session.add(a)
    session.commit()
    return a


def test_answer_and_feedback_roundtrip(session):
    a = add_answer(session)
    session.add(Feedback(answer_id=a.id, rating=1))
    session.commit()
    assert a.feedback[0].source == "human"  # default source
    assert a.created_at is not None


def test_database_rejects_invalid_rating(session):
    a = add_answer(session)
    session.add(Feedback(answer_id=a.id, rating=5))
    with pytest.raises(IntegrityError):
        session.commit()


def test_database_rejects_feedback_for_missing_answer(session):
    session.add(Feedback(answer_id=12345, rating=1))
    with pytest.raises(IntegrityError):
        session.commit()


def test_old_database_gets_consent_column_and_old_rows_count_as_not_consented(tmp_path):
    import sqlite3

    from sqlalchemy import select

    from app.db.models import Feedback
    from app.db.session import init_db, make_engine, make_session_factory
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)   # the feedback table as it was before 2026-12-11 (no consent column)
    con.executescript("""
        CREATE TABLE answers (id INTEGER PRIMARY KEY, created_at DATETIME, question TEXT, answer TEXT,
                              chunk_ids JSON, model VARCHAR(100), rag_version VARCHAR(100));
        CREATE TABLE feedback (id INTEGER PRIMARY KEY, created_at DATETIME, answer_id INTEGER REFERENCES answers(id),
                               rating INTEGER, comment TEXT, edited_answer TEXT, source VARCHAR(20), rater VARCHAR(40));
        INSERT INTO answers VALUES (1, '2026-12-09 10:00:00', 'q', 'a', '[]', 'm', 'v');
        INSERT INTO feedback VALUES (1, '2026-12-09 10:00:00', 1, -1, 'old row', NULL, 'human', 'rish');
    """)
    con.commit()
    con.close()
    engine = make_engine(f"sqlite:///{path}")
    init_db(engine)
    init_db(engine)   # running again must not fail
    with make_session_factory(engine)() as s:
        assert s.scalars(select(Feedback)).one().consent is False
