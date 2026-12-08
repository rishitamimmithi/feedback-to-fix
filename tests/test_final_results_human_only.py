"""The real repository contains no synthetic data or synthetic-derived results.

Only meaningful AFTER scripts/purge_synthetic.py --yes has been run on the final repo,
so it is skipped unless FINAL_RESULTS=1. CI for the final write-up sets FINAL_RESULTS=1.
"""

import importlib.util
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(os.getenv("FINAL_RESULTS") != "1", reason="set FINAL_RESULTS=1 after purging synthetic data")
def test_no_synthetic_remnants_in_final_results():
    spec = importlib.util.spec_from_file_location("purge_synthetic", ROOT / "scripts" / "purge_synthetic.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.find_synthetic_remnants(ROOT) == []
