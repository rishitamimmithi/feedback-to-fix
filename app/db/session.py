"""Create the database engine and sessions."""

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.data_guard import check_not_quarantined
from app.db.models import Base


def normalize_postgres_url(url: str) -> str:
    """Use the psycopg 3 driver: SQLAlchemy reads a bare postgresql:// URL as the older psycopg2."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def make_engine(url: str):
    """Create the SQLAlchemy engine for SQLite or Postgres; refuses quarantined test databases."""
    check_not_quarantined(url)  # never open test-only DBs like e2e_smoke_NOT_HUMAN.db
    if url.startswith("sqlite"):
        # SQLite + FastAPI: requests run in different threads, so allow sharing the connection.
        kwargs = {"connect_args": {"check_same_thread": False}}
        if url in ("sqlite://", "sqlite:///:memory:"):
            kwargs["poolclass"] = StaticPool  # one shared in-memory DB (used by tests)
        engine = create_engine(url, **kwargs)

        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_conn, _):
            # SQLite ignores foreign keys unless asked; we want feedback for a missing answer to fail.
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        return engine
    # pre_ping: a server restart (e.g. docker compose restart) shouldn't leave dead pooled connections
    return create_engine(normalize_postgres_url(url), pool_pre_ping=True)


def init_db(engine) -> None:
    """Create the tables if they don't exist yet (no migrations tool needed at this size)."""
    Base.metadata.create_all(engine)
    add_missing_columns(engine)


def add_missing_columns(engine) -> None:
    """Columns added after a DB was created (create_all never alters existing tables).

    feedback.consent (2026-12-11): old rows get FALSE, so they can never be shared by mistake.
    """
    columns = {c["name"] for c in inspect(engine).get_columns("feedback")}
    if "consent" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE feedback ADD COLUMN consent BOOLEAN NOT NULL DEFAULT FALSE"))


def make_session_factory(engine):
    """Session factory that keeps objects readable after commit."""
    return sessionmaker(bind=engine, expire_on_commit=False)
