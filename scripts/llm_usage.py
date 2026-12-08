"""Summarise the local LLM call log (results/llm_calls.jsonl) for a time window. No API calls.

Run:  python scripts/llm_usage.py 2026-12-08T17:41:00 2026-12-09T02:30:00
"""

import json
import sys
from collections import Counter
from pathlib import Path

LOG = Path(__file__).resolve().parent.parent / "results" / "llm_calls.jsonl"


def summarise(rows: list[dict], start: str, end: str) -> dict:
    sel = [r for r in rows if start <= r["ts"][:19] < end]
    ok = [r for r in sel if r.get("http_status") == 200]
    return {"window": [start, end], "calls_logged": len(sel), "successful_calls": len(ok),
            "tokens": sum((r.get("prompt_tokens") or 0) + (r.get("completion_tokens") or 0) for r in ok),
            "by_model": dict(Counter(r["model"] for r in sel)), "by_purpose": dict(Counter(r["purpose"] for r in ok)),
            "errors": dict(Counter(r["error"] for r in sel if r.get("error"))),
            "rate_limited_calls": sum(1 for r in sel if r.get("retries_429"))}


if __name__ == "__main__":
    rows = [json.loads(l) for l in LOG.read_text(encoding="utf-8").splitlines() if l.strip()]
    print(json.dumps(summarise(rows, sys.argv[1], sys.argv[2]), indent=2))
