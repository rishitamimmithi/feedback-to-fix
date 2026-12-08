"""Create the database engine and sessions."""

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.data_guard import check_not_quarantined
from app.db.models import Base


def make_engine(url: str):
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
    return create_engine(url)


def init_db(engine) -> None:
    """Create the tables if they don't exist yet (no migrations tool needed at this size)."""
    Base.metadata.create_all(engine)


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)
