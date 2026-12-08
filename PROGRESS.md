# PROGRESS.md

Claude updates this file at the start (plan) and end (checkpoint) of every phase.

## Current phase
Phase 1 — Target RAG + API (started 2026-12-08)

## Phase 1 plan (written 2026-12-08)
**Build**
1. `app/rag/chunker.py`: parse Hugo front matter, split by markdown headings, group paragraphs up to ~1000 chars. **Deliberately naive in three realistic ways** (these are the bugs later phases must catch):
   - fenced code blocks become their own chunks, separate from the "run the following:" lead-in (docs-agent #342)
   - only prose chunks get the heading prefix; code chunks have no context (docs-agent #295)
   - oversized blocks (long tables) are cut at a fixed character size (docs-agent #345/#333)
2. `app/rag/embed.py`: sentence-transformers `all-MiniLM-L6-v2`, normalised vectors.
3. `app/rag/index.py`: build a Chroma collection `docs_v0` with metadata (path, version, section, title, heading, kind). Baseline retrieval ignores `version`: no version filter.
4. `app/rag/retrieve.py`: top-k search. `app/rag/answer.py`: prompt with numbered chunks, the answer cites chunk ids. `app/rag/pipeline.py`: `ask(question)` = retrieve + answer.
5. `app/llm.py`: log every call to `results/llm_calls.jsonl` (metadata only).
6. `app/db/`: SQLAlchemy models `Answer` and `Feedback` on SQLite (`DATABASE_URL`).
7. `app/api/main.py`: FastAPI `POST /ask`, `POST /feedback`, `GET /health`. `/themes` and `/tests/report` wait for Phases 5–6.
8. `app/ui/app.py`: minimal Streamlit page that calls the API: ask, see sources, rate, comment, edit.
9. `scripts/retrieval_diagnostic.py`: v1-legacy share in top-1/top-5 for version-neutral questions (Research idea).

**Tests:** chunker rules (including the deliberate bugs), retrieval with a fake embedder and a temp Chroma, DB models, API routes with a fake RAG and in-memory SQLite, Streamlit AppTest for the UI flow.

**Done when:** ask a question in the UI, rate it, see the row in the DB.

## Phase 0 plan (written 2026-12-08)
**Build**
1. Commit the brief files that already exist (CLAUDE.md, PROGRESS.md, NOTES.md, .env.example, .gitignore).
2. `.venv` + `requirements.txt` (only Phase 0 deps: python-dotenv, httpx, pyyaml, pytest).
3. `app/config.py`: reads `.env`, fails with a clear message if the Groq key is missing.
4. `app/llm.py`: one function `chat(messages)` that calls Groq's OpenAI-compatible HTTP endpoint with httpx.
5. `scripts/fetch_docs.py`: shallow sparse clone of `kubeflow/website`, copy Pipelines (v2 + legacy v1), Trainer and SDK markdown into `data/docs_snapshot/`, write `SNAPSHOT_INFO.md` (source, commit hash, date, licence, file counts).
6. `app/rag/smoke.py`: load the snapshot, pick the best-matching page with a tiny keyword score (real embeddings come in Phase 1), send page + question to Groq, print the answer and the source file.

**Tests (pytest, no network)**
- config: missing key → clear error.
- llm: request body built correctly; response parsed (httpx mocked).
- smoke: keyword picker chooses the obviously right doc.

**Done when:** `python -m app.rag.smoke` prints an answer.

## Done
- Project brief (CLAUDE.md) written
- Phase 0 (2026-12-08):
  - Python 3.11.18 venv; pinned requirements.txt
  - `app/config.py`, `app/llm.py` (Groq over httpx), `app/rag/smoke.py`
  - Docs snapshot: 103 pages from kubeflow/website @ `78ea25a` (2026-12-07), CC BY 4.0. That is 62 v2 + 38 v1-legacy Pipelines pages and 3 Trainer pages, with a version tag per page in `manifest.jsonl`
  - pytest: **7 passed** (run 2026-12-08)
  - `python -m app.rag.smoke` printed a real answer from Groq `openai/gpt-oss-20b` (run 2026-12-08)
  - Research mode (CLAUDE.md §12) added; 7 sources logged in RESEARCH.md

## In progress
- Phase 1: see plan above.

## Open bugs / questions
- **Model:** decided 2026-12-08: `openai/gpt-oss-20b` (Llama not available on this Groq key). Smoke re-run without override: answer printed; pytest 7 passed.
- **Observation (smoke retriever, to be replaced in Phase 1):** for "How do I compile a pipeline with the KFP v2 SDK?", whole-page keyword counting picked `pipelines/user-guides/migration.md` and not `.../core-functions/compile-a-pipeline.md`. Raw term counts favour long pages. The answer was still correct because the migration page contains the compile snippet.
- Kubeflow Trainer: only 3 overview pages; its full docs are on trainer.kubeflow.org (limitation).

## Results so far
| Metric | Setup | Dev | Held-out | Run date |
|---|---|---|---|---|
| Classifier accuracy / kappa | 2026-12-08 | 0 | Research (7 sources), docs snapshot, config + Groq client + smoke script, 7 unit tests passing, first real Groq answer. Python 3.11 installed via deadsnakes; Llama not available on the Groq key, so the smoke run used gpt-oss-20b. | |
| Decomposition P / R | 2026-12-08 | 0 | Research (7 sources), docs snapshot, config + Groq client + smoke script, 7 unit tests passing, first real Groq answer. Python 3.11 installed via deadsnakes; Llama not available on the Groq key, so the smoke run used gpt-oss-20b. | |
| Tests failing on baseline | 2026-12-08 | 0 | Research (7 sources), docs snapshot, config + Groq client + smoke script, 7 unit tests passing, first real Groq answer. Python 3.11 installed via deadsnakes; Llama not available on the Groq key, so the smoke run used gpt-oss-20b. | |
| Tests fixed by RAG fixes | 2026-12-08 | 0 | Research (7 sources), docs snapshot, config + Groq client + smoke script, 7 unit tests passing, first real Groq answer. Python 3.11 installed via deadsnakes; Llama not available on the Groq key, so the smoke run used gpt-oss-20b. | |

## Interview practice questions
- Phase 0: Why read the API key through one config module instead of `os.getenv` everywhere?
- Phase 0: How do you unit-test code that calls a paid/remote LLM API without hitting the network?
- Phase 0: Why does whole-page keyword counting prefer long pages, and how do BM25 or embeddings deal with that?

## Session log
| Date | Phase | What we did |
|---|---|---|
| 2026-12-08 | 0 | Research (7 sources), docs snapshot, config + Groq client + smoke script, 7 unit tests passing, first real Groq answer. Python 3.11 installed via deadsnakes; Llama not available on the Groq key, so the smoke run used gpt-oss-20b. |
