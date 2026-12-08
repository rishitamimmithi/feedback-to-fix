import pytest

import app.config as config


@pytest.fixture(autouse=True)
def no_dotenv(monkeypatch):
    # Never read the real .env in tests: we control the environment ourselves.
    monkeypatch.setattr(config, "load_dotenv", lambda: None)


def test_missing_key_gives_clear_error(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY is missing"):
        config.get_settings()


def test_placeholder_key_is_rejected(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "your_key_here")
    with pytest.raises(RuntimeError):
        config.get_settings()


def test_reads_key_and_model(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("LLM_MODEL", "some-model")
    s = config.get_settings()
    assert s.groq_api_key == "test-key"
    assert s.llm_model == "some-model"
