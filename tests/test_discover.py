import json

import numpy as np
import pytest

from app.taxonomy import load_taxonomy
from pipeline import discover as d

TAX = load_taxonomy()


def unit(uid, fid, label, text="t", low=False, zs=None):
    return {"unit_id": uid, "feedback_id": fid, "text": text, "label": label, "low_confidence": low,
            "zero_shot": {"label": zs or label, "confidence": "high"}}


def test_select_candidates():
    records = [{"feedback_id": "f1", "units": [
        unit("f1_u1", "f1", "other"), unit("f1_u2", "f1", "answer.wrong_command"),
        unit("f1_u3", "f1", "answer.wrong_command", low=True), unit("f1_u4", "f1", "praise", low=True),
        unit("f1_u5", "f1", "praise", low=True, zs="other")]}, {"feedback_id": "f2", "units": None}]
    ids = [c["unit_id"] for c in d.select_candidates(records)]
    assert ids == ["f1_u1", "f1_u3", "f1_u5"]  # agreed praise is never a candidate


def test_clusters_need_items_from_several_feedback_items():
    # two tight groups of 4: group A spread over 4 items, group B all from one verbose item
    rng = np.random.default_rng(0)
    a = rng.normal([5, 0], 0.05, size=(4, 2)); b = rng.normal([0, 5], 0.05, size=(4, 2))
    vectors = np.vstack([a, b])
    cands = [unit(f"a{i}", f"fa{i}", "other") for i in range(4)] + [unit(f"b{i}", "fb", "other") for i in range(4)]
    clusters, noise = d.group_clusters(cands, vectors, d.cluster_vectors(vectors, min_cluster_size=3))
    assert len(clusters) == 1 and clusters[0]["feedback_items"] == 4
    assert {n["unit_id"] for n in noise} == {"b0", "b1", "b2", "b3"}


def test_too_few_points_are_all_noise():
    assert list(d.cluster_vectors(np.zeros((2, 3)))) == [-1, -1]


def cluster_fixture():
    members = [unit(f"u{i}", f"f{i}", "other", text=f"bot said it could not find it #{i}") for i in range(5)]
    return {"cluster": 0, "size": 5, "feedback_items": 5, "current_labels": {"other": 5}, "members": members}


def fake_chat(*replies):
    it = iter(replies)
    return lambda messages, purpose, extra_body=None, **kw: next(it)


GOOD = {"coherent": True, "covered_by": None, "name": "False refusal", "level1": "Answer",
        "criterion": "A unit belongs here if the bot said the docs lack an answer they contain.", "example_unit_ids": ["u0", "u1"]}


def test_naming_rejects_unknown_examples_and_labels_then_accepts():
    bad1 = {**GOOD, "example_unit_ids": ["zzz"]}
    bad2 = {**GOOD, "covered_by": "not.a.label"}
    r = d.name_cluster(cluster_fixture(), TAX, fake_chat(json.dumps(bad1), json.dumps(bad2), json.dumps(GOOD)))
    assert r.value.name == "False refusal" and r.attempts == 3


def test_proposals_doc_and_apply():
    c = cluster_fixture()
    doc = d.build_proposals([c], [unit("n1", "f9", "other", text="random")], [d.ClusterName(**GOOD)], "synthetic", TAX)
    p = doc["proposals"][0]
    assert p["decision"] == "pending" and p["examples"][0]["unit_id"] == "u0"
    assert doc["noise_bucket"]["size"] == 1 and doc["status"] == "SYNTHETIC — not a headline result"

    with pytest.raises(ValueError, match="No proposal"):
        d.apply_decisions(doc, TAX, "2026-12-09")       # nothing decided yet
    p["decision"] = "accept"
    with pytest.raises(ValueError, match="label_id_if_accepted"):
        d.apply_decisions(doc, TAX, "2026-12-09")
    p["label_id_if_accepted"] = "answer.false_refusal"
    new = d.apply_decisions(doc, TAX, "2026-12-09")
    assert new["version"] == 2 and len(new["labels"]) == 10
    added = [l for l in new["labels"] if l["id"] == "answer.false_refusal"][0]
    assert added["discovered_from"] == "synthetic" and added["approved"] == "2026-12-09"
    assert new["labels"][-1]["id"] == "other"            # 'other' stays last


def test_all_rejected_keeps_the_taxonomy_version():
    doc = d.build_proposals([cluster_fixture()], [], [d.ClusterName(**GOOD)], "synthetic", TAX)
    doc["proposals"][0]["decision"] = "reject"
    assert d.apply_decisions(doc, TAX, "2026-12-09") is TAX


def test_apply_cli_leaves_taxonomy_file_untouched_when_all_rejected(tmp_path, monkeypatch):
    import yaml
    tax_file = tmp_path / "taxonomy.yaml"
    tax_file.write_text(yaml.safe_dump(TAX))
    before = tax_file.read_text()
    doc = d.build_proposals([cluster_fixture()], [], [d.ClusterName(**GOOD)], "synthetic", TAX)
    doc["proposals"][0]["decision"] = "reject"
    proposals = tmp_path / "p.yaml"
    proposals.write_text(yaml.safe_dump(doc))
    monkeypatch.setattr(d, "TAXONOMY_PATH", tax_file)
    monkeypatch.setattr(d, "ROOT", tmp_path)
    d.apply(proposals)
    assert tax_file.read_text() == before and not (tmp_path / "taxonomy_versions").exists()
