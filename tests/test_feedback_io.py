import importlib.util

import pytest

from app.data_guard import QuarantinedDataError
from app.db.models import Answer, Feedback
from app.db.session import init_db, make_engine, make_session_factory
from app.feedback.load import load_feedback, read_jsonl, write_jsonl
from app.feedback.schema import FeedbackItem


def item(i, source="human"):
    return FeedbackItem(id=f"x_{i}", source=source, question="q", answer="a", chunk_ids=["c#000"],
                        rag_version="v", answer_model="m", rating=-1, comment="c", created_at="2026-12-08")


def load_export_module():
    spec = importlib.util.spec_from_file_location("export_feedback", "scripts/export_feedback.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_jsonl_roundtrip(tmp_path):
    write_jsonl(tmp_path / "f.jsonl", [item(1), item(2)])
    assert [i.id for i in read_jsonl(tmp_path / "f.jsonl")] == ["x_1", "x_2"]


def test_loader_refuses_mixed_sources(tmp_path):
    write_jsonl(tmp_path / "f.jsonl", [item(1), item(2, source="synthetic")])
    with pytest.raises(ValueError, match="Expected only 'human'"):
        load_feedback([tmp_path / "f.jsonl"], "human")


def test_loader_refuses_duplicate_ids(tmp_path):
    write_jsonl(tmp_path / "a.jsonl", [item(1)])
    write_jsonl(tmp_path / "b.jsonl", [item(1)])
    with pytest.raises(ValueError, match="Duplicate"):
        load_feedback([tmp_path / "a.jsonl", tmp_path / "b.jsonl"], "human")


def test_loader_refuses_quarantined_files(tmp_path):
    (tmp_path / "quarantine").mkdir()
    with pytest.raises(QuarantinedDataError):
        read_jsonl(tmp_path / "quarantine" / "f.jsonl")


def test_export_only_takes_human_rows():
    engine = make_engine("sqlite://")
    init_db(engine)
    with make_session_factory(engine)() as s:
        a = Answer(question="How?", answer="Like this", chunk_ids=["p#001"], model="m", rag_version="v0")
        s.add(a)
        s.commit()
        s.add_all([Feedback(answer_id=a.id, rating=-1, comment="old v1 code", rater="rish"),
                   Feedback(answer_id=a.id, rating=1, source="synthetic")])
        s.commit()
        items = load_export_module().export_human(s)
    assert len(items) == 1
    assert items[0].id == "fb_0001" and items[0].source == "human" and items[0].rater == "rish"
    assert items[0].question == "How?" and items[0].chunk_ids == ["p#001"]
