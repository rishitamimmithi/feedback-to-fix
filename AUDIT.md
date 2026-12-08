# AUDIT.md: completeness audits and independent reviews

CLAUDE.md §13 rules 3 and 4. One section per audit. Status: **done** / **partial** / **not done**.
Evidence is a file (or commit) that shows it; "—" means there is nothing to point to.

---

## Audit 1: Phases 0–3 (2026-12-08, written by Claude)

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
| Done when: Rishita asks in the UI, rates it, sees the DB row | **partial** | Checked by Claude via Streamlit AppTest against the live API (PROGRESS session log); Rishita has not done it herself in a browser |

### Phase 2: Collect feedback

| Requirement | Status | Evidence / note |
|---|---|---|
| Streamlit feedback UI | done | `app/ui/app.py`; `tests/test_ui.py` |
| 60+ realistic questions | done | `data/questions/questions_v1.jsonl` (70; written by Claude, labels unverified) |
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

Reviewer: a separate sub-agent that did not write the code, read-only, no Groq calls.
Findings and fixes are filled in below when the review is complete.
