import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("llm_usage", Path(__file__).parents[1] / "scripts" / "llm_usage.py")
lu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lu)


def test_summarise_counts_only_the_window_and_successful_tokens():
    rows = [{"ts": "2026-12-08T17:00:00+00:00", "model": "m", "purpose": "decompose", "http_status": 200, "prompt_tokens": 5, "completion_tokens": 5},
            {"ts": "2026-12-08T18:00:00+00:00", "model": "m", "purpose": "decompose", "http_status": 200, "prompt_tokens": 7, "completion_tokens": 3},
            {"ts": "2026-12-08T18:05:00+00:00", "model": "m", "purpose": "decompose", "http_status": 429, "retries_429": 1, "error": "RateLimitTooLong"}]
    s = lu.summarise(rows, "2026-12-08T17:41:00", "2026-12-09T02:30:00")
    assert s["calls_logged"] == 2 and s["successful_calls"] == 1 and s["tokens"] == 10
    assert s["errors"] == {"RateLimitTooLong": 1} and s["rate_limited_calls"] == 1
