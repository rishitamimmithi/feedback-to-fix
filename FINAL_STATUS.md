# Final status (2026-12-11)

Everything that does not need the human feedback is built and tested. What is left needs Rishita's friends (feedback), Rishita (labels and approvals), and a few days of Groq free-plan quota. **No headline result exists yet.** The README headline table says "pending human run" on purpose.

## 1. Complete

| Area | State | Evidence |
|---|---|---|
| Phase 0 setup, docs snapshot with licence | done | `data/docs_snapshot/SNAPSHOT_INFO.md`, `NOTES.md` |
| Phase 1 RAG + API + SQLite/Postgres + UI | done | `app/`, `tests/` |
| Phase 3 decompose + classify (code, prompts v1–v3, validation, retries) | done; run on synthetic only | `pipeline/`, `prompts/` |
| Phase 4 gold-label tooling and evaluator (split by question, leakage test, problem-only accuracy and κ, majority baseline, bootstrap CIs, praise separate, held-out guard + access log) | done; tested on fixtures only | `pipeline/evaluate.py`, `pipeline/split.py`, `scripts/label_units.py` |
| Phase 5 discovery (embed, HDBSCAN, LLM naming, human approval step) | done; run on synthetic only | `pipeline/discover.py` |
| Phase 6 test generation, deterministic runner, Fixes A/B/C, before/after report | done; run on synthetic only | `pipeline/testgen.py`, `pipeline/run_tests.py`, `results/run_2026-12-11/phase6_synthetic_report.json` |
| Phase 7 Docker (Postgres 17, API, UI, dashboard), CI | done and **tested**: images build, services start, an ask + consented feedback round trip reached Postgres, a fresh clone starts, CI is green on GitHub | `docker-compose.yml`, `.github/workflows/ci.yml`, `PROGRESS.md` |
| Consent and anonymisation (per-row consent, anonymised committable copy, pre-push hook checks every committed version) | done and tested | `scripts/anonymise_feedback.py`, `scripts/check_before_push.sh` |
| Soft vs hard version filter (A-hard) | done: soft Fix A stays the default | `results/run_2026-12-11/version_filter_experiment_synthetic.json` |
| docs-agent check | chunk structure reproduced (no new dependencies); ranking **not** reproduced (needs Milvus + an embeddings service) | `results/run_2026-12-11/docsagent_chunker_check.json`, local `drafts/docs-agent-reproduction-plan.md` |
| Human run sequence | done and tested on fixtures: `scripts/finalize.py` stages and `scripts/fill_readme_tables.py` | `HUMAN_RUN.md`, `tests/test_finalize.py`, `tests/test_fill_readme_tables.py` |
| README, STUDY.md (Phases 0–7 and the Phase 8 preparation), AUDIT.md (three audits, three independent reviews) | done | |
| Reproduce the development results without Groq | `run_everything.py --source synthetic --no-llm` | see `PROGRESS.md` for the fresh-clone result |

## 2. Waiting on human data

1. **Phase 2:** ≥100 consented human feedback items (0 so far). Friends rate on your laptop, in person (`data/feedback/RATER_INSTRUCTIONS.md`; **you still need to read its consent text** and be happy with it).
2. **Phase 4:** your gold labels (dev first), then one look at held-out. No agreement number or κ exists yet.
3. **Phase 5:** you accept or reject each proposed category.
4. **Phases 3, 5, 6 on human data:** need Groq quota (free plan, 200,000 tokens/day for gpt-oss-20b; the run resumes day by day).
5. **Phase 8:** the final README table is filled from those results by `scripts/fill_readme_tables.py`; the Limitations section is already written and should be re-read after the human run.

## 3. Results so far (none is a headline result)

All come from real runs; each is in `results/RESULTS_LOG.md` with file and date. They are **development results** (LLM-written questions, one corpus snapshot, small n) or **SYNTHETIC — not a headline result**.

- Retrieval, 44 neutral dev questions (development): baseline ranks a v1 page first for 15; soft Fix A for 4; A-hard for 1.
- Regression tests generated from synthetic feedback (SYNTHETIC): 6 tests; full tests passing 1/6 on the baseline and 2/6 with Fixes A+B+C (one flip, t_025). Retrieval-only checks: 4/6 baseline and soft Fix A, 6/6 A-hard.
- docs-agent's chunker on our snapshot (development, chunk structure only): 0 of 243 code chunks start with their section path string; 191 of 205 lead-in chunks are followed by a separate code chunk.
- Test suite: 243 passed, 3 skipped locally on 2026-12-11 (two need a live Postgres, one is the human-only-results check that only runs after the synthetic data is purged); CI on GitHub is green for every run on `main`, with the Postgres tests running there.

## 4. Your next steps

1. Read `data/feedback/RATER_INSTRUCTIONS.md` and confirm the consent text.
2. Collect ≥100 human feedback items (laptop, in person, consent ticked per rater).
3. Follow `HUMAN_RUN.md` (short version at the top; `python scripts/finalize.py --list` prints it): `prepare` (add `--purge` yourself when you want the synthetic files deleted) → label → `dev` → freeze prompts → `heldout` (once) → `discover` → decide → `tests`.
4. Re-read the README Limitations, run the pre-push check, push.
5. Optional: post the two docs-agent drafts yourself after reading them (they are local in `drafts/`, nothing was posted); run the docs-agent reproduction plan if you have time for Milvus and an embeddings service.

## 5. Known gaps (full list: `PROGRESS.md`, "Gaps and shortcuts")

- Free Groq plan only; one classifier model (no model comparison).
- Dev questions and synthetic feedback are LLM-written.
- Naive RAG on purpose; only one doc snapshot.
- The Phase 4 tooling has been used on fixtures, not yet by you on real units.
- Docker was tested on one machine (WSL2); the pre-push hook tests are skipped inside the slim image (no `git` there) and run in CI and locally.
