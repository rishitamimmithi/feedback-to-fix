"""Keep LLM calls inside the Groq free plan.

Limits for our key, read from Groq's response headers on 2026-12-08
(x-ratelimit-limit-*): 1,000 requests/day and 8,000 tokens/minute; Groq's docs
add 30 requests/minute. Tokens per minute is the tight one: one RAG answer is ~850 tokens.

We aim for 80% of each per-minute limit, and stop before the daily request
budget runs out, so the UI keeps working for human raters.
"""

import os
import time
from collections import deque


class DailyBudgetExhausted(RuntimeError):
    """Raised instead of spending the last requests of the day."""


class RateLimiter:
    def __init__(self, rpm: int, tpm: int, daily_reserve: int = 100,
                 clock=time.monotonic, sleep=time.sleep):
        self.rpm, self.tpm, self.daily_reserve = rpm, tpm, daily_reserve
        self.clock, self.sleep = clock, sleep  # injectable so tests don't really wait
        self.window: deque[tuple[float, int]] = deque()  # (time, tokens) of calls in the last 60 s
        self.remaining_today: int | None = None           # from the last response's headers

    def _drop_old(self, now: float) -> None:
        while self.window and now - self.window[0][0] >= 60:
            self.window.popleft()

    def wait_for_slot(self, estimated_tokens: int) -> float:
        """Block until a call of this size fits in the last-60-seconds window. Returns seconds waited."""
        if self.remaining_today is not None and self.remaining_today <= self.daily_reserve:
            raise DailyBudgetExhausted(
                f"Only {self.remaining_today} Groq requests left today; keeping {self.daily_reserve} "
                "in reserve for the UI. Try again after the daily reset.")
        waited = 0.0
        while True:
            now = self.clock()
            self._drop_old(now)
            used_tokens = sum(t for _, t in self.window)
            fits = len(self.window) < self.rpm and (used_tokens + estimated_tokens <= self.tpm or not self.window)
            if fits:
                return waited
            # Sleep until the oldest call leaves the window, then check again.
            pause = max(0.05, 60 - (now - self.window[0][0]))
            self.sleep(pause)
            waited += pause

    def record(self, tokens_used: int, remaining_requests_today: int | None = None) -> None:
        self.window.append((self.clock(), tokens_used))
        if remaining_requests_today is not None:
            self.remaining_today = remaining_requests_today


def estimate_tokens(messages: list[dict], expected_output: int = 700) -> int:
    """Rough count: ~4 characters per token for English + an allowance for the reply (gpt-oss also reasons)."""
    return sum(len(m["content"]) for m in messages) // 4 + expected_output


def default_limiter() -> RateLimiter:
    # 80% of the measured free-plan limits; override in .env if the plan changes.
    """A limiter at 80% of the measured free-plan limits; override in .env."""
    return RateLimiter(rpm=int(os.getenv("LLM_RPM", "24")), tpm=int(os.getenv("LLM_TPM", "6400")),
                       daily_reserve=int(os.getenv("LLM_DAILY_RESERVE", "100")))


def exit_if_rate_limited(func, resume_cmd: str):
    """Run func(); if the free-plan limit stops it, exit with code 2 and say how to resume.

    Exit code 2 = "rate limited, safe to re-run later" (overnight loops wait and retry on it).
    Any other error still crashes normally, so real bugs are not retried forever.
    """
    import sys
    try:
        return func()
    except DailyBudgetExhausted as exc:
        print(f"\nStopped by the rate limit: {exc}\nResume later with: {resume_cmd}", flush=True)
        sys.exit(2)
