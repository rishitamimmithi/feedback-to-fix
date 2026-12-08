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
