# AUDIT.md: completeness audits and independent reviews

CLAUDE.md §13 rules 3 and 4. One section per audit. Status: **done** / **partial** / **not done**.
Evidence is a file (or commit) that shows it; "—" means there is nothing to point to.

---

## Audit 1: Phases 0–3 (2026-12-08)

### Phase 0: Setup

| Requirement (CLAUDE.md) | Status | Evidence / note |
|---|---|---|
| Repo, venv, `.gitignore` | done | `.gitignore`; `.venv` (Python 3.11.18, NOTES.md) |
| `.env.example`; keys only in `.env` | done | `.env.example`; `scripts/check_before_push.sh` scans history for key-like strings |
| One Groq test call | done | `app/rag/smoke.py`; PROGRESS.md session log 2026-12-08 |
| Docs snapshot with SNAPSHOT_INFO.md (source, date, licence) | done | `data/docs_snapshot/SNAPSHOT_INFO.md` (kubeflow/website 78ea25a, 2026-12-07, CC BY 4.0) |
| Licence recorded in NOTES.md | done | NOTES.md (CC BY 4.0 row) |
| Corpus includes some deprecated v1 pages on purpose | done | `data/docs_snapshot/manifest.jsonl` (38 v1-legacy of 103 pages) |
| Corpus covers Trainer | **partial** | Only 3 Trainer overview pages; the full docs are on a separate site (PROGRESS "Gaps and shortcuts") |
| Done when: `python -m app.rag.smoke` prints an answer | done | PROGRESS.md session log 2026-12-08 (output shown to Rishita in chat) |

### Phase 1: Target RAG + API

| Requirement | Status | Evidence / note |
|---|---|---|
| Chunk, embed (sentence-transformers), Chroma, LLM answer | done | `app/rag/chunker.py`, `embed.py`, `index.py`, `retrieve.py`, `answer.py` |
| Deliberately simple, so known bugs exist (version confusion, lead-ins, tables) | done | `app/rag/chunker.py` docstring; `results/run_2026-12-08/retrieval_diagnostic.json` |
| `POST /ask` → answer + chunk ids + answer id | done | `app/api/main.py`; `tests/test_api.py` |
| `POST /feedback` {answer_id, rating, comment, edited_answer} | done | `app/api/main.py`; `tests/test_api.py` |
| `GET /themes`, `GET /tests/report` | **not done** | Not built. The dashboard reads result files instead (`app/ui/dashboard_data.py`). Logged as a gap below |
| SQLite storage | done | `app/db/`; `tests/test_db.py` |
| Unit tests | done | `tests/` (129 passed, 2 skipped on 2026-12-08) |
| Done when: Rishita asks in the UI, rates it, sees the DB row | **partial** | Checked by an automated test (Streamlit AppTest) against the live API (PROGRESS session log); Rishita has not done it herself in a browser |

### Phase 2: Collect feedback

| Requirement | Status | Evidence / note |
|---|---|---|
| Streamlit feedback UI | done | `app/ui/app.py`; `tests/test_ui.py` |
| 60+ realistic questions | done | `data/questions/questions_v1.jsonl` (70; LLM-written, labels unverified) |
| Synthetic feedback generator, labelled `source = synthetic` | done | `app/feedback/synthetic.py`; `data/feedback/synthetic/synthetic_v1.jsonl` (140 items) |
| Synthetic never mixed with human | done | `app/feedback/load.py` refuses mixed sources; `tests/test_feedback_io.py`; `scripts/purge_synthetic.py` |
| Done when: ≥100 human items + synthetic set stored | **not done** | 0/100 human items (waiting for Rishita and friends) |

### Phase 3: Decompose + classify

| Requirement | Status | Evidence / note |
|---|---|---|
| Decomposer → atomic units, strict JSON, pydantic, retry on invalid | done | `pipeline/decompose.py`, `app/structured.py`; `tests/test_structured.py`, `tests/test_phase3.py` |
| Taxonomy ≈10–15 labels, two levels, in versioned `taxonomy.yaml` | **partial** | 9 labels (7 problem + praise + other), two levels, `version: 1`. Below the suggested 10–15; kept small so discovery has room (NOTES.md). Changing it needs Rishita's approval |
| Classifier | done | `pipeline/classify.py` |
| Two prompting setups (zero- vs few-shot) | done | `pipeline/classify.py` (SETUPS) |
| Two models if free tiers allow | **not done** | Only gpt-oss-20b classifies. The free-plan token limit makes a second full run unaffordable now |
| Prompts logged in `prompts/vN/` | done | `prompts/v1/`, `prompts/v2/decompose_system.txt` |
| Done when: every feedback item has atomic units with labels | **partial** | Synthetic: 67/140 at 2026-12-08 17:35 UTC (`data/processed/units_synthetic_v1.jsonl`, not committed until complete). Human: 0 items |
| Done when: invalid-JSON rate logged | **partial** | Only in the 3-item pilots (`results/run_2026-12-08/pilots/`); the full-run report is written when the run finishes |

### Cross-cutting rules

| Requirement | Status | Evidence / note |
|---|---|---|
| §1 commit message rules, no AI trailers | done | `git log` (checked 2026-12-08: no trailers; prefixes from the allowed list) |
| §1 nothing simulated; synthetic results marked | done | `results/RESULTS_LOG.md` rows marked; independent review below checks this |
| §1 synthetic paths contain "synthetic"; purge plan | done | `scripts/purge_synthetic.py`; `tests/test_purge_synthetic.py`; NOTES.md plan |
| §9 learning checkpoint per phase (STUDY.md) | **partial** | Phases 0–2 have STUDY.md sections; Phase 3 section written tonight (see STUDY.md) |
| §12 research logged per phase, findings, drafts | done | `RESEARCH.md`; `drafts/` (2 drafts, not posted) |
| §13 rule 2 gaps logged | done | PROGRESS.md "Gaps and shortcuts" |
| §13 rule 6 README with Limitations | **partial** | README drafted tonight (see README.md) |

### Gaps found by this audit, now logged in PROGRESS "Gaps and shortcuts"
- `GET /themes` and `GET /tests/report` endpoints are not built.
- Phase 1's done criterion was checked by automation, not by Rishita herself.
- No second classifier model.
- Taxonomy has 9 labels, not 10–15.

---

## Independent review 1: Phases 0–3 (2026-12-08)

Reviewer: a separate sub-agent that did not write the code; read-only, no Groq calls. It ran pytest (129 passed, 2 skipped at the time) and recomputed the Phase 0–2 counts. Fixes were made afterwards and each was committed only with the full suite passing.

| # | Severity | Finding | Status | What was done / evidence |
|---|---|---|---|---|
| 1 | medium-high | Decompose prompt v2's examples paraphrase syn_0003 and copy syn_0061's opening, while the prompt says "not real data"; v2 was tuned on syn_0001–0003 | **fixed (partly)** | v2 left frozen (the run in progress uses it); those 4 items excluded from the synthetic report (`CONTAMINATED_SYNTHETIC` in `pipeline/run_phase3.py`, test `test_report_excludes_items_the_prompt_was_tuned_on`); `prompts/v3/decompose_system.txt` has examples checked against all 140 synthetic comments, for the human run. NOTES.md, PROGRESS gaps |
| 2 | medium | Retries sent only "N validation errors for X", not the failing field | fixed | `app/structured.py: describe_error`; test `test_schema_error_tells_the_model_which_field_is_wrong` |
| 3 | medium | JSON-mode rejections (HTTP 400) crashed the run; rule breaks counted as "invalid JSON" | fixed | `is_json_mode_rejection`, errors tagged unparseable / schema / rule, report field `failed_attempts_by_kind`; test `test_json_mode_400_counts_as_unparseable_and_other_http_errors_raise` |
| 4 | medium | Resume could mix prompt/model/taxonomy versions; no model per record; report date misleading | fixed | `resume_mismatches` (exit 1 on mismatch), `model` and `processed_at` per record, `report_date` + `processed_between`; tests `test_resume_refuses_mixed_versions`, `test_runner_exits_1_instead_of_mixing_versions` (real records). Not done: retrying failed items (0 failures so far; logged as a gap) and renaming the `_v1` output file (would break resume) |
| 5 | medium | Purge didn't scan STUDY.md / RESEARCH.md / prompts | fixed | STUDY.md and RESEARCH.md added to the scan; a fixed manual-review list is printed for prose numbers and prompt v2; test `test_study_and_research_are_scanned`. NOTES.md/AUDIT.md deliberately not scanned (process logs) |
| 6 | medium | `data/processed/*human*` and `data/gold/` not ignored; key scan only at HEAD | fixed | `.gitignore`; `scripts/check_before_push.sh` now scans every commit (checked on a throwaway repo: a deleted key blocks the push) |
| 7 | medium | Docs said the Groq limit was "unconfirmed ~318k"; Groq's 429 says 200,000 TPD | fixed | README, PROGRESS, RESEARCH, STUDY, NOTES updated with the 429 message (`results/llm_calls.jsonl` 2026-12-08T17:41:36Z). The limiter still doesn't model TPD (a long 429 stops the run instead) |
| 8 | low-medium | RESEARCH claimed "we use Llama-3.1-8B, same family" | fixed | RESEARCH.md docs-agent row corrected |
| 9 | low | Issues-list claim went beyond page 1 of 5 | fixed | RESEARCH.md row limited to page 1 |
| 10 | low | "140/140", "65 lead-ins", "11/11", "10/59", "212 calls" lacked committed sources | fixed | 134/134 + 6 UNVERIFIED (README, PROGRESS, RESULTS_LOG); `scripts/answer_and_chunk_checks.py` → `results/run_2026-12-08/answer_and_chunk_checks.json` (65 body-only / 29 with heading; 10/59; 11/11); STUDY now says 213 calls, 3 retries on 2 calls, from the local call log |
| 11 | low | Future dev/held-out split must be grouped by answer/question; the `[praise]` tag gives free praise agreement | fixed (approved by Rishita 2026-12-09) | `pipeline/split.py` (grouped by question), `pipeline/evaluate.py` (problem-only headline + majority baseline, praise separate); tests in `tests/test_split_evaluate.py`, incl. `test_no_question_appears_on_both_sides` |
| 12 | low | Result JSONs hand-edited; provenance wording weakened; drafts still tracked | fixed | `fix_diagnostic.json` re-run; `fixc_investigation.json` regenerated by `scripts/fixc_investigation.py` with relevance labelled "LLM judgment, not checked by Rishita"; drafts untracked (commit "chore: keep drafts out of the repo…") |
| 13 | low | `retry-after` as HTTP date crashed; last-retry 429 gave exit 1; `/feedback` accepted `source=synthetic` | fixed | `parse_retry_after`, final 429 raises the resumable error, API accepts only `human`; tests in `tests/test_llm.py`, `tests/test_api.py` |

**Weak tests named by the review**

| Test | Status |
|---|---|
| `test_phase3.py::test_process_item_end_to_end_with_retry` never checked κ / percent | fixed: new `test_report_agreement_and_kappa_by_hand` (κ = 0.5 computed by hand) |
| `test_structured.py::test_retry_shows_model_the_error` only checked the word "invalid" | fixed: new test checks the exact field path reaches the retry |
| `test_phase3.py::test_runner_stops_cleanly_on_long_rate_limit` fakes `process_item` | partly: the new version-mismatch test uses real stored records; the rate-limit test still fakes the item step (deliberately: it tests the runner, not the LLM) |
| `test_synthetic.py::test_parse_rejects_invalid` used `pytest.raises(Exception)` | fixed: expects `ValueError` with a matching reason |
| `test_retrieve_answer.py::test_answer_calls_llm_with_purpose` asserts on the fake's own return | fixed 2026-12-09: replaced by `test_answer_sends_the_retrieved_chunks_and_question_to_the_llm`, which checks what reaches the model (every retrieved chunk's id and full text, the question, and no chunk that wasn't retrieved) |
| `test_purge_synthetic.py` fixture never covered STUDY/RESEARCH | fixed with finding 5 |
| `test_questions.py::test_no_overlap_with_diagnostic_dev_set` exact match only | fixed 2026-12-09: word-overlap Jaccard < 0.7 on normalised text (threshold fixed before looking; closest real pair 0.64), plus a test that rewordings are caught |
| Untested: classification failure path, JSON-mode 400, resume with mixed versions | all three now tested (`test_failed_classification_leaves_units_unlabelled_and_low_confidence` for the classification failure) |

**Claims the reviewer confirmed as matching:** retrieval diagnostic 8/20, 47/100, 16/20; style stats (median 172, 1.4%, 5.0%, 24.3%, 44/40/56); persona medians; question counts 55/8/7/11 and 44; corpus 103 pages = 62/38/3; 1,439 chunks = 1,052/387 and 777/650/12; Phase 3 at 67/140 with all records v2/v1. No secrets in tracked files or history.
