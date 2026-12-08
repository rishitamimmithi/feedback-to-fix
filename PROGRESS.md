# PROGRESS.md

Claude updates this file at the start (plan) and end (checkpoint) of every phase.

## Current phase
Phase 0 — Setup: **DONE 2026-12-08** (waiting for "next" before Phase 1)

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
- Nothing. Waiting for "next".

## Open bugs / questions
- **Model choice:** this Groq key cannot use `llama-3.1-8b-instant` (`404 model_not_found`; `/models` lists no Llama chat model). Either enable Llama in the Groq console (that's Rishita's account) or set `LLM_MODEL=openai/gpt-oss-20b` in `.env`. Kubeflow docs-agent uses Llama-3.1-8B, so Llama would make findings transfer more directly.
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
