from app.taxonomy import label_ids, load_taxonomy, render_for_prompt


def test_taxonomy_v1_is_exactly_the_brief_labels():
    tax = load_taxonomy()
    assert tax["version"] == 1
    assert label_ids(tax) == ["retrieval.outdated_version", "retrieval.wrong_page", "retrieval.missing_code",
                              "answer.hallucinated_api", "answer.incomplete_steps", "answer.wrong_command",
                              "format.table_broken", "praise", "other"]
    assert all(l["definition"] for l in tax["labels"])


def test_render_lists_every_label():
    text = render_for_prompt(load_taxonomy())
    assert text.count("\n") == 8 and "Retrieval › outdated version" in text
