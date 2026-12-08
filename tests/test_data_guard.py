import pytest

from app.data_guard import QuarantinedDataError, check_not_quarantined
from app.db.session import make_engine

SMOKE_DB = "results/run_2026-12-08/e2e_smoke_NOT_HUMAN.db"


def test_engine_refuses_the_not_human_smoke_db():
    with pytest.raises(QuarantinedDataError):
        make_engine(f"sqlite:///{SMOKE_DB}")


@pytest.mark.parametrize("path", [SMOKE_DB, "/abs/path/x_not_human.db", "data/quarantine/fb.jsonl"])
def test_quarantine_markers_are_case_insensitive(path):
    with pytest.raises(QuarantinedDataError):
        check_not_quarantined(path)


def test_normal_paths_pass():
    check_not_quarantined("sqlite:///feedback.db")
    check_not_quarantined("data/feedback/human/feedback.jsonl")


def test_api_refuses_quarantined_database_url(monkeypatch):
    import app.api.main as api
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{SMOKE_DB}")
    monkeypatch.setattr("app.config.load_dotenv", lambda: None)
    api._session_factory.cache_clear()
    try:
        with pytest.raises(QuarantinedDataError):
            api._session_factory()
    finally:
        api._session_factory.cache_clear()
