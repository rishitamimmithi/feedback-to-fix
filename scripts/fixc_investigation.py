"""Why did Fix C (title › heading prefix) lower v1-legacy top-1 results? Retrieval only, no LLM.

Run:  python scripts/fixc_investigation.py

For the 44 neutral in-scope questions, compare the baseline and fix_c top-1. For every question whose
top-1 version changed, score the old and the new top chunk in both indexes (cosine, normalised MiniLM).
Writes results/run_<date>/fixc_investigation.json.
"""

import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from fix_diagnostic import neutral_questions  # noqa: E402

from app.rag.embed import get_embedder  # noqa: E402
from app.rag.index import COLLECTION, CONTEXT_COLLECTION  # noqa: E402
from app.rag.loader import load_pages  # noqa: E402
from app.rag.pipeline import CONFIGS, _collection, retrieve_for  # noqa: E402

# Relevance of the NEW top-1 for the changed questions. An LLM judgment made during development by
# reading each chunk; NOT checked by Rishita. Kept here so the result file is regenerated, not hand-edited.
RELEVANCE_OF_NEW_TOP1 = {
    "How do I run a cleanup step even if the pipeline fails?": "partly relevant (control flow / ignore upstream failure)",
    "How do I run a pipeline locally without a Kubernetes cluster?": "not an answer (installation page)",
    "How do I authenticate the KFP client in a multi-user Kubeflow deployment?": "relevant (connect-api, outside-cluster auth)",
    "How do I request a GPU for a pipeline step?": "not relevant (API reference example usage)",
    "How do I set a timeout for a pipeline step?": "not relevant (Next steps link list)",
    "What is ML Metadata used for in Kubeflow Pipelines?": "relevant (concepts/metadata)",
}


def cosine(question_vec, collection, chunk_id) -> float:
    v = np.array(collection.get(ids=[chunk_id], include=["embeddings"])["embeddings"][0])
    return round(float(question_vec @ v), 3)


def main() -> None:
    emb = get_embedder()
    base_col, ctx_col = _collection(COLLECTION), _collection(CONTEXT_COLLECTION)
    flips, v1_top_pages = [], Counter()
    for q in neutral_questions():
        b, c = retrieve_for(q, CONFIGS["baseline"])[0], retrieve_for(q, CONFIGS["fix_c"])[0]
        if b.metadata["version"] == "v1-legacy":
            v1_top_pages[b.id.split("#")[0]] += 1
        if b.metadata["version"] == c.metadata["version"]:
            continue
        qv = np.array(emb([q])[0])
        flips.append({"q": q, "base_top": b.id, "base_top_v": b.metadata["version"], "ctx_top": c.id,
                      "ctx_top_v": c.metadata["version"],
                      "old_top_score_base": cosine(qv, base_col, b.id), "old_top_score_ctx": cosine(qv, ctx_col, b.id),
                      "new_top_score_base": cosine(qv, base_col, c.id), "new_top_score_ctx": cosine(qv, ctx_col, c.id),
                      "new_top1_relevance": RELEVANCE_OF_NEW_TOP1.get(q, "not judged")})
    v1_to_v2 = [f for f in flips if f["base_top_v"] == "v1-legacy"]
    legacy = [p for p in load_pages() if p["version"] == "v1-legacy"]
    report = {
        "run_date": date.today().isoformat(),
        "questions": "44 version-neutral in-scope questions of data/questions/questions_v1.jsonl",
        "questions_changed_top1_version": len(flips), "v1_to_v2": len(v1_to_v2), "v2_to_v1": len(flips) - len(v1_to_v2),
        "old_v1_top_score_drop": [round(f["old_top_score_base"] - f["old_top_score_ctx"], 3) for f in v1_to_v2],
        "new_v2_top_score_rise": [round(f["new_top_score_ctx"] - f["new_top_score_base"], 3) for f in v1_to_v2],
        "legacy_pages": len(legacy),
        "legacy_titles_mentioning_v1_or_legacy": sum(any(w in p["title"].lower() for w in ("v1", "legacy")) for p in legacy),
        "baseline_v1_top1_pages": dict(v1_top_pages.most_common()),
        "relevance_judged_by": "LLM judgment during development; not checked by Rishita",
        "flips": flips,
    }
    out = ROOT / "results" / f"run_{date.today().isoformat()}" / "fixc_investigation.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print({k: v for k, v in report.items() if k != "flips"})


if __name__ == "__main__":
    main()
