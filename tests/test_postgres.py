"""Postgres support without a live server: driver choice and that the schema compiles for Postgres.
A live-server check runs only when TEST_POSTGRES_URL is set (e.g. against docker compose)."""

import os

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.db.models import Base
from app.db.session import make_engine, normalize_postgres_url


def test_postgres_urls_use_psycopg3():
    assert normalize_postgres_url("postgresql://u:p@db:5432/f") == "postgresql+psycopg://u:p@db:5432/f"
    assert normalize_postgres_url("postgres://u@h/f") == "postgresql+psycopg://u@h/f"
    assert normalize_postgres_url("sqlite:///x.db") == "sqlite:///x.db"
    engine = make_engine("postgresql://u:p@localhost:5432/f")  # no connection is opened here
    assert engine.dialect.driver == "psycopg"


def test_schema_compiles_for_postgres():
    ddl = "\n".join(str(CreateTable(t).compile(dialect=postgresql.dialect())) for t in Base.metadata.sorted_tables)
    assert "CREATE TABLE answers" in ddl and "CREATE TABLE feedback" in ddl
    assert "CHECK" in ddl and "FOREIGN KEY(answer_id) REFERENCES answers (id)" in ddl


@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="needs a live Postgres (TEST_POSTGRES_URL)")
def test_round_trip_on_live_postgres():
    from sqlalchemy import select

    from app.db.models import Answer, Feedback
    from app.db.session import init_db, make_session_factory

    engine = make_engine(os.environ["TEST_POSTGRES_URL"])
    Base.metadata.drop_all(engine)
    init_db(engine)
    with make_session_factory(engine)() as s:
        a = Answer(question="q", answer="a", chunk_ids=["x#000"], model="m", rag_version="v")
        s.add(a)
        s.commit()
        s.add(Feedback(answer_id=a.id, rating=-1, comment="c"))
        s.commit()
        assert s.scalars(select(Feedback)).one().source == "human"


@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="needs a live Postgres (TEST_POSTGRES_URL)")
def test_consent_migration_on_live_postgres():
    # A feedback table from before 2026-12-11 (no consent column) gets it, and old rows count as not consented.
    from sqlalchemy import select, text

    from app.db.models import Feedback
    from app.db.session import init_db, make_session_factory

    engine = make_engine(os.environ["TEST_POSTGRES_URL"])
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE answers (id SERIAL PRIMARY KEY, created_at TIMESTAMP, question TEXT, answer TEXT,
                                  chunk_ids JSON, model VARCHAR(100), rag_version VARCHAR(100));
            CREATE TABLE feedback (id SERIAL PRIMARY KEY, created_at TIMESTAMP, answer_id INTEGER REFERENCES answers(id),
                                   rating INTEGER, comment TEXT, edited_answer TEXT, source VARCHAR(20), rater VARCHAR(40));
            INSERT INTO answers (question, answer, chunk_ids, model, rag_version) VALUES ('q', 'a', '[]', 'm', 'v');
            INSERT INTO feedback (answer_id, rating, comment, source) VALUES (1, -1, 'old row', 'human');
        """))
    init_db(engine)
    init_db(engine)   # second start must not fail
    with make_session_factory(engine)() as s:
        assert s.scalars(select(Feedback)).one().consent is False
        s.add(Feedback(answer_id=1, rating=1, consent=True))
        s.commit()
        assert sorted(f.consent for f in s.scalars(select(Feedback))) == [False, True]
    Base.metadata.drop_all(engine)
