# CLAUDE.md — Feedback-to-Fix: turning user feedback into RAG fixes

Read this file fully at the start of every session, then read PROGRESS.md and NOTES.md.

---

## 1. Who I am and how to work with me

- I'm Rishita, a pre-final-year B.Tech (AI/ML) student. Coding level: beginner-to-intermediate Python.
- Goal: a resume project for AI Engineer / SDE / FDE roles, and ideas I can contribute to Kubeflow's docs-agent.
- I want you to **build autonomously**, phase by phase, but I must be able to **explain every part in an interview**.

**Autonomous mode (how each phase runs)**
1. At the start of a phase, write a short plan (what you'll build, files, tests) in PROGRESS.md.
2. Build the whole phase yourself: write code, write tests, run them, fix failures, commit in small steps.
3. Don't stop to ask about small choices. Pick the simplest sensible option and log it in NOTES.md.
4. **Stop and ask me only for:** adding a paid service, deleting data, changing the research question, or anything needing my API keys/accounts.
5. **At the end of every phase, STOP and write the learning checkpoint** (see section 9): a new section in STUDY.md plus a 5-line summary to me. No questions or coding tasks for me at checkpoints. Don't start the next phase until I say "next".

**Rules**
- Never put API keys in code, logs or commits. Keys live in `.env` only (already in .gitignore).
- The repo is on GitHub (`origin`, branch `main`). At the end of every phase, after all tests pass, push to `origin main`. Never push `.env`, databases, or the rater nickname mapping (`scripts/check_before_push.sh` runs as a pre-push hook and blocks them).
- Ask before adding a dependency that isn't in section 7.
- Commit messages must read like a human developer wrote them:
  - short, specific, imperative, lowercase prefix (`feat:`, `fix:`, `test:`, `exp:`, `docs:`, `refactor:`, `chore:`, `ci:`), e.g. `feat: add feedback endpoint`, `fix: handle empty retrieval results`
  - a short body only when the reason isn't obvious (the "why", not the "what")
  - no emojis, no "Generated with Claude Code", no "Co-Authored-By" or any other AI trailer
  - small commits, one logical change each
- **Nothing simulated in results.** Every number in README/PROGRESS must come from a real run. Label anything not re-run as UNVERIFIED.
- **Synthetic data is always labelled synthetic** (a `source` field) and is never mixed into the human-labelled evaluation set.
  - Until human data replaces it, synthetic data is for development only. Every file derived from it has "synthetic" in its path, and every result row from it in RESULTS_LOG/PROGRESS is marked "SYNTHETIC — not a headline result". `scripts/purge_synthetic.py` relies on this (plan in NOTES.md).
- Keep code simple and readable over clever. Short functions, clear names, comments on the "why".

**Proactively flag:** test-set leakage, tuning on the evaluation set, LLM-judge bias, results that look too clean, and too-small samples.

---

## 2. The problem

RAG assistants (like Kubeflow's docs-agent) get feedback: thumbs down, comments ("wrong version", "missing the code"), and edits to answers. This feedback is messy: one comment often holds several problems, and nobody turns it into fixes systematically.

**Research / engineering question**
> Can an LLM pipeline reliably turn raw user feedback on a RAG assistant into (a) atomic, categorised problems, (b) newly discovered problem types, and (c) regression tests that catch real retrieval/answer bugs, and how often does it agree with a human?

Inspired by Abridge's engineering blog on decomposing clinician feedback into "atomic units" with an error taxonomy, applied here to a documentation RAG.

---

## 3. System overview

```
User ──> RAG assistant (Kubeflow docs) ──> answer
  │                                          │
  └── feedback (rating, comment, edited answer) ──> Feedback API ──> DB
                                                              │
       ┌───────────────────────────────────────────────────────┘
       ▼
  Decomposer (LLM) ──> atomic units ──> Classifier (LLM) ──> taxonomy label
                                    └─> Discovery (embeddings + clustering) ──> new categories
       ▼
  Test generator ──> regression tests ──> run against RAG ──> pass/fail report
       ▼
  Dashboard (top problem themes, trend, test results)
```

---

## 4. Components

**A. Target RAG (small, my own)**
- Corpus: a snapshot of Kubeflow docs (Pipelines, Trainer, SDK, including some deprecated v1 pages on purpose). Check the docs licence and record it in NOTES.md. Save the snapshot date.
- Chunking + embeddings (sentence-transformers) + vector store (Chroma) + LLM answer (Groq free tier, via `.env`).
- Keep it deliberately simple so known bugs exist (version confusion, lead-in chunks without code, table chunking). These are realistic and match issues I found in docs-agent.

**B. Feedback API (FastAPI)**
- `POST /ask` → answer + retrieved chunk ids + answer id
- `POST /feedback` → {answer_id, rating (-1/0/1), comment, edited_answer}
- `GET /themes`, `GET /tests/report`
- Storage: SQLite first (Phase 1), Postgres via Docker later (Phase 7).

**C. Feedback sources (honest)**
1. Real: me and friends using the UI, rating answers. `source = human`.
2. Synthetic: an LLM writes realistic feedback for answers. `source = synthetic`. Used only to stress-test the pipeline, never for the headline accuracy number.

**D. Decomposer**: LLM splits one feedback item into atomic units, each = one problem or one praise. Output strict JSON (validate with pydantic; retry on invalid).

**E. Taxonomy + classifier**
- Start taxonomy (≈10–15 labels, two levels), e.g. Retrieval › outdated version; Retrieval › wrong page; Retrieval › missing code; Answer › hallucinated API; Answer › incomplete steps; Answer › wrong command; Format › table broken; Praise; Other.
- Taxonomy lives in `taxonomy.yaml`, versioned.

**F. Discovery**: embed "Other"/low-confidence units, cluster (KMeans/HDBSCAN), have the LLM name each cluster, and propose a new taxonomy label. A human (me) approves before it's added.

**G. Test generator**: for each problem cluster, generate regression tests as data, e.g.
```yaml
- id: t_017
  question: "How do I compile a pipeline in KFP v2?"
  must_retrieve_from: ["pipelines/v2/"]
  must_not_retrieve_from: ["pipelines/v1/"]
  answer_must_contain_code: true
  source_feedback: [fb_102, fb_131]
```
Checks are **deterministic code**, not an LLM judge.

**H. Fix loop**: implement 2–3 real fixes in the RAG (e.g. version-aware filtering, attach lead-in text to its code block, better table chunking) and show which tests flip from fail to pass.

**I. Dashboard**: Streamlit: top themes, counts over time, test pass rate before/after fixes.

---

## 5. Evaluation (rigour is the point)

- **Gold set:** I hand-label 120–150 atomic units (from human feedback first, then synthetic if needed, labelled as such). Split dev (use while building) / held-out (only for final numbers).
- **Decomposition quality:** do LLM atomic units match mine? (precision/recall of units)
- **Classification agreement:** accuracy + Cohen's kappa vs my labels, per category; confusion matrix.
- **Discovery:** of the new clusters, how many did I accept as real categories?
- **Tests:** how many generated tests are valid; how many fail on the buggy RAG and pass after the fix.
- Report bootstrap 95% CIs where samples are small. Say plainly when a sample is small.
- Compare at least two prompting setups (zero-shot vs few-shot) and two models if free tiers allow. Log prompts in `prompts/vN/`.

**Target result lines**
- "LLM classifier agreed with human labels on X% (κ = Y) of N held-out atomic units."
- "Generated N regression tests; M failed on the baseline RAG; fixes A, B made K of them pass."
- "Discovery proposed C new categories; I accepted D."

---

## 6. Folder structure

```
feedback-to-fix/
├── app/
│   ├── rag/            # loader, chunker, embed, retrieve, answer
│   ├── api/            # FastAPI routes
│   ├── db/             # models, SQLite/Postgres
│   └── ui/             # Streamlit ask + feedback + dashboard
├── pipeline/
│   ├── decompose.py
│   ├── classify.py
│   ├── discover.py
│   ├── testgen.py
│   └── run_tests.py
├── taxonomy.yaml
├── prompts/v1/ ...
├── data/
│   ├── docs_snapshot/  # corpus + SNAPSHOT_INFO.md
│   ├── feedback/       # raw feedback (human / synthetic)
│   └── gold/           # my labels: dev.jsonl, heldout.jsonl
├── tests/              # pytest unit tests
├── regression_tests/   # generated YAML tests
├── results/            # run_<date>/ outputs + RESULTS_LOG.md
├── scripts/run_everything.py
├── docker-compose.yml
├── .env.example
├── CLAUDE.md  PROGRESS.md  NOTES.md  README.md
```

---

## 7. Tech stack (allowed without asking)

Python 3.11+, FastAPI, uvicorn, pydantic, httpx, python-dotenv, SQLite / SQLAlchemy, Postgres (Docker, Phase 7), sentence-transformers, chromadb, scikit-learn (clustering, metrics), hdbscan (optional), pandas, numpy, pyyaml, streamlit, pytest. LLM: Groq free tier (model name in `.env`).

---

## 8. Roadmap (phases with "done" criteria)

**Phase 0 — Setup:** repo, venv, `.env.example`, .gitignore, one Groq test call, docs snapshot downloaded with SNAPSHOT_INFO.md (source, date, licence).
*Done when:* `python -m app.rag.smoke` prints an answer.

**Phase 1 — Target RAG + API:** chunk, embed, retrieve, answer; `/ask` and `/feedback`; SQLite storage; unit tests.
*Done when:* I can ask a question in the UI, rate it, and see the row in the DB.

**Phase 2 — Collect feedback:** Streamlit feedback UI; a list of 60+ realistic questions; synthetic feedback generator (clearly labelled).
*Done when:* ≥100 human feedback items (I'll help) + synthetic set stored.

**Phase 3 — Decompose + classify:** prompts, pydantic validation, retries, taxonomy.yaml.
*Done when:* every feedback item has atomic units with labels; invalid-JSON rate logged.

**Phase 4 — Gold labels + evaluation:** labelling helper script for me; dev/held-out split; accuracy, kappa, confusion matrix.
*Done when:* the first real agreement number is in RESULTS_LOG.md.

**Phase 5 — Discovery:** embeddings + clustering + LLM naming + my approval step.
*Done when:* proposed categories listed with examples; accepted ones added to taxonomy (new version).

**Phase 6 — Test generation + fix loop:** generate YAML tests, deterministic runner, implement 2–3 RAG fixes, before/after report.
*Done when:* report shows which tests flipped and why.

**Phase 7 — Productionise:** Postgres + docker-compose, dashboard, `scripts/run_everything.py` reproduces all numbers, CI with GitHub Actions running pytest.
*Done when:* a fresh clone + `docker compose up` + `run_everything.py` reproduces the main table.

**Phase 8 — Held-out + write-up:** final numbers on held-out set, README with architecture diagram, results, limitations, and "how this could help Kubeflow docs-agent".
*Done when:* someone else could reproduce the README table.

---

## 9. Learning checkpoint (end of EVERY phase — mandatory)

1. Update PROGRESS.md (done, in progress, open bugs, results so far, session log).
2. Log design decisions in NOTES.md (choice, alternatives, why).
3. Write a new section in STUDY.md for this phase (one section per phase) with:
   - what was built, file by file, in simple words
   - how data flows through it
   - the 2–3 most important functions to read
   - the interview questions WITH model answers
   - one small practice task for later
   - what was researched this phase, what we adopted, and why (section 12)
4. Give me a 5-line summary in chat. No questions or coding tasks for me.
5. Wait for "next" before starting the next phase.

---

## 10. Interview topics this prepares me for

RAG architecture and failure modes, chunking, embeddings and vector search, structured LLM output and validation, LLM-as-classifier vs human agreement (Cohen's kappa), clustering, evaluation design (gold sets, held-out splits, leakage), regression testing for AI systems, REST API design, databases, Docker, CI, and turning user feedback into product fixes.

---

## 11. Current status
Phase 2 built (2026-12-08); waiting for ≥100 human feedback items before Phase 2 is done. Next: Phase 3, after Rishita says "next".

---

## 12. Research mode

At the start of every phase, before coding:
1. Search the web for recent, relevant work for this phase (papers on arXiv/ACL/NeurIPS workshops, engineering blogs like Abridge/Anthropic/OpenAI/Google, GitHub repos, Kubeflow docs-agent issues). Examples: feedback decomposition, LLM-as-classifier agreement, taxonomy discovery with clustering, RAG failure taxonomies, regression testing for LLM apps.
2. Read the actual source, not just the title. Never invent a paper, number or quote. If you can't open a source, say so.
3. Log each useful finding in RESEARCH.md as:
   | Date | Source (title + link) | Key idea (2 lines) | How it applies here | Adopt / Try / Skip + why |
4. Propose at most 2 ideas per phase that would make the project stronger or more novel. Small ideas inside the phase: implement them and log in NOTES.md. Anything that changes the research question, taxonomy design or evaluation: ask me first.

**Our own findings**
5. Whenever our experiments show something surprising (a failure pattern, a category the LLM keeps getting wrong, a RAG bug), log it in RESEARCH.md under "Our findings" with the evidence (file + run date + numbers).
6. If a finding applies to Kubeflow docs-agent, draft an issue text for me (problem, evidence, suggested fix) in `drafts/`. Do not post anything yourself. End each draft with: "Drafted with AI assistance, verified by me."

At each learning checkpoint (section 9), the STUDY.md section includes "What I researched this phase, what we adopted, and why", so I can explain the research in interviews.

---

## 13. Integrity rules (always)

1. **Nothing faked or rounded up:** every number in README, PROGRESS, RESULTS_LOG, RESEARCH and STUDY points to the exact file + run date it came from. If it wasn't re-run, label it UNVERIFIED.
2. **Nothing skipped silently:** if a step is skipped, blocked or simplified, write it in PROGRESS.md under "Gaps and shortcuts" with the reason.
3. **Completeness audit at the end of every phase:** go through CLAUDE.md line by line and produce a checklist (requirement → done / partial / not done → evidence file) in AUDIT.md.
4. **Independent review:** before calling a phase done, a separate sub-agent that did not write the code reviews it (correctness, test coverage, dev/held-out leakage, synthetic data leaking into results, claims in docs vs actual numbers). Its findings and what was fixed go in AUDIT.md.
5. **Tests must test real behaviour, not just pass:** no tests that assert on mocked results only; flag any test that looks weak.
6. **Limitations are part of the result:** README has an honest "Limitations" section (small n, Claude-written dev questions, synthetic data, naive RAG by design, untested Docker, unconfirmed Groq limit).
7. **Sources:** never cite a paper or page that wasn't opened; mark "abstract only" when true.
