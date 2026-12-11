"""Run docs-agent's own chunker on our docs snapshot and count the chunk-structure bugs we found in our RAG.

Run:  git clone https://github.com/kubeflow/docs-agent.git /some/dir && git -C /some/dir checkout 4a04560
      python3 -I scripts/docsagent_chunker_check.py /some/dir/docs-agent-mcp/pipelines/utils [out.json]

Why not run docs-agent's retrieval: it needs Milvus plus an embeddings service and packages we don't
have (pymilvus, ...). Its chunker needs python-frontmatter, html_table_rescuer, markdownify and bs4. We add no
dependencies, so the first three are replaced by stubs here and files with HTML tables (which need bs4) are
skipped and counted. The stubs only affect front-matter stripping and HTML tables, not how code fences and
lead-ins are split. This is a PARTIAL reproduction at the chunk level: it says nothing about ranking.

Counts: code chunks that carry the heading prefix; "lead-in" prose chunks (ending in ":") that are
followed directly by a code chunk (docs-agent #342). Our own chunker's numbers are in
results/run_2026-12-08/answer_and_chunk_checks.json.
"""

import json
import re
import sys
import types
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "data" / "docs_snapshot"


def install_stubs() -> None:
    """Stand-ins for packages docs-agent's chunker imports but we have not installed."""
    def parse(text, handler=None):
        m = re.match(r"^(---|\+\+\+)\s*\n(.*?)\n\1\s*\n(.*)$", text, re.S)
        return ({}, m.group(3)) if m else ({}, text)

    class Any(type):
        def __getattr__(cls, name):
            return name

    fm = types.ModuleType("frontmatter")
    fm.parse = parse
    handlers = types.ModuleType("frontmatter.default_handlers")
    handlers.TOMLHandler = handlers.YAMLHandler = type("Handler", (), {})
    rescuer = types.ModuleType("html_table_rescuer")
    for name in ("ParseConfig", "RowspanStrategy", "TableParser"):
        setattr(rescuer, name, Any(name, (), {"__init__": lambda self, *a, **k: None}))
    mk = types.ModuleType("markdownify")
    mk.markdownify = lambda html, **k: html
    sys.modules.update({"frontmatter": fm, "frontmatter.default_handlers": handlers,
                        "html_table_rescuer": rescuer, "markdownify": mk})


def count_structure(chunk_lists: list[list[dict]]) -> dict:
    """chunk_lists: one list of {type, text, section_path} per file, in page order. Pure counting."""
    out = {"files": len(chunk_lists), "chunks": 0, "code_chunks": 0, "code_with_heading_prefix": 0,
           "lead_in_chunks": 0, "lead_in_followed_by_code": 0}
    for chunks in chunk_lists:
        out["chunks"] += len(chunks)
        for i, ch in enumerate(chunks):
            if ch["type"] == "code":
                out["code_chunks"] += 1
                out["code_with_heading_prefix"] += bool(ch["section_path"]) and ch["text"].startswith(ch["section_path"])
            elif ch["type"] == "text" and ch["text"].rstrip().endswith(":"):
                out["lead_in_chunks"] += 1
                out["lead_in_followed_by_code"] += i + 1 < len(chunks) and chunks[i + 1]["type"] == "code"
    return out


def docsagent_chunks(utils: Path, files: list[Path]) -> tuple[list[list[dict]], list[str]]:
    sys.path.insert(0, str(utils))
    install_stubs()
    import canonical_rag_ingest as c
    done, skipped = [], []
    for f in files:
        try:
            chunks = c.chunk_canonical_document(c.parse_canonical_document(f.read_text(encoding="utf-8")))
        except ModuleNotFoundError as exc:      # bs4: pages with HTML tables
            skipped.append(f"{f.relative_to(DOCS)} ({exc.name})")
            continue
        done.append([{"type": x["chunk_type"], "text": x["content_text"], "section_path": x["section_path"]} for x in chunks])
    return done, skipped


def main() -> None:
    utils = Path(sys.argv[1])
    files = sorted(p for p in DOCS.rglob("*.md") if p.name != "SNAPSHOT_INFO.md")
    chunks, skipped = docsagent_chunks(utils, files)
    report = {"run_date": date.today().isoformat(), "docs_agent_commit": "4a04560 (checked out by the caller)",
              "status": "partial reproduction: chunk structure only, 3 packages stubbed, pages with HTML tables skipped",
              "files_total": len(files), "files_skipped_html_tables": len(skipped),
              "docs_agent": count_structure(chunks), "skipped": skipped}
    print(json.dumps({k: v for k, v in report.items() if k != "skipped"}, indent=1))
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
