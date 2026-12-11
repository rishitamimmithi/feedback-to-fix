"""Step F: discover new problem types from units the taxonomy doesn't cover well.

Run:  python -m pipeline.discover propose --source synthetic
      python -m pipeline.discover apply results/run_<date>/phase5_proposals_<source>.yaml   (after Rishita decides)

propose: candidates (other / low-confidence) -> embeddings -> HDBSCAN -> LLM names each cluster -> YAML for review.
apply:   accepted proposals -> new taxonomy version (old one kept in taxonomy_versions/).
Nothing enters the taxonomy without a human decision (CLAUDE.md §4F).
"""

import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Callable

import numpy as np
import yaml
from pydantic import BaseModel, Field
from sklearn.cluster import HDBSCAN

from app.structured import InvalidOutput, StructuredResult, call_structured
from app.taxonomy import TAXONOMY_PATH, label_ids, render_for_prompt

ROOT = Path(__file__).resolve().parents[1]
PROMPT_VERSION = "v1"
PROMPT = ROOT / "prompts" / PROMPT_VERSION / "name_cluster.txt"
MIN_CLUSTER_SIZE = 4      # smallest group worth calling a pattern (tiny data; revisit with more human data)
MIN_FEEDBACK_ITEMS = 3    # a cluster must come from >= 3 different feedback items (Clio-style threshold)
SAMPLE_FOR_NAMING = 10


# ---------- 1. candidates ----------

def select_candidates(records: list[dict]) -> list[dict]:
    """Units the taxonomy handled badly: final label 'other', or low confidence. Praise is not a problem type."""
    out = []
    for r in records:
        for u in r.get("units") or []:
            if not u.get("label"):
                continue
            praise = u["label"] == "praise" and (u.get("zero_shot") or {}).get("label") == "praise"
            if not praise and (u["label"] == "other" or u.get("low_confidence")):
                out.append({**u, "feedback_id": r["feedback_id"]})
    return out


# ---------- 2. clustering ----------

def cluster_vectors(vectors: np.ndarray, min_cluster_size: int = MIN_CLUSTER_SIZE) -> np.ndarray:
    """HDBSCAN: picks the number of clusters itself; points that fit nowhere get -1 (noise)."""
    if len(vectors) < min_cluster_size:
        return np.full(len(vectors), -1)
    return HDBSCAN(min_cluster_size=min_cluster_size, metric="euclidean", copy=True).fit_predict(vectors)


def group_clusters(candidates: list[dict], vectors: np.ndarray, assignments: np.ndarray) -> tuple[list[dict], list[dict]]:
    """Return (clusters that pass the spread rule, noise units incl. clusters that fail it)."""
    clusters, noise = [], [c for c, a in zip(candidates, assignments) if a == -1]
    for cid in sorted(set(assignments) - {-1}):
        idx = np.where(assignments == cid)[0]
        members = [candidates[i] for i in idx]
        if len({m["feedback_id"] for m in members}) < MIN_FEEDBACK_ITEMS:
            noise.extend(members)          # one or two items repeating themselves is not a pattern
            continue
        centroid = vectors[idx].mean(axis=0)
        order = np.argsort(-vectors[idx] @ centroid)   # most typical members first
        clusters.append({
            "cluster": int(cid), "size": len(members),
            "feedback_items": len({m["feedback_id"] for m in members}),
            "current_labels": dict(Counter(m["label"] for m in members).most_common()),
            "members": [members[i] for i in order],
        })
    return clusters, noise


# ---------- 3. naming ----------

class ClusterName(BaseModel):
    coherent: bool
    covered_by: str | None
    name: str = Field(min_length=2, max_length=60)
    level1: str = Field(min_length=2, max_length=30)
    criterion: str = Field(min_length=10, max_length=300)
    example_unit_ids: list[str] = Field(min_length=1, max_length=3)


def naming_messages(cluster: dict, tax: dict) -> list[dict]:
    """Chat messages asking the LLM to name one cluster of units."""
    system = PROMPT.read_text(encoding="utf-8").replace("{taxonomy}", render_for_prompt(tax))
    units = "\n".join(f"- {m['unit_id']}: {m['text']}" for m in cluster["members"][:SAMPLE_FOR_NAMING])
    return [{"role": "system", "content": system},
            {"role": "user", "content": f"Cluster with {cluster['size']} units (showing up to {SAMPLE_FOR_NAMING}):\n{units}"}]


def name_cluster(cluster: dict, tax: dict, chat_fn: Callable) -> StructuredResult[ClusterName]:
    """Ask the LLM for a name and criterion for one cluster."""
    shown = {m["unit_id"] for m in cluster["members"][:SAMPLE_FOR_NAMING]}
    allowed = set(label_ids(tax))

    def check(out: ClusterName) -> None:
        if not set(out.example_unit_ids) <= shown:
            raise InvalidOutput(f"example_unit_ids must come from the list shown: {sorted(shown)}")
        if out.covered_by is not None and out.covered_by not in allowed:
            raise InvalidOutput(f"covered_by must be null or one of {sorted(allowed)}")
    return call_structured(naming_messages(cluster, tax), ClusterName, chat_fn, purpose="name_cluster", check=check)


def build_proposals(clusters: list[dict], noise: list[dict], names: list, source: str, tax: dict) -> dict:
    """The proposals file: one entry per cluster, decision 'pending' until a human decides."""
    proposals = []
    for i, (c, n) in enumerate(zip(clusters, names), 1):
        texts = {m["unit_id"]: m["text"] for m in c["members"]}
        proposals.append({
            "proposal_id": f"p{i:02d}",
            "name": n.name if n else None, "level1": n.level1 if n else None,
            "criterion": n.criterion if n else None,
            "coherent": n.coherent if n else None, "covered_by": n.covered_by if n else None,
            "size": c["size"], "feedback_items": c["feedback_items"], "current_labels": c["current_labels"],
            "examples": [{"unit_id": u, "text": texts[u]} for u in (n.example_unit_ids if n else [])],
            "all_units": [f"{m['unit_id']}: {m['text']}" for m in c["members"]],
            # Rishita fills these in: accept | reject. Only "accept" is applied.
            "decision": "pending", "label_id_if_accepted": None, "note": "",
        })
    doc = {
        "source": source, "created": date.today().isoformat(), "taxonomy_version": tax["version"],
        "prompt_version": PROMPT_VERSION, "how_to_decide": (
            "For each proposal set decision to accept or reject. For accept, set label_id_if_accepted "
            "(e.g. answer.false_refusal). Proposals with covered_by set are mislabelling signals, usually reject."),
        "proposals": proposals,
        "noise_bucket": {"note": "Units that fit no cluster. Read them: real problems can hide here (Dai et al. 2025).",
                         "size": len(noise), "units": [f"{m['unit_id']}: {m['text']}" for m in noise]},
    }
    if source == "synthetic":
        doc["status"] = "SYNTHETIC — not a headline result"
    return doc


# ---------- 4. apply decisions ----------

def apply_decisions(proposals_doc: dict, tax: dict, today: str) -> dict:
    """Return a NEW taxonomy dict with accepted proposals added. Raises if nothing was decided."""
    accepted = [p for p in proposals_doc["proposals"] if p["decision"] == "accept"]
    decided = [p for p in proposals_doc["proposals"] if p["decision"] in ("accept", "reject")]
    if not decided:
        raise ValueError("No proposal has decision accept/reject yet. Edit the YAML first.")
    if not accepted:
        return tax   # all rejected: the taxonomy stays at its current version
    existing = set(label_ids(tax))
    new_labels = []
    for p in accepted:
        lid = p.get("label_id_if_accepted")
        if not lid or lid in existing:
            raise ValueError(f"{p['proposal_id']}: set a new, unique label_id_if_accepted (got {lid!r})")
        existing.add(lid)
        new_labels.append({"id": lid, "level1": p["level1"], "level2": p["name"].lower(), "definition": p["criterion"],
                           "discovered_from": proposals_doc["source"], "approved": today, "proposal": p["proposal_id"]})
    labels = [l for l in tax["labels"] if l["id"] != "other"] + new_labels + [l for l in tax["labels"] if l["id"] == "other"]
    return {"version": tax["version"] + 1, "labels": labels}


# ---------- CLI ----------

def propose(source: str, chat_fn: Callable, units_file: str | None = None) -> Path:
    """Cluster the unclassified units, name the clusters, write the proposals file."""
    from app.rag.embed import get_embedder
    from app.taxonomy import load_taxonomy
    from pipeline.units import load_units, variant
    records = load_units(source, units_file, ROOT)
    tax = load_taxonomy()
    candidates = select_candidates(records)
    vectors = np.array(get_embedder()([c["text"] for c in candidates]))
    clusters, noise = group_clusters(candidates, vectors, cluster_vectors(vectors))
    names = [name_cluster(c, tax, chat_fn).value for c in clusters]
    doc = build_proposals(clusters, noise, names, source, tax)
    doc["candidates"] = len(candidates)
    doc["units_file"] = units_file or f"units_{source}_v1.jsonl"
    out = ROOT / "results" / f"run_{date.today().isoformat()}" / f"phase5_proposals_{source}{variant(source, units_file)}.yaml"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
    print(f"{len(candidates)} candidates -> {len(clusters)} clusters + {len(noise)} noise units. Wrote {out}")
    return out


def apply(path: Path) -> None:
    """Write the accepted proposals into a new taxonomy version."""
    tax = yaml.safe_load(TAXONOMY_PATH.read_text(encoding="utf-8"))
    new = apply_decisions(yaml.safe_load(Path(path).read_text(encoding="utf-8")), tax, date.today().isoformat())
    if new is tax:
        print(f"No proposal accepted: taxonomy.yaml stays at v{tax['version']}.")
        return
    history = ROOT / "taxonomy_versions"
    history.mkdir(exist_ok=True)
    (history / f"v{tax['version']}.yaml").write_text(TAXONOMY_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    header = f"# Taxonomy v{new['version']} ({date.today().isoformat()}): v{tax['version']} + labels accepted from {path}\n"
    TAXONOMY_PATH.write_text(header + yaml.safe_dump(new, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
    print(f"taxonomy.yaml is now v{new['version']} ({len(new['labels'])} labels); v{tax['version']} saved in {history}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("propose")
    p.add_argument("--source", choices=["synthetic", "human"], required=True)
    p.add_argument("--units-file", default=None, help="units file in data/processed/ (e.g. a --reclassify output)")
    a = sub.add_parser("apply")
    a.add_argument("proposals")
    args = ap.parse_args()
    if args.cmd == "propose":
        from app.llm import chat
        from app.ratelimit import exit_if_rate_limited
        # ~1 call per cluster, so a stopped run simply starts again from the top
        exit_if_rate_limited(lambda: propose(args.source, chat, args.units_file),
                             f"python -m pipeline.discover propose --source {args.source}")
    else:
        apply(Path(args.proposals))


if __name__ == "__main__":
    main()
