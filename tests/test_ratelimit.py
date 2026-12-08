import httpx
import pytest

from app.config import Settings
from app.llm import chat
from app.ratelimit import DailyBudgetExhausted, RateLimiter, estimate_tokens


class FakeClock:
    """Time only moves when the limiter 'sleeps'."""
    def __init__(self):
        self.now = 0.0
        self.slept = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def make_limiter(rpm=30, tpm=1000, reserve=100):
    clock = FakeClock()
    return RateLimiter(rpm=rpm, tpm=tpm, daily_reserve=reserve, clock=clock, sleep=clock.sleep), clock


def test_no_wait_when_under_limits():
    limiter, clock = make_limiter()
    assert limiter.wait_for_slot(400) == 0
    limiter.record(400)
    assert limiter.wait_for_slot(400) == 0


def test_waits_when_tokens_per_minute_would_be_exceeded():
    limiter, clock = make_limiter(tpm=1000)
    limiter.record(800)            # at t=0
    clock.now = 10
    waited = limiter.wait_for_slot(400)   # 800 + 400 > 1000 -> wait until t=60
    assert waited == pytest.approx(50)
    assert clock.now == pytest.approx(60)


def test_waits_when_requests_per_minute_would_be_exceeded():
    limiter, clock = make_limiter(rpm=2, tpm=10**6)
    limiter.record(1)
    limiter.record(1)
    assert limiter.wait_for_slot(1) == pytest.approx(60)


def test_single_oversized_call_is_allowed_when_window_is_empty():
    limiter, _ = make_limiter(tpm=100)
    assert limiter.wait_for_slot(5000) == 0  # otherwise it would wait forever


def test_daily_reserve_stops_calls():
    limiter, _ = make_limiter(reserve=100)
    limiter.record(10, remaining_requests_today=100)
    with pytest.raises(DailyBudgetExhausted):
        limiter.wait_for_slot(10)


def test_estimate_tokens():
    assert estimate_tokens([{"content": "a" * 400}], expected_output=100) == 200


def test_chat_retries_after_429_using_retry_after(tmp_path):
    limiter, clock = make_limiter()
    calls = {"n": 0}

    def groq(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"retry-after": "7"}, json={"error": "slow down"})
        return httpx.Response(200, headers={"x-ratelimit-remaining-requests": "500"},
                              json={"usage": {"total_tokens": 50}, "choices": [{"message": {"content": "ok"}}]})

    settings = Settings(groq_api_key="k", llm_model="m", embed_model="e", database_url="sqlite://")
    out = chat([{"role": "user", "content": "hi"}], settings=settings, limiter=limiter, log_path=tmp_path / "l.jsonl",
               client=httpx.Client(transport=httpx.MockTransport(groq)))
    assert out == "ok" and calls["n"] == 2
    assert clock.slept == [7.0]
    assert limiter.remaining_today == 500
    assert '"retries_429": 1' in (tmp_path / "l.jsonl").read_text()


def test_exit_if_rate_limited_exits_2_with_resume_hint(capsys):
    import pytest

    from app.ratelimit import DailyBudgetExhausted, exit_if_rate_limited

    def stopped():
        raise DailyBudgetExhausted("tokens per day")

    with pytest.raises(SystemExit) as e:
        exit_if_rate_limited(stopped, "python -m x")
    assert e.value.code == 2 and "Resume later with: python -m x" in capsys.readouterr().out
    assert exit_if_rate_limited(lambda: 5, "x") == 5
    with pytest.raises(ValueError):                       # real bugs are not turned into "retry later"
        exit_if_rate_limited(lambda: (_ for _ in ()).throw(ValueError("bug")), "x")
