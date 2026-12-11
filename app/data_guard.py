"""Stop quarantined data (e.g. rows written by automated tests) from reaching analysis or evaluation.

Rule (Rishita, 2026-12-08): the end-to-end smoke DB `e2e_smoke_NOT_HUMAN.db` is kept,
but evaluation code must never load it. Any path or database URL that contains one of
the QUARANTINE_MARKERS is refused. Every DB engine (app/db/session.py) and every
feedback/gold file loader must call check_not_quarantined() first.
"""

QUARANTINE_MARKERS = ("NOT_HUMAN", "quarantine")


class QuarantinedDataError(RuntimeError):
    pass


def check_not_quarantined(path_or_url: str) -> None:
    """Raise if a path or URL belongs to test-only data that must never be read as real data."""
    for marker in QUARANTINE_MARKERS:
        if marker.lower() in str(path_or_url).lower():
            raise QuarantinedDataError(
                f"Refusing to load {path_or_url!r}: it is marked {marker!r} (test data, not real feedback).")
