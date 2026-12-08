"""Settings loaded from .env (never hard-code keys).

Every other module asks this file for settings, so the key is read in one place
and a missing key fails early with a clear message instead of a confusing HTTP 401.
"""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

GROQ_BASE_URL = "https://api.groq.com/openai/v1"  # Groq's OpenAI-compatible API


@dataclass(frozen=True)
class Settings:
    groq_api_key: str
    llm_model: str
    embed_model: str
    database_url: str


def get_database_url() -> str:
    """The database URL alone. Unlike get_settings(), this works without a Groq key,
    so the API's database code and tests don't depend on having a key."""
    load_dotenv()
    return os.getenv("DATABASE_URL", "sqlite:///feedback.db")


def get_llm_model() -> str:
    """The configured model name alone (no key needed), for recording run settings."""
    load_dotenv()
    return os.getenv("LLM_MODEL", "openai/gpt-oss-20b")


def get_settings() -> Settings:
    """Read settings from environment variables (filled from .env if present)."""
    load_dotenv()  # does not override variables already set in the shell
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key or key == "your_key_here":
        raise RuntimeError(
            "GROQ_API_KEY is missing. Copy .env.example to .env and put your Groq key in it."
        )
    return Settings(
        groq_api_key=key,
        llm_model=os.getenv("LLM_MODEL", "openai/gpt-oss-20b"),
        embed_model=os.getenv("EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2"),
        database_url=os.getenv("DATABASE_URL", "sqlite:///feedback.db"),
    )
