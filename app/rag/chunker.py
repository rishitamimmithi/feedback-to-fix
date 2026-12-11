"""Split documentation pages into chunks for embedding (baseline "v0").

How it works:
1. Remove the Hugo front matter (+++ ... +++) and shortcode tags ({{% ... %}}).
2. Split the page into sections at markdown headings (#, ##, ...).
3. Inside a section, separate fenced code blocks from prose.
4. Group prose paragraphs into chunks of at most MAX_CHARS characters.

This baseline is DELIBERATELY naive in three realistic ways. They mirror bugs
reported in Kubeflow docs-agent, and later phases must detect and fix them:
- BUG "lead-in without code": a code block is its own chunk, so the sentence
  "Compile it with:" and the code it introduces are stored apart (docs-agent #342).
- BUG "context-blind code": prose chunks start with their heading, code chunks
  do not, so a code chunk doesn't say which page or topic it belongs to (#295).
- BUG "table cut": a paragraph longer than MAX_CHARS (usually a big table) is
  cut every MAX_CHARS characters, even mid-row (#345, #333).
Do not "fix" these here; the fixes are Phase 6 experiments. The one exception is the opt-in
`context_headers=True` (Fix C), which is off by default so the baseline stays buggy.
"""

import re
from dataclasses import dataclass

MAX_CHARS = 1000  # same order as docs-agent's chunk size (1000)

FRONT_MATTER = re.compile(r"\A\+\+\+.*?\n\+\+\+\s*\n", flags=re.DOTALL)
SHORTCODE = re.compile(r"\{\{[<%].*?[>%]\}\}")
HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")


@dataclass
class Chunk:
    id: str        # "<page path>#<number>", stable across rebuilds of the same snapshot
    text: str      # what gets embedded and shown to the LLM
    path: str
    version: str   # v2 / v1-legacy / n/a (from the manifest)
    section: str   # pipelines / trainer
    title: str     # page title
    heading: str   # nearest heading above the chunk ("" before the first heading)
    kind: str      # "prose" or "code"

    def metadata(self) -> dict:
        """Everything except id and text, for the vector store."""
        return {k: getattr(self, k) for k in ("path", "version", "section", "title", "heading", "kind")}


def clean_markdown(raw: str) -> str:
    """Drop front matter and shortcode tags (the text between paired shortcodes is kept)."""
    body = FRONT_MATTER.sub("", raw, count=1)
    return SHORTCODE.sub("", body)


def split_sections(body: str) -> list[tuple[str, list[str]]]:
    """Return [(heading, lines)]. Lines starting with '#' inside code fences are not headings."""
    sections = [("", [])]
    in_code = False
    for line in body.splitlines():
        if FENCE.match(line):
            in_code = not in_code
        match = None if in_code else HEADING.match(line)
        if match:
            sections.append((match.group(2), []))
        else:
            sections[-1][1].append(line)
    return sections


def split_blocks(lines: list[str]) -> list[tuple[str, str]]:
    """Turn a section's lines into [(kind, text)] blocks: whole code fences, or prose paragraphs."""
    blocks, prose, code = [], [], None
    for line in lines:
        if code is not None:                      # inside a code fence
            code.append(line)
            if FENCE.match(line):
                blocks.append(("code", "\n".join(code)))
                code = None
        elif FENCE.match(line):                   # a code fence starts
            if prose:
                blocks.append(("prose", "\n".join(prose)))
                prose = []
            code = [line]
        elif line.strip() == "":                  # blank line ends a paragraph
            if prose:
                blocks.append(("prose", "\n".join(prose)))
                prose = []
        else:
            prose.append(line)
    if code:                                      # unclosed fence: keep it anyway
        blocks.append(("code", "\n".join(code)))
    if prose:
        blocks.append(("prose", "\n".join(prose)))
    return [(kind, text.strip()) for kind, text in blocks if text.strip()]


def group_prose(paragraphs: list[str], max_chars: int = MAX_CHARS) -> list[str]:
    """Join paragraphs into pieces of at most max_chars; hard-cut any single paragraph that is longer."""
    pieces, current = [], ""
    for para in paragraphs:
        if len(para) > max_chars:                 # BUG "table cut" lives here, on purpose
            if current:
                pieces.append(current)
                current = ""
            pieces.extend(para[i:i + max_chars] for i in range(0, len(para), max_chars))
        elif current and len(current) + 2 + len(para) > max_chars:
            pieces.append(current)
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        pieces.append(current)
    return pieces


def chunk_page(page: dict, max_chars: int = MAX_CHARS, context_headers: bool = False) -> list[Chunk]:
    """Chunk one page dict from the loader (needs path, version, section, title, text).

    context_headers=True is Fix C: every chunk, code included, starts with "page title › heading",
    so a chunk says what it is about even out of context (docs-agent #295, Contextual Retrieval).
    """
    pieces: list[tuple[str, str, str]] = []       # (heading, kind, text) in page order
    for heading, lines in split_sections(clean_markdown(page["text"])):
        paragraphs: list[str] = []
        for kind, text in split_blocks(lines):
            if kind == "code":
                # Flush the prose that came before, so page order is kept.
                pieces += [(heading, "prose", p) for p in group_prose(paragraphs, max_chars)]
                paragraphs = []
                pieces.append((heading, "code", text))   # no heading prefix: BUG "context-blind code"
            else:
                paragraphs.append(text)
        pieces += [(heading, "prose", p) for p in group_prose(paragraphs, max_chars)]

    chunks = []
    for i, (heading, kind, text) in enumerate(pieces):
        if context_headers:
            text = f"{page['title']} › {heading}\n{text}" if heading else f"{page['title']}\n{text}"
        elif kind == "prose" and heading:
            text = f"{heading}\n{text}"
        chunks.append(Chunk(
            id=f"{page['path']}#{i:03d}", text=text, path=page["path"], version=page["version"],
            section=page["section"], title=page["title"], heading=heading, kind=kind,
        ))
    return chunks


def chunk_pages(pages: list[dict], max_chars: int = MAX_CHARS, context_headers: bool = False) -> list[Chunk]:
    """Chunk every page of the snapshot."""
    return [c for page in pages for c in chunk_page(page, max_chars, context_headers)]
