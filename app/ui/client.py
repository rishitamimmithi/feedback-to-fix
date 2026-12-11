"""HTTP calls from the Streamlit UI to the FastAPI backend (kept apart so tests can fake them)."""

import os

import httpx

API_URL = os.getenv("API_URL", "http://localhost:8000")


def post_ask(question: str) -> dict:
    # The first question loads the embedding model, so allow a long timeout.
    """Send a question to the API."""
    r = httpx.post(f"{API_URL}/ask", json={"question": question}, timeout=120)
    r.raise_for_status()
    return r.json()


def post_feedback(answer_id: int, rating: int, comment: str, edited_answer: str, rater: str = "",
                  consent: bool = False) -> dict:
    """Send a rating, comment and consent to the API."""
    r = httpx.post(f"{API_URL}/feedback", timeout=30, json={
        "answer_id": answer_id, "rating": rating, "comment": comment, "edited_answer": edited_answer,
        "rater": rater, "consent": consent,
    })
    r.raise_for_status()
    return r.json()


def get_stats() -> dict | None:
    """Progress numbers for the sidebar; None if the API can't be reached (the page still works)."""
    try:
        r = httpx.get(f"{API_URL}/stats", timeout=5)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPError:
        return None
