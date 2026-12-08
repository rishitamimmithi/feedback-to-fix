# PROGRESS.md

Claude updates this file at the start (plan) and end (checkpoint) of every phase.

## Current phase
Phase 0 — Setup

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

## In progress
- Phase 0: repo, venv, .env, Groq test call, Kubeflow docs snapshot

## Open bugs / questions
- Kubeflow docs licence (check and record in NOTES.md)
- Which Groq model(s) to use (record exact names and dates)

## Results so far
| Metric | Setup | Dev | Held-out | Run date |
|---|---|---|---|---|
| Classifier accuracy / kappa | | | | |
| Decomposition P / R | | | | |
| Tests failing on baseline | | | | |
| Tests fixed by RAG fixes | | | | |

## Interview practice questions
- (added each phase)

## Session log
| Date | Phase | What we did |
|---|---|---|
| | | |
