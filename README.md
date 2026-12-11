# Feedback-to-Fix

Turning messy user feedback on a RAG documentation assistant into atomic problems, new problem categories and deterministic regression tests, then fixing the RAG and showing which tests flip.

> **Status (2026-12-11): built end to end, waiting for human data.** No headline result exists yet: the human feedback set (≥100 items) hasn't been collected, so the headline table below says "pending human run". Every other number is a **development result** or is marked **SYNTHETIC — not a headline result**. What is done and what isn't: [`FINAL_STATUS.md`](FINAL_STATUS.md).

## The question

> Can an LLM pipeline reliably turn raw user feedback on a RAG assistant into (a) atomic, categorised problems, (b) newly discovered problem types, and (c) regression tests that catch real retrieval/answer bugs, and how often does it agree with a human?

The target system is a small RAG over a snapshot of the Kubeflow docs (Pipelines v2, some deprecated v1 pages on purpose, Trainer overview). It is **deliberately naive**, so that real, known failure modes exist: version confusion, lead-in sentences retrieved without their code, and code chunks without context. These match issues reported on Kubeflow's docs-agent (#331, #342, #295).

## Architecture

```mermaid
flowchart LR
    U[User] -->|question| UI[Streamlit UI]
    UI -->|POST /ask| API[FastAPI]
    API --> RAG[RAG: chunks → MiniLM → Chroma → Groq LLM]
    RAG -->|answer + chunk ids| API
    UI -->|POST /feedback: rating, comment, edit| API
    API --> DB[(SQLite / Postgres)]

    DB -->|export| FB[feedback JSONL<br/>human / synthetic, never mixed]
    FB --> DEC[Decompose<br/>atomic units]
    DEC --> CLS[Classify<br/>zero-shot + few-shot]
    CLS --> DISC[Discover<br/>embed + HDBSCAN + LLM naming]
    DISC -->|human approves| TAX[taxonomy.yaml vN]
    CLS --> TG[Test generator<br/>+ validity filter]
    TG --> RT[Deterministic runner<br/>baseline vs fixes]
    RT --> DASH[Dashboard + reports]
```

| Step | Code |
|---|---|
| RAG (baseline + fixes A/B/C) | `app/rag/` |
| API, DB, UI | `app/api/`, `app/db/`, `app/ui/` |
| Feedback schema, loaders, synthetic generator | `app/feedback/` |
| Decompose / classify | `pipeline/decompose.py`, `pipeline/classify.py`, `pipeline/run_phase3.py` |
| Discovery | `pipeline/discover.py` |
| Test generation / runner | `pipeline/testgen.py`, `pipeline/run_tests.py` |
| Rate limiting, structured output | `app/ratelimit.py`, `app/structured.py` |

## How to run

### Setup

Python 3.11, Linux/WSL. A free Groq API key is needed for anything that calls the LLM.

```bash
python3.11 -m venv .venv
.venv/bin/pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu   # CPU build, avoids a ~2 GB CUDA download
.venv/bin/pip install -r requirements.txt
cp .env.example .env          # then put your Groq key in .env (never commit it)

.venv/bin/python -m app.rag.index                     # baseline index
.venv/bin/python -m app.rag.index --context-headers   # Fix C index
.venv/bin/python -m pytest -q                         # no key or network needed
```

Run the app (two terminals):

```bash
.venv/bin/uvicorn app.api.main:app --port 8000
.venv/bin/streamlit run app/ui/app.py          # ask, rate, comment
.venv/bin/streamlit run app/ui/dashboard.py    # themes, trend, test pass rates
# API: GET /themes?source=human|synthetic and GET /tests/report?source=... read the same result files
```

### Reproduce the development results (no Groq call, no API key)

```bash
.venv/bin/python scripts/run_everything.py --source synthetic --no-llm
```

Rebuilds the indexes and every saved development result from the files in the repo, then writes `results/run_<date>/main_table_synthetic.md` and says which steps it skipped (they need Groq). Without `--no-llm`, the same script re-runs the LLM steps (resumable; they stop cleanly at the free-plan limit).

### The human run (after collecting feedback)

```bash
.venv/bin/python scripts/finalize.py --list     # every stage, with the steps only you can do
```

`prepare` → label with `scripts/label_units.py` → `dev` → `heldout` (once) → `readme` → `discover` → decide the proposals → `tests`. The README table above is then filled by `scripts/fill_readme_tables.py` from the human result files. Details and checks: [`HUMAN_RUN.md`](HUMAN_RUN.md).

Docker: `docker compose up --build` starts Postgres, the API, the UI and the dashboard. Tested 2026-12-11: images build, the four services start on Postgres, and a fresh clone works (see Limitations for what is still unverified).

## Results so far

**No headline result yet.** Classifier agreement with human labels, decomposition quality and accepted discovered categories all need the human gold set.

### Headline results (human data)

<!-- HUMAN_RESULTS:START -->
_Filled by `scripts/fill_readme_tables.py` on 2026-12-11 from the files named in each row; do not edit by hand._

| Result | Value | Source (file, run date) |
|---|---|---|
| Held-out problem-label accuracy / κ | pending human run | — |
| Majority-class baseline | pending human run | — |
| Accuracy minus baseline | pending human run | — |
| Praise agreement (reported separately) | pending human run | — |
| Decomposition precision / recall | pending human run | — |
| Feedback items → atomic units (Phase 3) | pending human run | — |
| Discovery: new categories proposed / accepted | pending human run | — |
| Regression tests: generated / failing on baseline / fixed by A+B+C | pending human run | — |
| Held-out set looked at (times) | pending human run | — |
<!-- HUMAN_RESULTS:END -->

### Development results (no feedback involved)

Baseline retrieval bugs, 20 version-neutral dev questions, top-5 (`results/run_2026-12-08/retrieval_diagnostic.json`, run 2026-12-08):
- a v1-legacy page is the top result for **8/20** questions and fills **47/100** top-5 slots;
- **16/20** questions retrieve a lead-in sentence ("…for example:") without the code it introduces.

Effect of each fix on retrieval, 44 different version-neutral questions, top-5, no LLM (`results/run_2026-12-08/fix_diagnostic.json`, run 2026-12-08):

| | baseline | A: version-aware | B: attach code | C: heading context | A+B+C |
|---|---|---|---|---|---|
| v1 page is top-1 | 15/44 | 4/44 | 15/44 | 10/44 | 4/44 |
| a code chunk in the top 5 | 15/44 | 16/44 | 27/44 | 23/44 | 34/44 |

- Fix C's lower v1 count is a side effect, not a version signal: chunks under off-topic headings lose similarity once the heading is prepended, and only 3 of the 6 new top results answered the question (`results/run_2026-12-08/fixc_investigation.json`).
- Fix parameters were set from docs-agent issues before any test was generated, and these 44 questions were not used to design the fixes.

### Synthetic results — SYNTHETIC — not a headline result

- 140 synthetic feedback items from `qwen/qwen3.8-27b` (a different model family from the classifier). In the main run, 134/134 outputs were valid JSON on the first try (`results/run_2026-12-08/synthetic_generation.json`, run 2026-12-08). The other 6 items came from a pilot with no saved report, so their validity is UNVERIFIED.
- Synthetic comments are long: median 172 characters (`results/run_2026-12-08/style_stats_synthetic.json`). One more reason they can't stand in for real users.
- Decompose + classify on synthetic data: stopped at 69/140 items by design, to keep the free-plan budget for human data. On the 65 reported items: 168 units, 0/65 invalid JSON on the first try at every step, zero- vs few-shot agreement 76.2% (κ = 0.706, a stability check, not accuracy) (`results/run_2026-12-09/phase3_synthetic_report.json`).
- Regression tests from synthetic feedback: 6 valid tests. Full tests passed: baseline 1/6, A+B+C 2/6 (one flip, t_025; one answer per config, so it may be variance). Retrieval checks: 4/6 for every config (`results/run_2026-12-11/phase6_synthetic_report.json`; answers generated 2026-12-09).
- **Soft vs hard version filter** (retrieval only, 2026-12-11): dropping v1 chunks (A-hard) passes 6/6 regression retrieval checks against soft Fix A's 4/6, but finds the answer page for 0 of 8 questions answered only by legacy-path pages (soft Fix A: 7/8; two of the eight are v2 content stored under the legacy path). A rule fixed before the run kept soft Fix A as the default (`results/run_2026-12-11/version_filter_experiment_synthetic.json`).

### Soft vs hard version filter (development result, retrieval only)

Fix A lowers v1-legacy scores by 0.10; **A-hard** drops v1 chunks outright (`results/run_2026-12-11/version_filter_experiment_synthetic.json`). The rule for choosing between them was written before the run (NOTES.md):

| 44 neutral questions, plus probes and tests | baseline | Fix A (soft) | A-hard |
|---|---|---|---|
| v1 page ranked first | 15/44 | 4/44 | 1/44 |
| a code chunk in the top 5 | 15/44 | 16/44 | 15/44 |
| answer page found for the 8 "legacy-only" probe questions | 8/8 | 7/8 | 0/8 |
| regression retrieval checks passed (6 tests from synthetic feedback — **SYNTHETIC — not a headline result**) | 4/6 | 4/6 | 6/6 |

A-hard fixes the version mix and the two tests soft A fails, but cannot return an answer that exists only on a legacy-path page (2 of the 8 probes are v2 content stored under that path). Soft Fix A stays the default. Small n, LLM-written questions, no relevance labels.

### docs-agent's own chunker (development result, chunk structure only)

Run on our docs snapshot (81 of 103 pages parsed; commit 4a04560; `results/run_2026-12-11/docsagent_chunker_check.json`): **0 of 243 code chunks start with their section path string, and 191 of 205 lead-in chunks are directly followed by a separate code chunk.** This is the same structure that causes the bugs in our baseline. Caveat: "start with" means the chunk text begins with the exact section-path string; a prefix in another format would not be detected. It says nothing about ranking: docs-agent's retrieval needs Milvus and an embeddings service, which we haven't run.

The full, dated list of every result is in [`results/RESULTS_LOG.md`](results/RESULTS_LOG.md).

## Limitations

- **No human data yet.** 0 of the planned ≥100 human feedback items. Without them there is no accuracy, κ or decomposition-quality number, and the Phase 4 gold-set evaluation hasn't started.
- **Synthetic data.** Phases 3, 5 and 6 have only run on LLM-written feedback, which is longer and more polished than real feedback. It's used for development only, never for headline numbers, and `scripts/purge_synthetic.py` removes it and everything computed from it before final results.
- **One labeller, friends as raters.** The gold labels will come from one person, and the raters are friends of the author, so agreement numbers carry labeller bias and the feedback is not a sample of real docs users.
- **Small samples.** Retrieval results use 20 and 44 questions. Differences of a few questions are within noise; no confidence intervals are reported yet.
- **LLM-written dev questions.** The 20 diagnostic and 70 collection questions were LLM-written from page titles, and their scope and version labels are unverified. Relevance in the Fix C investigation was judged without a human check.
- **Naive RAG by design.** The baseline is deliberately simple (heading-based chunks, MiniLM, top-5, no reranking) so that known bugs exist. Its numbers say nothing about a production RAG, and MiniLM only reads the first ~256 tokens of long code chunks.
- **One classifier model.** Only `openai/gpt-oss-20b` classifies; a second model wasn't affordable on the free plan.
- **Docker partly verified.** On 2026-12-11 the images built, `docker compose up` started Postgres, the API, the UI and the dashboard (also from a fresh clone of GitHub's `main`), an ask + feedback round trip stored a consented row in Postgres, and the live Postgres tests passed. `run_everything.py --source synthetic --no-llm` also ran inside a container from a fresh clone (exit 0, same numbers), and CI on GitHub is green (checked through the API on 2026-12-11). **Not done:** the LLM steps of `run_everything.py` were not re-run inside Docker (they need Groq quota), and the human main table needs human data. Only tested on one machine (WSL 2); the pre-push-hook tests skip inside the image because it has no `git`.
- **Free-plan budget.** Groq's free plan allows gpt-oss-20b 200,000 tokens per day (Groq's 429 message, 2026-12-08, local call log), about 200 pipeline calls. Our own token count over 24 h (~318k) didn't match Groq's, for reasons not yet understood, and a full synthetic run of Phases 3, 5 and 6 needs about two days.
- **Partial corpus.** Kubeflow Trainer is represented by 3 overview pages only; its full docs live on a separate site.
- **Consent.** Human feedback is stored only after the rater ticks the consent box, and only a consented, pseudonymised copy may be committed. The checks are code (API, loader, pre-push hook), but whether raters read the note can't be verified.

## How this could help Kubeflow docs-agent

The retrieval bugs reproduced here (old v1 pages ranking first, lead-ins without code, context-free code chunks) match open docs-agent issues. docs-agent's own chunker has the same chunk structure (above), so the premise holds there; the ranking effect still needs a run on its Milvus + embeddings stack (a step-by-step plan is kept as a local draft). The fixes are small and measurable without an LLM, and the deterministic regression checks could run in docs-agent's CI. One caution from our data: dropping v1 pages entirely loses answers that only exist there, so version handling needs page-level version metadata or a fallback, not just a path filter. These are hints from a separate, simpler RAG over the same docs, not claims about docs-agent's ranking.

## Data and licence

Docs snapshot: `kubeflow/website` at commit 78ea25a (2026-12-07), licensed CC BY 4.0. See `data/docs_snapshot/SNAPSHOT_INFO.md` and `data/docs_snapshot/LICENSE`.
