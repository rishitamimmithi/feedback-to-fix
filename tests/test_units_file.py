import json

import pytest

from pipeline.units import load_units, units_path, variant


def test_units_path_defaults_and_refuses_other_sources(tmp_path):
    assert units_path("human", None, tmp_path).name == "units_human_v1.jsonl"
    assert units_path("human", "units_human_v1_classifyv2.jsonl", tmp_path).name == "units_human_v1_classifyv2.jsonl"
    with pytest.raises(SystemExit):
        units_path("human", "units_synthetic_v1.jsonl", tmp_path)        # never mix sources


def test_variant_names_outputs_apart():
    assert variant("human", None) == ""
    assert variant("human", "units_human_v1_classifyv2.jsonl") == "_v1_classifyv2"


def test_load_units_reads_the_chosen_file(tmp_path):
    d = tmp_path / "data" / "processed"
    d.mkdir(parents=True)
    (d / "units_human_v1.jsonl").write_text(json.dumps({"feedback_id": "old"}) + "\n")
    (d / "units_human_v1_classifyv2.jsonl").write_text(json.dumps({"feedback_id": "new"}) + "\n")
    assert load_units("human", None, tmp_path)[0]["feedback_id"] == "old"
    assert load_units("human", "units_human_v1_classifyv2.jsonl", tmp_path)[0]["feedback_id"] == "new"


def test_discover_and_testgen_accept_a_units_file():
    import inspect

    from pipeline import discover, testgen
    assert "units_file" in inspect.signature(discover.propose).parameters
    assert "units_file" in inspect.signature(testgen.generate).parameters
