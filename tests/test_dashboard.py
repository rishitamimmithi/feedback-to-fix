import json

import pytest

from app.ui import dashboard_data as dd


def test_theme_counts_excludes_praise_and_non_problems():
    recs = [{"units": [{"label": "answer.wrong_command", "polarity": "problem"},
                       {"label": "answer.wrong_command", "polarity": "problem"},
                       {"label": "praise", "polarity": "praise"}, {"label": "other", "polarity": "neutral"}]},
            {"units": None}]
    assert dd.theme_counts(recs) == [{"label": "answer.wrong_command", "units": 2}]


def test_feedback_per_day():
    items = [{"created_at": "2026-12-08T10:00:00Z", "rating": -1}, {"created_at": "2026-12-08T11:00:00Z", "rating": 1},
             {"created_at": "2026-12-07T09:00:00Z", "rating": -1}]
    assert dd.feedback_per_day(items) == [{"day": "2026-12-07", "items": 1, "negative": 1},
                                          {"day": "2026-12-08", "items": 2, "negative": 1}]


def test_pass_rates_and_load_all(tmp_path):
    run = tmp_path / "results" / "run_2026-12-08"
    run.mkdir(parents=True)
    (run / "phase6_synthetic_report.json").write_text(json.dumps({"per_config": {
        "baseline": {"retrieval_checks": {"run": 4, "pass": 1, "fail": 3}, "full_tests": {"run": 0, "pass": 0, "fail": 0}}}}))
    data = dd.load_all("synthetic", root=tmp_path)
    assert data["banner"] == "SYNTHETIC — not a headline result"
    assert data["pass_rates"] == [{"run": "2026-12-08", "config": "baseline", "kind": "retrieval_checks", "pass_rate": 0.25, "n": 4}]
    assert dd.load_all("human", root=tmp_path)["banner"] is None


def test_refuses_quarantined_files(tmp_path):
    with pytest.raises(Exception):
        dd.read_jsonl(tmp_path / "e2e_NOT_HUMAN.jsonl")


def test_dashboard_renders_without_data():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file("../app/ui/dashboard.py").run(timeout=30)
    assert not at.exception
    at.radio[0].set_value("synthetic").run(timeout=30)
    assert not at.exception and "SYNTHETIC" in at.warning[0].value
