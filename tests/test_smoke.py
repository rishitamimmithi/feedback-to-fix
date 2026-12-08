import json

from app.rag.loader import load_pages
from app.rag.smoke import build_messages, pick_best_page


def make_snapshot(tmp_path):
    pages = {
        "pipelines/compile.md": ('+++\ntitle = "Compile a Pipeline"\n+++\nUse compiler.Compiler().compile(pipeline)', "v2"),
        "trainer/overview.md": ('+++\ntitle = "Trainer Overview"\n+++\nDistributed training jobs.', "n/a"),
    }
    with open(tmp_path / "manifest.jsonl", "w") as f:
        for path, (text, version) in pages.items():
            (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / path).write_text(text)
            title = text.split('"')[1]
            f.write(json.dumps({"path": path, "title": title, "version": version}) + "\n")


def test_picks_obvious_page(tmp_path):
    make_snapshot(tmp_path)
    pages = load_pages(tmp_path)
    assert pick_best_page("How do I compile a pipeline?", pages)["path"] == "pipelines/compile.md"
    assert pick_best_page("distributed training", pages)["path"] == "trainer/overview.md"


def test_prompt_contains_question_and_doc(tmp_path):
    make_snapshot(tmp_path)
    page = load_pages(tmp_path)[0]
    msgs = build_messages("my question", page)
    assert "my question" in msgs[-1]["content"]
    assert page["path"] in msgs[-1]["content"]
