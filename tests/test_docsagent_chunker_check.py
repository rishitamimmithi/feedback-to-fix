import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("dacheck", Path(__file__).parents[1] / "scripts" / "docsagent_chunker_check.py")
dac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dac)


def ch(kind, text, path=""):
    return {"type": kind, "text": text, "section_path": path}


def test_counts_lead_ins_followed_by_code_and_code_with_heading_prefix():
    page_a = [ch("text", "Install it:"), ch("code", "pip install kfp"), ch("text", "Then run:"), ch("text", "more prose"),
              ch("code", "kfp run", "A > B")]
    page_b = [ch("code", "A > B\nprefixed code", "A > B"), ch("text", "Last line:")]          # lead-in at the end
    r = dac.count_structure([page_a, page_b])
    assert r == {"files": 2, "chunks": 7, "code_chunks": 3, "code_with_heading_prefix": 1,
                 "lead_in_chunks": 3, "lead_in_followed_by_code": 1}


def test_stubs_strip_front_matter_and_let_the_chunker_module_import(tmp_path):
    import sys
    saved = {k: sys.modules.get(k) for k in ("frontmatter", "html_table_rescuer", "markdownify")}
    try:
        dac.install_stubs()
        meta, body = sys.modules["frontmatter"].parse("+++\ntitle = 'x'\n+++\nBody text\n")
        assert body == "Body text\n"
        assert sys.modules["markdownify"].markdownify("<b>x</b>") == "<b>x</b>"
    finally:
        for k, v in saved.items():
            sys.modules.pop(k, None) if v is None else sys.modules.__setitem__(k, v)
        sys.modules.pop("frontmatter.default_handlers", None)
