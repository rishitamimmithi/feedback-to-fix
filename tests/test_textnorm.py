from app.textnorm import contains, has_code_block, is_refusal, normalize


def test_curly_apostrophe_refusal_is_detected():
    # the Phase 2 bug: U+2019 made a plain "couldn't" check miss every refusal
    assert is_refusal("I couldn’t find that in the documentation.")
    assert not is_refusal("Use `kfp dsl compile --py pipeline.py`.")


def test_normalize_and_contains():
    assert normalize("  Kfp DSL — Compile ") == "kfp dsl - compile"
    assert contains("Run `KFP dsl compile`", "kfp DSL compile")
    assert has_code_block("```\nx\n```") and not has_code_block("no code")
