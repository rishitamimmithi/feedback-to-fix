import importlib.util

from app.feedback.schema import FeedbackItem


def load_module():
    spec = importlib.util.spec_from_file_location("style_stats", "scripts/style_stats.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def item(comment, rating=-1, edited=None):
    return FeedbackItem(id="x", source="human", question="q", answer="a", chunk_ids=[], rag_version="v",
                        answer_model="m", rating=rating, comment=comment, edited_answer=edited, created_at="t")


def test_style_stats():
    stats = load_module().style_stats([
        item("wrong flag"),
        item("Please show the code.\nAlso the link is broken.", rating=0, edited="fixed"),
        item(None, rating=1),
    ])
    assert stats["n_items"] == 3 and stats["pct_with_comment"] == 66.7
    assert stats["comment_chars_median"] == (10 + 46) / 2
    assert stats["pct_comments_with_please"] == 50.0 and stats["pct_comments_multiline"] == 50.0
    assert stats["pct_comments_all_lowercase"] == 50.0 and stats["pct_with_edited_answer"] == 33.3
    assert stats["ratings"] == {"-1": 1, "0": 1, "1": 1}
