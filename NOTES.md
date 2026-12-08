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
| 2026-12-08 | The end-to-end check wrote 2 answers + 1 feedback row marked `source=human` although Claude wrote them. Moved the DB to `results/run_2026-12-08/e2e_smoke_NOT_HUMAN.db` (not deleted, not in git) | Delete the rows; leave them | Keeps the real `feedback.db` free of fake "human" data, without deleting anything. **Rule for later:** automated checks use a separate `DATABASE_URL` |
| 2026-12-08 | Retrieval diagnostic questions (`data/questions/diagnostic_dev.txt`, 20) are a DEV set | Use them for final fix numbers | Phase 6 fixes will be built while looking at these, so final before/after numbers need a separate, later-written question set (avoid tuning on the eval set) |
| 2026-12-08 | Groq `system_fingerprint` varies call to call, so record it per call (llm_calls.jsonl) rather than once | Record once in the model record | Seen 3 different fingerprints in one day; per-call logging is the only honest record |
| 2026-12-08 | Keep `e2e_smoke_NOT_HUMAN.db`; `app/data_guard.py` refuses any path/URL containing `NOT_HUMAN` or `quarantine`; `make_engine` and all future data loaders call it (Rishita's decision) | Delete the DB; rely on people remembering | A code-level guard plus a test is the only reliable way to keep test rows out of evaluation |
| 2026-12-08 | Groq account is on the **free plan** (confirmed by Rishita). Limits measured from response headers: 1000 requests/day, 8000 tokens/min (docs: 30 requests/min). `app/ratelimit.py` runs at 80% (24 rpm, 6400 tpm), retries 429 after `retry-after`, and keeps 100 daily requests in reserve | No limiter; sleep a fixed time between calls | Tokens/min is the binding limit (~850 tokens per RAG answer), so a fixed sleep is either too slow or too fast; a sliding window adapts to call size. The reserve keeps the UI usable for human raters |
| 2026-12-08 | The #342 draft will not be posted until reproduced on docs-agent itself; reproduction checklist added to the draft (Rishita's decision) | Post with our RAG's evidence | Our numbers come from a different system; a docs-agent comment needs docs-agent evidence |
