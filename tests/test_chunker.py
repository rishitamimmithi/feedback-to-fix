from app.rag.chunker import chunk_page, clean_markdown, group_prose, split_sections

PAGE_TEXT = '''+++
title = "Compile a Pipeline"
weight = 1
+++

{{% kfp-v2-keywords %}}

Intro paragraph.

## Overview

Compile the pipeline with:

```python
# not a heading, this is a comment inside code
compiler.Compiler().compile(my_pipeline, package_path="p.yaml")
```

Then submit it.
'''


def make_page(text=PAGE_TEXT):
    return {"path": "pipelines/compile.md", "version": "v2", "section": "pipelines",
            "title": "Compile a Pipeline", "text": text}


def test_front_matter_and_shortcodes_removed():
    body = clean_markdown(PAGE_TEXT)
    assert "+++" not in body and "weight" not in body and "{{%" not in body


def test_hash_inside_code_is_not_a_heading():
    headings = [h for h, _ in split_sections(clean_markdown(PAGE_TEXT))]
    assert headings == ["", "Overview"]


def test_chunks_keep_page_order_and_ids():
    chunks = chunk_page(make_page())
    assert [c.kind for c in chunks] == ["prose", "prose", "code", "prose"]
    assert [c.id for c in chunks] == [f"pipelines/compile.md#{i:03d}" for i in range(4)]
    assert all(c.version == "v2" for c in chunks)


def test_deliberate_bug_lead_in_is_separated_from_its_code():
    # Baseline behaviour on purpose (docs-agent #342): the lead-in and its code are different chunks.
    chunks = chunk_page(make_page())
    lead_in = next(c for c in chunks if c.text.endswith("with:"))
    assert "compiler.Compiler" not in lead_in.text


def test_deliberate_bug_code_chunk_has_no_heading():
    # Prose gets its heading prefix; code does not (docs-agent #295).
    chunks = chunk_page(make_page())
    code = next(c for c in chunks if c.kind == "code")
    prose = chunks[1]
    assert prose.text.startswith("Overview\n")
    assert code.text.startswith("```") and code.heading == "Overview"


def test_paragraphs_are_grouped_up_to_the_limit():
    assert group_prose(["a" * 40, "b" * 40, "c" * 40], max_chars=100) == ["a" * 40 + "\n\n" + "b" * 40, "c" * 40]


def test_deliberate_bug_long_table_is_cut_mid_row():
    table = "\n".join(f"| row {i} | value {i} |" for i in range(30))
    pieces = group_prose([table], max_chars=100)
    assert len(pieces) > 1
    assert all(len(p) <= 100 for p in pieces)
    # At least one cut lands mid-row: some piece after the first doesn't start at a row boundary.
    assert any(not p.startswith("| row") for p in pieces[1:])
