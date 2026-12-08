# Morning report: night of 2026-12-08 → 2026-12-09

Window: 2026-12-08 23:10 IST (17:40 UTC) → 08:00 IST (02:30 UTC). Times below are UTC unless marked IST.
**Status of this file:** first version written at 18:00 UTC; the "Overnight loop" section is updated when the loop ends.

## 1. Summary
- **Phase 3 did not get further than 67/140 by 18:00.** Groq's free plan allows gpt-oss-20b **200,000 tokens per day**, which Groq itself confirmed in a 429 message at 17:41:36. Most of the day's tokens were spent after 15:00 UTC, so the budget frees up only gradually, probably not much before ~15:00 UTC on 2026-12-09.
- Everything that needed no Groq calls is done: the Fix C investigation, STUDY.md for Phases 3/5/6/7, a README with Limitations, the integrity rules (CLAUDE.md §13), the AI-disclosure rule, the audit of Phases 0–3, and an independent review with 11 of its 13 findings fixed.
- The test suite is green after every commit (the last full run passed with exit code 0). Nothing was pushed, no data was deleted, and no dependency was added.

## 2. Items completed per phase
| Phase | Status | Evidence |
|---|---|---|
| 3 (synthetic) | 67/140 items (unchanged since 17:15) | `data/processed/units_synthetic_v1.jsonl` (local, not committed until complete) |
| 5 (synthetic) | not started (needs all of Phase 3) | — |
| 6 (synthetic) | not started; retrieval measurements of the fixes done | `results/run_2026-12-08/fix_diagnostic.json`, `fixc_investigation.json` |
| 7 | built; Docker untested; CI not run on GitHub | PROGRESS.md "Gaps and shortcuts" |

## 3. Overnight loop (Phase 3 → 5 → 6, wait 45 min on a rate limit)
- 17:41 attempt 1: rate limited immediately (exit 2); waiting 45 min.
- *(updated when the loop ends)*

## 4. Groq usage tonight
From `python scripts/llm_usage.py 2026-12-08T17:41:00 2026-12-09T02:30:00` (local call log), as of 18:00: 2 calls logged, 1 successful (1,089 tokens), 1 stopped by the rate limit (`RateLimitTooLong`). *(updated at the end)*

## 5. What got done (Part 1, no Groq calls)
1. **Fix C explained** (`results/run_2026-12-08/fixc_investigation.json`, script `scripts/fixc_investigation.py`). Heading prefixes lowered v1 top-1 from 15/44 to 10/44 because chunks under off-topic headings lose similarity, not because of any version signal. In all 6 v1→v2 changes the old v1 chunk's score fell by 0.03–0.12. Only 2 of 38 legacy titles mention v1/legacy. By an LLM judgment (not yours), only 3 of the 6 new top results answer the question. Logged in RESEARCH.md; the local #295 draft was updated.
2. **Integrity rules** added as CLAUDE.md §13, with a "Gaps and shortcuts" table in PROGRESS.md (now 21 rows).
3. **AI-disclosure rule** added to CLAUDE.md §1:
   - `drafts/` is gitignored and untracked; the files are kept locally.
   - Authorship wording was removed repo-wide. Data provenance stays as "LLM-written" (needed for your Limitations rule).
   - The `written_by` field in `questions_v1.jsonl` and the `CLAUDE.md` file name were kept as technical names.
   - No commit message mentions AI.
4. **Completeness audit, Phases 0–3** (AUDIT.md). Found 4 new gaps:
   - `GET /themes` and `GET /tests/report` aren't built.
   - The Phase 1 done check was automated, not done by you.
   - Only one classifier model.
   - 9 taxonomy labels instead of 10–15.
5. **Independent review, Phases 0–3** (AUDIT.md: 13 findings). Fixed 11, partly fixed 1, and 1 is open for you. Main fixes:
   - Prompt v2's examples echoed two synthetic items. Those 4 items are now excluded from the report, and a clean v3 is ready for the human run.
   - Retries now tell the model which field failed.
   - JSON-mode rejections no longer crash the run.
   - Resuming now refuses mixed prompt/model/taxonomy versions.
   - The purge scans STUDY.md and RESEARCH.md.
   - Human-derived outputs are gitignored, and the pre-push hook scans all history for keys.
   - Claims corrected: 200k TPD, the docs-agent model family, 134/134 instead of 140/140.
   - Ad-hoc numbers now come from committed scripts (`scripts/answer_and_chunk_checks.py`).
   - The API rejects synthetic feedback.
6. **Code made resumable and safe overnight:**
   - Pipeline steps exit with code 2 on a rate limit.
   - Test generation caches per question.
   - Phase 6 rows live outside the dated results folder.
   - A long `retry-after` or a final 429 stops the run with a resume hint.
7. **STUDY.md** sections for Phases 3, 5, 6 and 7, with interview Q&A.
8. **README.md** with a mermaid architecture diagram, setup, results clearly marked "development" or "SYNTHETIC — not a headline result", and a Limitations section. Every README number was checked against its file; one was corrected (140/140 → 134/134 + 6 UNVERIFIED).
9. Tests: 129 → 142 passing, 2 skipped by design (full run at 18:01 UTC).

## 6. Errors and surprises
- **Groq daily token limit (200k)** stopped Phase 3; the loop waits and retries.
- One of my own mistakes, caught in the evening: I committed once with a failing test, because a pipe hid pytest's exit code. Fixed and folded into the same unpushed commit. Every commit since checks the real exit code.
- The independent review found **leakage-like contamination**: prompt v2's examples echo syn_0003 and syn_0061. Handled as described above; logged in NOTES.md and PROGRESS.md.

## 7. Decisions waiting for you
1. **GitHub sign-in** for the first push (two commands in the chat from 2026-12-08).
2. **Drafts in history (CORRECTED 2026-12-09):** I wrote here that nothing had been pushed. That was wrong. `origin/main` points at `551dd86` (pushed 2026-12-08), and that pushed history contains `drafts/docs-agent-342-comment-short-lead-ins.md`. The next push removes it from the latest version (it's untracked locally), but it stays in older commits on GitHub. Removing it completely means rewriting history and force-pushing. Leave it, or rewrite? I recommend leaving it: it holds no secrets, and the disclosure line it carries is allowed in drafts.
3. **Phase 4 design (finding 11, NOTES.md):** split dev/held-out grouped by question, and report praise agreement separately. This changes the evaluation, so it needs your OK.
4. **Use prompt v3 for human runs?** (NOTES.md) Recommended, since v2's examples echo synthetic items.
5. **Provenance wording:** I kept "LLM-written" for data provenance and the `written_by: "claude"` field as a technical label. Say if you want even those gone.
6. Still open from before: committing human feedback to git, how friends reach the UI, and Docker Desktop.

## 8. Next steps
1. Let Phase 3 finish. It resumes with `.venv/bin/python -m pipeline.run_phase3 --source synthetic` and needs about 220 calls, roughly one free-plan day.
2. Then Phase 5 (`python -m pipeline.discover propose --source synthetic`, ~10 calls) and Phase 6 (`python -m pipeline.testgen --source synthetic`, then `python -m pipeline.run_tests --source synthetic`).
3. After your sign-in: push, then check that CI passes on GitHub.
4. Collect human feedback (0/100), which unlocks every headline number.


---

## UPDATE 2026-12-09 ~02:40 IST (21:10 UTC): everything done after the change of plan

**Groq tonight** (`python scripts/llm_usage.py 2026-12-08T17:41:00 2026-12-09T02:30:00`, local call log): 30 calls logged, 27 successful, 30,648 tokens, 3 stopped by the rate limit.

**Per phase**
- Phase 3 (synthetic): stopped at **69/140 by design** (your decision). Report `results/run_2026-12-09/phase3_synthetic_report.json` (65 items after excluding 4 tuning items).
- Phase 5 (synthetic): 3 proposals, **all rejected by you**; taxonomy stays v1; the outdated_version hypothesis is in NOTES.md for the human run.
- Phase 6 (synthetic): 6 valid tests + 2 rejected (`regression_tests/synthetic/`). Before/after run **stopped by the rate limit after 3 of 6 tests** (rows cached in `data/processed/phase6_rows_synthetic_v1.jsonl`): t_002 fail→fail, t_005 fail→fail, t_007 pass→pass. Resume: `LLM_MAX_RETRY_WAIT=600 .venv/bin/python -m pipeline.run_tests --source synthetic`. No report written yet, so no Phase 6 numbers are claimed.
- Phase 4: tooling built (labelling helper, frozen question-level split, full evaluator, `--reclassify`, anonymiser, consent text, `HUMAN_RUN.md`); no gold labels exist.
- Retrieval experiment (no LLM): `results/run_2026-12-09/retrieval_experiment.json`. The reranker cut code retrieval 15→6/44; A+B+C capped at 5 still 33/44.
- Independent review 2: 10 findings, all fixed (AUDIT.md). Biggest: the split put "...?" and "..." on opposite sides; fixed.

**Unexplained (logged as open):** the last 429 said "try again in 432m" although only ~1 token was over. The 19 earlier 429 messages all fit the token-bucket model in NOTES.md (wait ≈ tokens short / 2.31 per s); this one does not. Treat the bucket model as UNVERIFIED until it is checked again.

**Not done tonight:** completeness audit (§13 rule 3) for Phases 4–6; Phase 6 report and STUDY Phase 6 results; pushing (needs you).

**Decisions waiting for you:** push (local main is a fast-forward of origin, no force needed); leave or rewrite the already-pushed #342 draft; review the new consent text before sending it; the local docs-agent hybrid draft (`drafts/`, reproduce first).

## FINAL UPDATE 2026-12-09 04:05 IST (22:35 UTC)

- **Phase 6 finished** (the limit had cleared by 22:31 UTC, much earlier than the "432m" message said). Full tests: baseline 1/6 pass, Fix A+B+C 2/6; 1 flip fail→pass (t_025, the baseline had refused); no retrieval check flipped. Two version questions still pull legacy-v1 chunks under A+B+C: Fix A's 0.10 penalty is too soft (RESEARCH.md "Our findings"). `results/run_2026-12-09/phase6_synthetic_report.json`. SYNTHETIC — not a headline result; n = 6, one answer per config.
- **Completeness audit for Phases 4–7** written (AUDIT.md "Audit 2"). Still not done: human gold labels and agreement number, a second classifier model, `GET /themes` and `GET /tests/report`, Docker, CI seen on GitHub, push.
- **Groq tonight, final** (`scripts/llm_usage.py 2026-12-08T17:41:00 2026-12-09T02:30:00`): 36 calls logged, 33 successful, 36,819 tokens, 3 stopped by the rate limit.
- The Phase 6 run results came after independent review 2 and were not reviewed by it.

**Next steps:** push (after your sign-in); decide on the #342 draft in history and the consent text; collect human feedback following `HUMAN_RUN.md`. One idea for the human run, needs your OK because it changes a fix: a hard v1 filter for version-neutral questions instead of Fix A's soft penalty.
