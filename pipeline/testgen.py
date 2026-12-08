"""Step G: turn reported problems into regression tests (YAML data), then keep only valid ones.

Run:  python -m pipeline.testgen --source synthetic

One test per question that has problem units. The LLM proposes checks from a fixed menu; deterministic
code then rejects tests that could never pass (paths not in the snapshot, required strings not in the docs).
Output: regression_tests/<source>/tests_v1.yaml and rejected_v1.yaml (with reasons).
"""

import argparse
import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Callable

import yaml
from pydantic import BaseModel, Field

from app.rag.loader import load_pages
from app.structured import InvalidOutput, call_structured
from app.textnorm import normalize

ROOT = Path(__file__).resolve().parents[1]
PROMPT_VERSION = "v1"
PROMPT = ROOT / "prompts" / PROMPT_VERSION / "testgen_system.txt"
NON_PROBLEM_LABELS = {"praise"}


class TestSpec(BaseModel):
    question: str
    must_retrieve_from: list[str] = Field(default_factory=list, max_length=3)
    must_not_retrieve_from: list[str] = Field(default_factory=list, max_length=3)
    answer_must_contain_code: bool | None = None
    answer_must_contain: list[str] = Field(default_factory=list, max_length=3)
    answer_must_not_contain: list[str] = Field(default_factory=list, max_length=3)
    must_not_refuse: bool | None = None
    rationale: str = Field(min_length=5, max_length=400)


def folders(pages: list[dict]) -> list[str]:
    """Every folder prefix in the snapshot, e.g. 'pipelines/legacy-v1/sdk/'."""
    out = set()
    for p in pages:
        parts = p["path"].split("/")[:-1]
        out.update("/".join(parts[:i]) + "/" for i in range(1, len(parts) + 1))
    return sorted(out)


def group_problems(records: list[dict], items: dict) -> dict[str, dict]:
    """question -> {problems, feedback ids, a representative answer row}. Only units with a problem label."""
    groups: dict[str, dict] = defaultdict(lambda: {"problems": [], "feedback_ids": []})
    for r in records:
        item = items[r["feedback_id"]]
        probs = [u for u in (r["units"] or []) if u.get("label") and u["label"] not in NON_PROBLEM_LABELS
                 and u["polarity"] == "problem"]
        if probs:
            g = groups[item.question]
            g["problems"] += [{"text": u["text"], "label": u["label"]} for u in probs]
            g["feedback_ids"].append(item.id)
            g.setdefault("item", item)
    return dict(groups)


def build_messages(question: str, group: dict, folder_list: list[str]) -> list[dict]:
    item = group["item"]
    problems = "\n".join(f"- [{p['label']}] {p['text']}" for p in group["problems"])
    user = (f"QUESTION: {question}\n\nCHATBOT ANSWER (cut):\n{item.answer[:800]}\n\n"
            f"RETRIEVED CHUNKS: {', '.join(item.chunk_ids)}\n\nREPORTED PROBLEMS:\n{problems}\n\n"
            f"DOC FOLDERS YOU MAY USE:\n" + "\n".join(folder_list))
    return [{"role": "system", "content": PROMPT.read_text(encoding="utf-8").strip()}, {"role": "user", "content": user}]


def validity_problems(spec: TestSpec, question: str, pages: list[dict]) -> list[str]:
    """Why a test can never be a fair check (empty list = valid)."""
    reasons = []
    paths = [p["path"] for p in pages]
    if normalize(spec.question) != normalize(question):
        reasons.append("question was changed")
    checks = [spec.must_retrieve_from, spec.must_not_retrieve_from, spec.answer_must_contain,
              spec.answer_must_not_contain, spec.answer_must_contain_code, spec.must_not_refuse]
    if not any(checks):
        reasons.append("no checks")
    for prefix in spec.must_retrieve_from + spec.must_not_retrieve_from:
        if not any(p.startswith(prefix) for p in paths):
            reasons.append(f"path prefix not in snapshot: {prefix}")
    if set(spec.must_retrieve_from) & set(spec.must_not_retrieve_from):
        reasons.append("same prefix required and forbidden")
    corpus = normalize(" ".join(p["text"] for p in pages if p["version"] != "v1-legacy"))
    for s in spec.answer_must_contain:
        if len(s.strip()) < 3 or normalize(s) not in corpus:
            reasons.append(f"required string not in current docs: {s!r}")  # e.g. a fix the user imagined
    return reasons


def generate(source: str, chat_fn: Callable) -> dict:
    from app.feedback.load import load_human, load_synthetic
    items = {i.id: i for i in (load_synthetic() if source == "synthetic" else load_human())}
    records = [json.loads(l) for l in (ROOT / "data" / "processed" / f"units_{source}_v1.jsonl").read_text().splitlines()]
    pages = load_pages()
    folder_list = folders(pages)
    valid, rejected, failed_calls = [], [], 0
    for n, (question, group) in enumerate(sorted(group_problems(records, items).items()), 1):
        res = call_structured(build_messages(question, group, folder_list), TestSpec, chat_fn, purpose="testgen")
        if res.value is None:
            failed_calls += 1
            continue
        spec = res.value.model_dump()
        test = {"id": f"t_{n:03d}", **spec, "source_feedback": group["feedback_ids"],
                "labels": sorted({p["label"] for p in group["problems"]})}
        reasons = validity_problems(res.value, question, pages)
        (rejected if reasons else valid).append({**test, "rejected_because": reasons} if reasons else test)
        print(f"  t_{n:03d} {'REJECTED ' + str(reasons) if reasons else 'ok'}", flush=True)
    out_dir = ROOT / "regression_tests" / source
    out_dir.mkdir(parents=True, exist_ok=True)
    header = {"source": source, "generated": date.today().isoformat(), "prompt_version": PROMPT_VERSION}
    if source == "synthetic":
        header["status"] = "SYNTHETIC — not a headline result"
    (out_dir / "tests_v1.yaml").write_text(yaml.safe_dump({**header, "tests": valid}, sort_keys=False, allow_unicode=True, width=120))
    (out_dir / "rejected_v1.yaml").write_text(yaml.safe_dump({**header, "tests": rejected}, sort_keys=False, allow_unicode=True, width=120))
    summary = {"questions_with_problems": len(valid) + len(rejected) + failed_calls, "valid": len(valid),
               "rejected": len(rejected), "generation_failed": failed_calls}
    print(json.dumps(summary))
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["synthetic", "human"], required=True)
    args = ap.parse_args()
    from app.llm import chat
    generate(args.source, chat)


if __name__ == "__main__":
    main()
