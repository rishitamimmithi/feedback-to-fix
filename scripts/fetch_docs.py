"""Download a snapshot of the Kubeflow docs we use as the RAG corpus.

Run:  python scripts/fetch_docs.py

What it does:
1. Shallow, sparse `git clone` of github.com/kubeflow/website (only the folders we need).
2. Copies the markdown pages into data/docs_snapshot/<section>/...
3. Writes manifest.jsonl (one line per page: path, section, version, title, bytes).
4. Writes SNAPSHOT_INFO.md (source, commit hash, date, licence, counts).

Uses only the Python standard library + git, so it works before the venv exists.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

REPO_URL = "https://github.com/kubeflow/website.git"
DOCS_ROOT = "content/en/docs/components"
# Sections we keep. Pipelines includes the deprecated legacy-v1 pages on purpose:
# they let us reproduce "version confusion" bugs.
SECTIONS = ["pipelines", "trainer"]

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = PROJECT_ROOT / "data" / "docs_snapshot"


def guess_version(rel_path: str) -> str:
    """Tag a page with the product version it documents.

    We tag by folder, not by reading the text, because the folder is how
    the Kubeflow site itself separates old (v1) from current (v2) docs.
    """
    if rel_path.startswith("pipelines/legacy-v1/"):
        return "v1-legacy"
    if rel_path.startswith("pipelines/"):
        return "v2"
    return "n/a"


def read_title(text: str) -> str:
    """Pull the title out of Hugo TOML front matter (+++ ... title = "X" ... +++)."""
    match = re.search(r'^title\s*=\s*"(.*?)"', text, flags=re.MULTILINE)
    return match.group(1) if match else ""


def clone_sparse(dest: Path) -> str:
    """Clone only the folders we need. Returns the commit hash."""
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse", REPO_URL, str(dest)],
        check=True,
    )
    folders = [f"{DOCS_ROOT}/{s}" for s in SECTIONS]
    subprocess.run(["git", "-C", str(dest), "sparse-checkout", "set", *folders, "LICENSE"], check=True)
    result = subprocess.run(
        ["git", "-C", str(dest), "log", "-1", "--format=%H %cs"],
        check=True, capture_output=True, text=True,
    )
    return result.stdout.strip()


def copy_pages(repo: Path) -> list[dict]:
    """Copy every .md page into OUT_DIR and return manifest rows."""
    rows = []
    src_root = repo / DOCS_ROOT
    for src in sorted(src_root.rglob("*.md")):
        rel = src.relative_to(src_root).as_posix()
        dst = OUT_DIR / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        text = src.read_text(encoding="utf-8")
        rows.append({
            "path": rel,
            "section": rel.split("/")[0],
            "version": guess_version(rel),
            "title": read_title(text),
            "bytes": len(text.encode("utf-8")),
        })
    return rows


def write_info(rows: list[dict], commit: str) -> None:
    commit_hash, commit_date = commit.split()
    counts = {}
    for r in rows:
        key = (r["section"], r["version"])
        counts[key] = counts.get(key, 0) + 1
    count_lines = "\n".join(f"| {s} | {v} | {n} |" for (s, v), n in sorted(counts.items()))
    info = f"""# Docs snapshot info

- **Source:** {REPO_URL} (folders: {", ".join(f"{DOCS_ROOT}/{s}" for s in SECTIONS)})
- **Commit:** `{commit_hash}` (commit date {commit_date})
- **Downloaded:** {date.today().isoformat()} by `scripts/fetch_docs.py`
- **Licence:** Creative Commons Attribution 4.0 International (CC BY 4.0), per the LICENSE file
  in kubeflow/website. Attribution: "Kubeflow documentation (github.com/kubeflow/website), CC BY 4.0".
  We redistribute the pages unchanged, for research use.
- **Pages:** {len(rows)} markdown files, {sum(r["bytes"] for r in rows):,} bytes in total.
- **Note:** Kubeflow Trainer's full docs live on a separate site (trainer.kubeflow.org);
  only the overview pages from kubeflow/website are included here.

| Section | Version tag | Pages |
|---|---|---|
{count_lines}

`manifest.jsonl` lists every page with its `version` tag (v2 / v1-legacy / n/a).
"""
    (OUT_DIR / "SNAPSHOT_INFO.md").write_text(info, encoding="utf-8")


def main() -> None:
    if OUT_DIR.exists() and any(OUT_DIR.iterdir()):
        sys.exit(f"{OUT_DIR} is not empty. Delete it yourself if you want a fresh snapshot.")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "website"
        commit = clone_sparse(repo)
        rows = copy_pages(repo)
        shutil.copyfile(repo / "LICENSE", OUT_DIR / "LICENSE")
    with open(OUT_DIR / "manifest.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    write_info(rows, commit)
    print(f"Saved {len(rows)} pages to {OUT_DIR} (commit {commit})")


if __name__ == "__main__":
    main()
