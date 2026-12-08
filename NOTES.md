# NOTES.md — Design decisions

| Date | Decision | Alternatives considered | Why |
|---|---|---|---|
| | Regression tests checked by deterministic code | LLM judge | Judges add their own errors; tests must be repeatable |
| | Synthetic feedback labelled `source=synthetic`, kept out of the gold evaluation | Mix real and synthetic | Headline numbers must reflect real human feedback |
| | Human-labelled gold set with dev / held-out split | Evaluate on everything | Avoid tuning prompts on the numbers we report |
| | New taxonomy categories need my approval | Auto-add LLM clusters | Clusters can be noise; a human decides what is a real category |
| | Start with SQLite, move to Postgres in Phase 7 | Postgres from day 1 | Simpler to learn first; same SQLAlchemy code later |
| 2026-12-08 | Python 3.11 from the deadsnakes PPA (Rishita runs the sudo install) | Python 3.10 (system); uv | CLAUDE.md asks for 3.11+; the system had 3.10 with no venv/pip |
| 2026-12-08 | Call Groq with plain httpx against its OpenAI-compatible endpoint | `groq` SDK; `openai` SDK | httpx is already allowed (no new dependency); the raw request is easy to explain and to mock in tests |
| 2026-12-08 | `temperature=0` by default for LLM calls | Default temperature | Makes experiment runs as repeatable as the API allows |
| 2026-12-08 | Corpus = kubeflow/website `components/pipelines` (v2 + legacy-v1) + `components/trainer`, snapshot commit 78ea25a (2026-12-07) | Also scrape trainer.kubeflow.org; also the KFP SDK readthedocs | Same source repo docs-agent indexes, so findings transfer. One git repo with one licence (CC BY 4.0) is simple to snapshot. Trainer's full docs are on another site; only 3 overview pages are included (limitation) |
| 2026-12-08 | "SDK" docs = the KFP SDK pages inside pipelines/ (user-guides, legacy-v1/sdk) | Separate SDK reference site | Section 4 asks for SDK docs; these pages are what users actually read on kubeflow.org |
| 2026-12-08 | Snapshot committed to git (≈1 MB markdown) | Re-download on every clone | Reproducible corpus; CC BY 4.0 allows redistribution with attribution |
| 2026-12-08 | Each page gets a `version` tag (v2 / v1-legacy / n/a) from its folder, stored in manifest.jsonl | Detect the version from page text | Folder is how the site itself separates versions; lets later phases measure version confusion directly (Research idea, Phase 0) |
| 2026-12-08 | Phase 0 smoke uses whole-page keyword retrieval, not embeddings | Build embeddings now | Phase 0 only proves the plumbing; real chunking + embeddings + Chroma are Phase 1's job |
| 2026-12-08 | Phase 4 reports a majority-class baseline next to accuracy and Cohen's κ (approved by Rishita) | Accuracy + κ only | With skewed labels, raw accuracy can look good while beating "always guess the top label" by little (Abridge reports 78% vs a 17% baseline). The baseline makes our number honest |
| 2026-12-08 | Pin exact package versions in requirements.txt (python-dotenv 1.2.4, httpx 0.29.0, PyYAML 6.0.4, pytest 9.2.0) | Unpinned names | A fresh clone must install what we tested (Phase 7/8 reproducibility goal) |
| 2026-12-08 | Smoke run used `openai/gpt-oss-20b` via a one-off `LLM_MODEL=` override; `.env` was not edited | Edit `.env`; `openai/gpt-oss-120b`; `qwen/qwen3.8-27b` | Rishita's Groq key gets `404 model_not_found` for `llama-3.1-8b-instant`, and `/models` lists no Llama chat model for this key. gpt-oss-20b is the smallest general model available. **Open:** choose the project model (see PROGRESS open questions) |
| 2026-12-08 | Project LLM = Groq `openai/gpt-oss-20b` (set in `.env`, `.env.example` and the `config.py` default), chosen by Rishita | Enable Llama-3.1-8B in the Groq console (same family as docs-agent); `gpt-oss-120b` | Available on this key today and free tier. Limitation for the write-up: a different model family from docs-agent's Llama-3.1-8B, so findings may not transfer one-to-one |
| 2026-12-08 | **Approved addition (not in CLAUDE.md §7): `psycopg[binary]==3.3.10`**, the Postgres driver. Approved by Rishita 2026-12-08 | psycopg2-binary (older driver); asyncpg (async only) | Needed for Phase 7 Postgres. psycopg 3 is the current driver; `[binary]` ships compiled libpq, so no system packages are needed. `postgresql://` URLs are rewritten to `postgresql+psycopg://` because SQLAlchemy would pick psycopg2 |
| 2026-12-08 | Postgres only in docker compose; local development without Docker keeps SQLite | Postgres everywhere | No Postgres server on this machine; the same SQLAlchemy models run on both. The schema is tested to compile for Postgres, and a live test runs when `TEST_POSTGRES_URL` is set |
| 2026-12-08 | Docker files kept but marked UNTESTED (Rishita: skip Docker for now) | Delete them until Docker works | They are needed for Phase 7's done criterion; `docker compose config` validates them, but no image has been built |
| 2026-12-08 | Commit prefixes `chore:` and `ci:` added to CLAUDE.md (Rishita) | Relabel as `feat:` | Rishita's preference; they describe tooling commits more honestly |

| 2026-12-08 | A 429 with retry-after > 120 s stops the run (resumable) instead of sleeping; the 429 reason is logged with org ids redacted | Keep sleeping; lower our per-minute limits | A long retry-after means a daily limit: sleeping hid a ~20 h run behind a silent process. Lowering per-minute limits wouldn't help a daily cap |
| 2026-12-08 | Decompose prompt v2 stays frozen for the in-flight synthetic run; **v3** (`prompts/v3/decompose_system.txt`) has the same rules with examples invented from scratch, for the human run. The synthetic report excludes syn_0001-0003 and syn_0061 | Edit v2 in place; switch to v3 now and redo the 67 items | The independent review found v2's examples paraphrase syn_0003 and copy syn_0061's opening, while v2 claims "not real data". Editing a released prompt or switching mid-run would mix versions in one file; redoing 67 items costs ~200k tokens (a full free-plan day). Switch `PROMPT_VERSION` to v3 before the first human run and re-check it on the human dev set |
| 2026-12-08 | Groq free-plan limit for gpt-oss-20b is **200,000 tokens per day (TPD)**, as stated in Groq's own 429 message | — | Logged in `results/llm_calls.jsonl` at 2026-12-08T17:41:36Z ("Limit 200000, Used 199621"). Our own sum of logged tokens over the previous 24 h was ~318k, so Groq's window or counting differs from ours (cause unknown). The limiter doesn't model TPD; a 429 with a long retry-after stops the run instead |
| 2026-12-08 | The API accepts only `source="human"` | Allow both | Synthetic items only live in files, so the database stays human-only (independent review) |
## Model record

Exact model in use, as reported by Groq's API (checked 2026-12-08 13:34 UTC, `GET /openai/v1/models/openai/gpt-oss-20b` and one chat call):

| Field | Value |
|---|---|
| Provider / endpoint | Groq, `https://api.groq.com/openai/v1/chat/completions` |
| Model ID (in `.env` as `LLM_MODEL`) | `openai/gpt-oss-20b` |
| Model ID echoed in the chat reply | `openai/gpt-oss-20b` |
| `system_fingerprint` of that reply | `fp_f102a3179c`. Later calls the same day got `fp_feb9b278f1` and `fp_8b41efc9a3`, so it varies per call; it is logged per call in `results/llm_calls.jsonl` |
| Display name / owner | GPT OSS 20B / OpenAI (model card: https://openai.com/index/gpt-oss-model-card) |
| Hugging Face ID | `openai/gpt-oss-20b` |
| Added to Groq (`created`) | 2025-08-05 (Unix 1754407957) |
| Context window / max output | 131,072 / 65,536 tokens |
| Features listed | tools, json_mode, structured_outputs, reasoning; sampling params incl. `seed` |
| Listed price (if on a paid plan) | $0.00000017 per prompt token, $0.00000036 per completion token |
| Chosen on | 2026-12-08 (by Rishita, replacing `llama-3.1-8b-instant`, which returns `404 model_not_found` for this key) |
| Our settings | `temperature=0` |

Every run in `results/` should record the model ID and `system_fingerprint` it actually got.
| 2026-12-08 | Baseline chunker is deliberately naive: code blocks split from their lead-in, heading prefix only on prose, long paragraphs/tables hard-cut at 1000 chars | A "good" chunker from the start | The project needs real, known bugs for feedback to point at and for Phase 6 fixes to flip. Each mirrors a docs-agent issue (#342, #295, #345/#333) |
| 2026-12-08 | Group paragraphs inside a heading section up to 1000 chars | Fixed-size character chunks; semantic chunking | Paragraph grouping beat fixed-size in arXiv 2603.06976; 1000 matches docs-agent's chunk size; semantic chunking costs more and its gains are inconsistent |
| 2026-12-08 | Embeddings: `all-MiniLM-L6-v2` (384-d, normalised), CPU-only torch | all-mpnet-base-v2 (docs-agent's model); bge-m3 | Smallest and fastest on a laptop. Limitation: it reads only the first ~256 tokens, so long code chunks (max 6,163 chars) are partly invisible to search |
| 2026-12-08 | Chroma `PersistentClient` at `./chroma`, collection `docs_v0`, cosine | In-memory; Milvus like docs-agent | Persists between runs, needs no server. The name `v0` leaves room for fixed variants in Phase 6 |
| 2026-12-08 | Retrieval takes an `embedder` function as an argument; tests use a hashed bag-of-words fake | Load the real model in tests | Unit tests run in seconds with no model download; the real model is exercised by the index build and diagnostic |
| 2026-12-08 | Answer prompt stored in `prompts/v1/rag_answer_system.txt`; every answer row stores `rag_version` (`docs_v0+prompt_v1+k5`) | Prompt in code | CLAUDE.md asks for logged prompts; rag_version lets later phases separate feedback on the baseline from feedback on fixed versions |
| 2026-12-08 | No LLM call when retrieval returns nothing (fixed "could not find" answer) | Call the LLM anyway | Nothing to ground the answer on; avoids a guaranteed hallucination and a wasted call |
| 2026-12-08 | Integer ids for answers/feedback; `chunk_ids` stored as JSON; `CHECK` constraints on rating and source; SQLite foreign keys turned on | UUIDs; validation only in the API | Simple to read; the DB itself rejects bad rows (Phase 2 scripts may write directly) |
| 2026-12-08 | Empty comment / edited answer from the UI is stored as NULL | Store "" | Later phases count "feedback with a comment"; "" would inflate that |
| 2026-12-08 | `/themes` and `/tests/report` endpoints postponed | Stub them now | They need Phase 5/6 data; empty stubs add nothing |
| 2026-12-08 | UI calls the API over HTTP (`app/ui/client.py`) instead of importing the RAG | Streamlit calls RAG directly | Same path real users and Phase 2 scripts take; UI testable with Streamlit AppTest by faking two functions |
| 2026-12-08 | The end-to-end check wrote 2 answers + 1 feedback row marked `source=human` although an automated check wrote them. Moved the DB to `results/run_2026-12-08/e2e_smoke_NOT_HUMAN.db` (not deleted, not in git) | Delete the rows; leave them | Keeps the real `feedback.db` free of fake "human" data, without deleting anything. **Rule for later:** automated checks use a separate `DATABASE_URL` |
| 2026-12-08 | Retrieval diagnostic questions (`data/questions/diagnostic_dev.txt`, 20) are a DEV set | Use them for final fix numbers | Phase 6 fixes will be built while looking at these, so final before/after numbers need a separate, later-written question set (avoid tuning on the eval set) |
| 2026-12-08 | Groq `system_fingerprint` varies call to call, so record it per call (llm_calls.jsonl) rather than once | Record once in the model record | Seen 3 different fingerprints in one day; per-call logging is the only honest record |
| 2026-12-08 | Keep `e2e_smoke_NOT_HUMAN.db`; `app/data_guard.py` refuses any path/URL containing `NOT_HUMAN` or `quarantine`; `make_engine` and all future data loaders call it (Rishita's decision) | Delete the DB; rely on people remembering | A code-level guard plus a test is the only reliable way to keep test rows out of evaluation |
| 2026-12-08 | Groq account is on the **free plan** (confirmed by Rishita). Limits measured from response headers: 1000 requests/day, 8000 tokens/min (docs: 30 requests/min). `app/ratelimit.py` runs at 80% (24 rpm, 6400 tpm), retries 429 after `retry-after`, and keeps 100 daily requests in reserve | No limiter; sleep a fixed time between calls | Tokens/min is the binding limit (~850 tokens per RAG answer), so a fixed sleep is either too slow or too fast; a sliding window adapts to call size. The reserve keeps the UI usable for human raters |
| 2026-12-08 | The #342 draft will not be posted until reproduced on docs-agent itself; reproduction checklist added to the draft (Rishita's decision) | Post with our RAG's evidence | Our numbers come from a different system; a docs-agent comment needs docs-agent evidence |
| 2026-12-08 | 70 collection questions LLM-written from page titles (`questions_v1.jsonl`), with topic, version hint and an unverified in/out-of-scope hint; no overlap with the 20 diagnostic questions (tested) | Generate questions with an LLM; only free-typed questions | Fast, reviewable by hand, covers v1/v2/out-of-scope on purpose. Raters can still type their own |
| 2026-12-08 | Synthetic feedback stored as JSONL in `data/feedback/synthetic/`, never in the DB; human feedback lives in the DB and is exported to `data/feedback/human/` | Both in the DB, told apart by `source` | Physical separation makes "never mixed into the human evaluation set" hard to break; `load_feedback(..., expected_source)` also fails on mixed files |
| 2026-12-08 | Synthetic generator = `qwen/qwen3.8-27b` at temperature 0.9; classifier (Phase 3) will be `openai/gpt-oss-20b` | Same model for both | Self-preference bias (arXiv 2409.11968). Temperature 0.9 for varied writing; generation is not meant to be exactly repeatable, so the output file is committed |
| 2026-12-08 | Personas (5) with style cards LLM-written + "do not clean up the writing"; 2 personas per answer, chosen by seeded random (seed 13) | One generic "user" prompt | LLM users default to polished text (RealUserSim). Limitation: the example comments are invented, not real; swap in anonymised human examples later |
| 2026-12-08 | The generator prompt never contains taxonomy label names (tested), but it does ask "right version? code? anything made up?" | Fully open prompt | Without some hint the model only rates style. Caveat: this still nudges synthetic comments towards our problem areas, one more reason synthetic data never gives headline numbers |
| 2026-12-08 | The generator sees source ids, version tags and 400-char excerpts, the same information the UI shows humans | Question + answer only | Keeps humans and synthetic users on the same information. Caveat: showing version tags makes "outdated version" complaints easier for both |
| 2026-12-08 | Synthetic critiques can contain wrong "facts" from the generator's own knowledge (pilot: a reviewer suggested a `--component-directory` flag that may not exist) | Fact-check every synthetic comment | Real feedback is also sometimes wrong. Phase 3/4 must not treat synthetic comments as ground truth about the docs |
| 2026-12-08 | RAG answers for synthetic feedback cached in `data/rag_answers/answers_v1.jsonl`; generation is resumable and appends line by line | Regenerate everything each run | Free-plan budget: a crash or rate-limit stop doesn't waste calls |
| 2026-12-08 | Rater guidance in the UI is neutral ("in your own words, what was wrong or good"); first version listed "wrong version / missing code / wrong command" and was changed before any human used it | Keep the helpful hints | Hints that match our labels would prime raters and inflate Phase 3–5 agreement and discovery numbers |
| 2026-12-08 | Optional rater nickname (max 40 chars, "no real names") stored with feedback | No rater id; real names | Lets us count distinct raters and spot one person dominating the data (Dai et al. saw one high-volume clinician dominate a cluster) |
| 2026-12-08 | Human feedback export (`data/feedback/human/*.jsonl`) is **not committed** to git for now | Commit it | It holds friends' comments and nicknames; Rishita decides (open question). Phase 7 reproducibility will need a decision |
| 2026-12-08 | Normalise Unicode punctuation (curly quotes/apostrophes) before any string matching on LLM output | Match raw text | A refusal check missed every "couldn’t" (U+2019) and gave 0/11 instead of 11/11. Phase 6 deterministic checks must normalise first |
| 2026-12-08 | Question `scope` hints stay as hints: at least one "in scope" question (q038, step timeout) is not covered by the v2 docs | Trust the hints | Any number that uses `scope` must say it is based on unverified labels, or the labels must be checked page by page first |

## Plan: removing synthetic data when human feedback arrives (Rishita, 2026-12-08)

Synthetic feedback is for development only. When ≥100 human feedback items exist:
1. **Delete** all synthetic feedback files and every result computed from them: `python scripts/purge_synthetic.py` (dry run), then `--yes`. It deletes every file under `data/`, `results/`, `regression_tests/` with "synthetic" in its path, removes table rows marked "SYNTHETIC — not a headline result" from `results/RESULTS_LOG.md` and `PROGRESS.md`, and **fails** if any other result file still mentions synthetic items (`"source": "synthetic"`, `syn_NNNN` ids, the marker).
2. **Rerun every phase on human data only**: export (`scripts/export_feedback.py`) → decompose/classify (Phase 3) → gold labels and dev/held-out split (Phase 4) → discovery (5) → test generation and fixes (6) → dashboard and `run_everything.py` (7).
3. **Re-check every prompt on the human dev set** (decomposer, classifier zero/few-shot, cluster naming, test generation). Prompts were developed on synthetic data, so any choice made on it (e.g. zero-shot vs few-shot, few-shot examples) must be re-decided on human dev data. Prompt changes get a new `prompts/vN/`.
4. **Final README, RESULTS_LOG and every reported number use human data only.** Proof: `FINAL_RESULTS=1 python -m pytest tests/test_final_results_human_only.py` must pass (it fails today, as it should).

Convention that makes this possible (applies to all code from now on):
- Every file derived from synthetic data has **"synthetic" in its path** (e.g. `units_synthetic_v1.jsonl`, `regression_tests/synthetic/`, `style_stats_synthetic.json`).
- Every synthetic-derived row in RESULTS_LOG / PROGRESS carries the marker **"SYNTHETIC — not a headline result"**.
- Pipelines take the source as an argument and write `*_human_*` / `*_synthetic_*` files separately; they never mix both in one file.
- Kept after the purge (code, not data): `app/feedback/synthetic.py`, `prompts/*/synthetic_*`, the generator script, and `data/rag_answers/` (real RAG answers, not feedback).

| Date | Decision | Alternatives considered | Why |
|---|---|---|---|
| 2026-12-08 | Purge by naming convention + content scan + marked rows; dry run by default, `--yes` to delete; unknown remnants make it fail rather than being auto-edited | A registry file of synthetic outputs; manual deletion | A convention is visible in every path and needs no extra bookkeeping; the content scan catches convention mistakes; failing loudly beats a silently "clean" result |
| 2026-12-08 | The "nothing synthetic remains" test is skipped unless `FINAL_RESULTS=1` | Always run it | It must fail while development still uses synthetic data; the final CI run turns it on |
| 2026-12-08 | Renamed `style_stats.json` → `style_stats_synthetic.json`; `style_stats.py` now writes one file per source | Keep one combined file | A combined file would mix human and synthetic numbers and break the naming convention |
