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

## Audit 2: Phases 4–7 (2026-12-09)

### Phase 4: Gold labels + evaluation

| Requirement (CLAUDE.md) | Status | Evidence / note |
|---|---|---|
| Labelling helper script | done | `scripts/label_units.py`; `tests/test_label_units.py` |
| Hand-label 120–150 atomic units, human feedback first | **not done** | Needs ≥100 human items (Rishita's instruction); PROGRESS "Gaps and shortcuts" |
| Dev / held-out split | done (tooling) | `pipeline/split.py`, frozen per source; `tests/test_split_evaluate.py` |
| Decomposition precision/recall of units | done (tooling) | `pipeline/evaluate.py::decomposition_metrics`; tests on fixtures |
| Accuracy + Cohen's κ, per category, confusion matrix | done (tooling) | `pipeline/evaluate.py::full_report`; `tests/test_evaluate_full.py` (hand-computed) |
| Majority-class baseline (approved 2026-12-08) | done (tooling) | chosen on dev; tested |
| Bootstrap 95% CIs; say when the sample is small | done (tooling) | question-level bootstrap; `small_sample` flag below 100 problem units |
| Compare two prompting setups | done (tooling) | zero-shot and few-shot reported side by side |
| Compare two models if free tiers allow | **not done** | One classifier model (gpt-oss-20b); Groq daily budget is the constraint |
| Done when: first real agreement number in RESULTS_LOG | **not done** | No human data yet |

### Phase 5: Discovery

| Requirement | Status | Evidence / note |
|---|---|---|
| Embed "Other"/low-confidence units, cluster, LLM names clusters, propose labels | done (synthetic) | `pipeline/discover.py`; `results/run_2026-12-09/phase5_proposals_synthetic.yaml` |
| Human approval before a label is added | done | All 3 rejected by Rishita 2026-12-09; `discover apply` leaves taxonomy v1 untouched |
| Done when: proposals listed with examples; accepted ones added (new version) | done (synthetic) | Proposals with examples exist; none accepted, so no v2 (correct) |
| Discovery metric "proposed C, accepted D" | partial | Synthetic: proposed 3, accepted 0. SYNTHETIC — not a headline result |

### Phase 6: Test generation + fix loop

| Requirement | Status | Evidence / note |
|---|---|---|
| Generate YAML tests as data (must_retrieve_from etc., source_feedback) | done (synthetic) | `regression_tests/synthetic/tests_v1.yaml` (6 valid, 2 rejected) |
| Deterministic checks, no LLM judge | done | `pipeline/run_tests.py::check_retrieval`, `check_answer` |
| 2–3 real RAG fixes | done | Fixes A, B, C in `app/rag/fixes.py`, `chunker.py` |
| Done when: report shows which tests flipped and why | done (synthetic) | `results/run_2026-12-09/phase6_synthetic_report.json`: 1 flip (t_025) with before/after reasons |
| Tests generated for every problem cluster | **partial** | 8 of 29 questions, to save the Groq budget (PROGRESS "Gaps and shortcuts") |

### Phase 7: Productionise

| Requirement | Status | Evidence / note |
|---|---|---|
| Postgres via docker-compose | **done (2026-12-11)** | Was partial/untested at Audit 2. Build, `compose up`, ask + feedback on Postgres, fresh clone, live Postgres tests: PROGRESS.md Phase 7 plan |
| Dashboard (themes, counts over time, pass rate before/after) | done (synthetic) | `app/ui/dashboard.py`, `dashboard_data.py`; `tests/test_dashboard.py` |
| `GET /themes`, `GET /tests/report` | **not done** | Found in Audit 1; still open |
| `scripts/run_everything.py` reproduces all numbers | partial | Exists and is tested; not yet run end to end on human data |
| CI with GitHub Actions running pytest | partial | `.github/workflows/ci.yml`; pushed, but the run result on GitHub has not been checked from here (no `gh`) |
| Done when: fresh clone + `docker compose up` + `run_everything.py` reproduces the main table | **not done** | Docker untested; no human main table yet |

### Cross-cutting (§1, §13)

| Requirement | Status | Evidence / note |
|---|---|---|
| Synthetic data labelled, path-named, never in gold/headline | done | Every synthetic output has "synthetic" in its path; RESULTS_LOG rows marked; independent review 2 confirmed |
| Every number points to a file + run date | done | RESULTS_LOG, PROGRESS, STUDY rows cite files; review 2 verified the numbers |
| Independent review before calling a phase done | done | Review 2 below (Phase 4 tooling, 5, 6 changes); Phase 6 run results came after it and were not reviewed |
| Push at the end of every phase | done (updated 2026-12-11) | `origin/main` received pushes on 2026-12-08, 2026-12-09 and 2026-12-11 (force-push after removing `drafts/` from history) |
| STUDY section per phase | done | STUDY.md Phases 0–7 (Phase 4 = tooling) |

## Independent review 2: Phase 4 tooling, retrieval experiment, Phase 5/6 changes (2026-12-09)

Reviewer: a separate sub-agent that did not write the code. Scope: commits `24e4639..` (2026-12-09 night). It changed no
files and made no LLM calls; pytest at review time: 189 passed, 2 skipped.

| # | Severity | Finding | Status | Fix / evidence |
|---|---|---|---|---|
| 1 | high | Split hashed raw text: 30 of 70 suggested questions changed side when only the trailing "?" was dropped; rewordings landed on random sides; the leak check used the same normaliser, so it could never fire | fixed | `pipeline/split.py`: hash of sorted content words; near-duplicates (Jaccard ≥ 0.7) share a side; split frozen in `data/gold/split_<source>.json` before labelling and only extended later; labelling and evaluation read the frozen file; evaluation also refuses near-duplicates across sides. Tests: `test_retyped_suggested_questions_stay_on_their_side` (7 retypings of all 70 questions), rewordings, frozen sides. Reverting to raw-text hashing fails 5 tests. Politeness words ("please", "so") added as filler after that test caught "…Trainer please?" moving |
| 2 | medium | Human-derived outputs quoting raters' text (`phase5_proposals_human*.yaml`, `regression_tests/human/`) were neither gitignored nor blocked by the hook, and HUMAN_RUN said to push | fixed | `.gitignore` + `scripts/check_before_push.sh`; test runs the hook in a throwaway repo and checks it blocks a force-added file; HUMAN_RUN Day 4 lists what stays local |
| 3 | medium | RESEARCH.md said Fix B was "the only change that raised code (34/44 with A+C)": Fix C alone also raised it (23/44) and 34/44 is A+B+C | fixed | Reworded in RESEARCH.md |
| 4 | medium | "Code in the top 5: A+B+C 34/44" compared 253 slots with 220 (Fix B appends code) | fixed | New equal-budget row `fix_abc_top5`: 4/44 v1-first, 33/44 code (`retrieval_experiment.json`, re-run 2026-12-09). Wording corrected in RESULTS_LOG, STUDY, PROGRESS, RESEARCH |
| 5 | medium | Decomposition recall ignored comments the LLM got no units from; merged units marked `x` were undocumented | fixed | Such comments are queued for the missed-points step and counted (`items_without_llm_units`); merged-unit rule in the helper and HUMAN_RUN |
| 6 | medium | Discovery and test generation hard-coded `units_<source>_v1.jsonl`, ignoring a re-classified file | fixed | `pipeline/units.py`; `--units-file` on discover and testgen; testgen cache named per units file; HUMAN_RUN updated |
| 7 | low-med | Decomposition metrics kept stale gold rows (changed or vanished units; item rows written for another set of units) | fixed | `decomposition_metrics(..., records)` drops and counts stale rows; item rows store `unit_ids`, and an item reopens when its units change. Tests for both |
| 8 | low | `test_split_report_raises_on_a_leak` (monkeypatched) and the real-items split test were true by construction | fixed | Replaced by tests on real near-duplicate questions (finding 1) |
| 9 | low | Synthetic held-out looks would land in the human access log and block the purge | fixed | Synthetic runs log to `results/heldout_access_log_synthetic.jsonl` |
| 10 | low | "BM25+ style" idf comment; STUDY attributed the code failure to "users"; kinds of two collections merged by id | fixed | Comment says Lucene-style; STUDY names the Phase 1 failure and the synthetic feedback; kinds read per system's own collection |

**Weak test I added during the fixes (flagged):** `tests/test_units_file.py::test_discover_and_testgen_accept_a_units_file` only checks
that the parameter exists. The behaviour it stands for is tested through `load_units` (which file is read), not end to end.

**Claims the reviewer confirmed as matching:** every retrieval-experiment number (15/15, 4/34, 10/11, 12/6; 34/44 candidate pools;
medians −3.78 / −1.57; 0.56); Phase 3 report (65 items, 168 units, 2.58/item, 0/65 invalid on all steps, 76.2%, κ 0.706, 50 `other`,
40 low-confidence); Phase 5 (85 → 3 + 35 noise; p02 31 units / 17 questions / 22 `other`; p03 9 of 15 from 3 questions); HUMAN_RUN
token means and arithmetic; every HUMAN_RUN command and flag exists; held-out guard, dev-chosen baseline, blinding.

## Independent review 3: everything after review 2, incl. the Phase 6 results (2026-12-11)

Reviewer: a separate sub-agent that did not write the code. Scope: `dccae2c..71471b2` (Phase 6 run and report, prompt v3 per source, Fix A-hard and its experiment, consent + anonymised sharing, docs). It changed no files and made no LLM calls; it re-ran the A vs A-hard experiment and the retrieval-only regression checks (output to the scratchpad). pytest at review time: 214 passed, 2 skipped.

| # | Severity | Finding | Status | Fix / evidence |
|---|---|---|---|---|
| 1 | high | Pre-push hook checked the shared file **on disk**, not the commits pushed: a bad version committed earlier (or fixed only on disk) passed | fixed | Hook walks every commit touching `data/feedback/human_anonymised/` and verifies each committed version (`scripts/check_before_push.sh`); tests `test_pre_push_checks_history_not_the_file_on_disk` (bad in history, fixed on disk, deleted on disk) |
| 2 | medium | Hook passed vacuously: tracked file deleted on disk; other files in the folder unchecked; no nickname check without `rater_map.json` | fixed | Deleted-on-disk is covered by checking commits; only `feedback.jsonl` and `reviewed_by_hand.json` allowed; missing map → refuse. Test `test_pre_push_blocks_other_files_in_the_shared_folder_and_a_missing_map` |
| 3 | medium | Consent tick and nickname carried over to the next rater on the shared laptop | fixed | Changing the nickname clears the tick; "Next rater" button clears both (`app/ui/app.py`); test `test_consent_does_not_carry_over_to_the_next_rater` |
| 4 | medium | Hand-review exemptions keyed by DB id, never expire: a reused id could share an unchecked item | fixed | Stored as id → hash of the item's text; stale checks dropped on `--share`; unknown ids refused. Tests `test_a_hand_check_never_covers_a_different_item_with_the_same_id`, `test_share_keeps_only_hand_checks_that_still_match…`, hook test with an edited item |
| 5 | low-med | A-hard rule was fixed first (file times confirm), but criterion 4 decides it by construction; outcome predictable | documented | Caveat added to RESULTS_LOG, STUDY Phase 6 update |
| 6 | low | p01, p02 are v2 content on a legacy-path page, not "v1-only" | fixed (labels) | `answer_content` field in the probe file; RESULTS_LOG, RESEARCH, NOTES wording. Probe test now checks the "key term in no current page" claim |
| 7 | low | A-hard's short contexts come from filtering a fixed 20-candidate pool | documented | RESULTS_LOG, RESEARCH wording. Pool size not changed (Fix A's parameters were fixed in advance) |
| 8 | low | 12-11 report reused 12-09 answers without saying so; retrieval flips listed answer reasons | fixed | Rows now carry `generated_at` and `retrieval_fails`; report has `answers_generated_on`; `retrieval_reasons()` for old rows; test `test_retrieval_flips_list_only_retrieval_reasons_even_for_old_cached_rows` |
| 9 | low | Baseline top-5 order not reproducible on score ties (summaries identical) | documented | RESULTS_LOG caveat; no metric depends on tie order |
| 10 | low | `/stats` counted unconsented rows; cache decorator moved to the wrong function; STUDY silent on A-hard/consent; Postgres migration untested | fixed / gap | `/stats` filters on consent (test); decorator back on `suggested_questions`; STUDY updates for Phases 6 and 7; Postgres path logged in PROGRESS gaps (needs Docker) |

**Weak tests the reviewer named:** the old nickname hook test (replaced by history-based hook tests that include a nickname inside the text, with a rater map present); the SQLite-only migration test (Postgres path is a logged gap); the probe test (now checks the grep claim); no consent-reset test (added).

**Claims the reviewer confirmed as matching:** 44 neutral questions: baseline 15/44, 70/220, 15/44; Fix A 4/44, 24/220, 16/44; A-hard 1/44, 5/215, 15/44, 2 short; probe 8/8, 7/8, 0/8; regression retrieval 4/6, 4/6, 6/6 (won t_002, t_013); Phase 6 12-09 = 12-11 for the existing configs (retrieval 4/6 each; full baseline 1/6, A+B+C 2/6, flip t_025); every synthetic-derived file labelled; no AI trailers or attribution; `drafts/` absent from every ref.

## Audit 3: changes since Audit 2 (2026-12-11)

CLAUDE.md read again line by line; only requirements whose status changed, plus everything still open.

| Requirement (CLAUDE.md) | Status | Evidence / note |
|---|---|---|
| §4B `GET /themes`, `GET /tests/report` | **done** (was not done) | `app/api/main.py`; `tests/test_api.py::test_themes_…`, `test_tests_report_…`; checked on the real synthetic files |
| §4H fix loop: which tests flip and why | done (synthetic) | `results/run_2026-12-11/phase6_synthetic_report.json`, incl. experimental `fix_a_hard` (retrieval only) |
| §5 evaluation design: grouped split, praise separate, problem-only headline + majority baseline | done (tooling; re-approved 2026-12-11) | `pipeline/split.py`, `pipeline/evaluate.py`; leakage tests in `tests/test_split_evaluate.py`, `tests/test_evaluate_full.py` |
| §5 prompts logged in `prompts/vN/`; v3 for human run | done | `pipeline/decompose.py::PROMPT_VERSIONS` (human → v3, synthetic → v2); test `test_human_feedback_gets_the_clean_v3_prompt…` |
| §1 push at the end of each block, never `.env`/DBs/nickname maps | done | Pushes 2026-12-11; hook extended to shared human feedback |
| Drafts out of the repo (Rishita, 2026-12-11) | done | `drafts/` removed from all history with `git filter-branch`, force-pushed (`bfab5cb`); backup bundle kept locally outside the repo |
| Human feedback committed only anonymised, with consent | done (tooling) | API/UI/loader/`--share`/hook; no human data yet |
| §13 rule 4 independent review | done | Review 3 above |
| Phase 2 done: ≥100 human items | **not done** | 0/100 (needs raters) |
| Phase 4 done: first real agreement number | **not done** | Needs human data |
| Second classifier model | **not done** | Comparison needs gold labels; free-plan budget |
| Phase 7 done: fresh clone + `docker compose up` + `run_everything.py` reproduces the table | **partial** | Fresh clone + `docker compose up` verified 2026-12-11; `run_everything.py` not run in Docker (Groq budget; no human data for the real table) |
| CI seen passing on GitHub | **not checked** | `gh` not installed; repo private |
| Phase 8 held-out + write-up | not started | Needs human data |

## Independent review 4 (2026-12-11): everything after review 3 (`697ca37..HEAD`)

Reviewer: a separate sub-agent that did not write the code. It ran the related tests and checked flags with `--help`. No Groq call.

| # | Finding | Handled |
|---|---|---|
| 1 | `finalize.py` turned exit code 2 (Groq limit) into a crash although the docs said to re-run | Fixed: exit codes are passed on, with a message; test added |
| 2 | `prepare --purge` aborted after deleting, because the purge exits 1 when docs still mention synthetic ids; the purge also removes result files the README cites | Fixed: the stage stops with a clear instruction (re-run without `--purge`); HUMAN_RUN notes both effects; test added |
| 3 | A second held-out look was possible by re-running `heldout` after the README fill crashed | Fixed: the README fill is its own stage (`readme`, repeatable); `heldout` refuses when the access log has entries; test added |
| 4 | `fill_readme_tables.py` crashed on real edge values (no problem units, no decompose calls, κ undefined) | Fixed and tested |
| 5 | Source check allowed a missing `source` key; side not checked | Fixed: `source` must be exactly `human`, the phase 4 file must have `side == heldout`; tests added |
| 6 | Key names vs the real writers | No mismatch (reviewer checked by hand against the real writers; Phase 3/5/6 keys are still covered only by hand-built fixtures). Note: `--setup` must be chosen on dev, now said in HUMAN_RUN |
| 7 | "0/243 code chunks with heading path" depends on how a prefix is detected | Wording tightened in README and FINAL_STATUS (exact section-path string; other formats undetected) |
| 8 | A test named "use real flags" only checked file existence; brittle "heldout" count | Renamed and rewritten; flags were checked by hand with `--help` (all exist) |
| 9 | Two inaccurate docstrings | Fixed |
| 10 | README numbers vs result files | All match (reviewer) |
| 11 | `run_tests` reuses saved answers by test id | Noted in HUMAN_RUN |

Side effect: the reviewer ran `scripts/export_feedback.py --help`, which has no argparse and ran a real export; it rewrote the gitignored `data/feedback/human/feedback.jsonl` as an empty file. The database holds 0 human rows, so nothing was lost. The script now has a real `--help` and no longer exports when given it.

Not re-run by the reviewer, so UNVERIFIED by them (verified by me from the GitHub API / local run): CI counts and the local test counts. Local suite after these fixes: 248 passed, 3 skipped.

CI on GitHub (checked via the API, 2026-12-11): every finished run on `main` was `success` up to `e28be97`; the `--no-llm` fresh-clone container run above passed on `89900ea`. Runs for `89900ea`, `27165b7` and `247c129` (the last push of the session) are also `success`.
