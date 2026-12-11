# HUMAN_RUN.md: runbook for the human feedback run

Follow this in order on the day(s) you collect human feedback. Every command runs from the repo root
with the venv (`.venv/bin/python ...`; shortened to `python` below). Commands marked **(Groq)** spend
the free-plan token budget; everything else is local.

## The short version (2026-12-11)

Each stage below is one command; `python scripts/finalize.py --list` prints all of it. The days further down explain
each step and what to check. Stages stop at the first failing command; exit code 2 means the Groq limit (run the same
stage again later, it resumes).

```
python scripts/finalize.py prepare [--purge] [--reviewed fb_0007,...]
    # export -> anonymise -> committable copy -> safety check -> (delete synthetic, only with --purge) -> Phase 3 -> split
python scripts/label_units.py --source human          # YOU: label every unit, dev first (blind)
python scripts/finalize.py dev                        # dev numbers; read the checks in Day 3 below, freeze the prompts (commit)
python scripts/finalize.py heldout                    # held-out evaluation ONCE (logged; a second run is refused)
python scripts/finalize.py readme                     # fill the README table (safe to repeat)
python scripts/finalize.py discover                   # Phase 5 proposals
#   YOU: set accept|reject for every proposal in results/run_<date>/phase5_proposals_human.yaml
python scripts/finalize.py tests                      # apply decisions, Phase 6, human-only proof, full suite, README table
```
After a `--reclassify`, add `--units-file units_human_v1_classifyv2.jsonl` to every stage. The README table is filled by
`scripts/fill_readme_tables.py` from the human result files only (it refuses synthetic input and shows "pending human run"
for anything missing). `finalize.py` never pushes or posts; deleting synthetic data needs your explicit `--purge`.

Notes: (1) `--purge` also deletes the synthetic result files the README's development sections cite, so edit those
sections afterwards, and it reports leftover mentions (ids in PROGRESS/RESULTS_LOG/STUDY) as exit 1: fix them, then re-run
`prepare` without `--purge`. (2) Choose the classifier setup on dev; `readme --setup` must not be picked after seeing held-out.
(3) `run_tests` reuses saved answers by test id: if you regenerate tests with the same ids, delete the old answer rows first.

**Budget facts** (from `results/llm_calls.jsonl`, all successful gpt-oss-20b calls up to 2026-12-09):
the free plan allows 200,000 tokens/day, refilled continuously at about 8,300 tokens/hour (NOTES.md).
Mean tokens per call: RAG answer 1,059 · decompose 1,078 · classify zero-shot 916 · classify few-shot
1,120 · name a cluster 1,084 · generate a test 1,178. So:

| Step | Calls | Tokens (estimate) | Time on an empty bucket |
|---|---|---|---|
| Collecting 100 answers (friends asking) | 100 | ~106,000 | about half a day's budget |
| Phase 3 on 100 items | 300 | ~311,000 | ~1.5 days |
| Re-classify 100 items (only if the dev check says so) | 200 | ~204,000 | ~1 day |
| Phase 5 (few clusters) + Phase 6 (≤ 30 questions) | ≤ 40 | ≤ 45,000 | hours |

Plan on **3–4 days** from collection to final numbers. Don't run two Groq-heavy steps at the same time.

---

## Day 0: before anyone rates (decisions for you)

1. Read `data/feedback/RATER_INSTRUCTIONS.md`, especially the **consent** section (rewritten 2026-12-11
   for your decisions below). Change anything you don't want to promise. The app shows the same consent
   section in its sidebar (read from that file), and feedback is saved only after the rater ticks the box.
2. Decided 2026-12-11: raters use **your laptop, in person**. No LAN or internet access.
3. Decided 2026-12-11: human feedback is committed **only anonymised and with consent**, as the separate
   copy `data/feedback/human_anonymised/feedback.jsonl` (Day 1 evening). The raw export, the rater map,
   gold labels and outputs that paraphrase comments stay local.

## Day 1: collect

1. Start the API and the UI (two terminals):
   ```
   .venv/bin/uvicorn app.api.main:app --port 8000
   .venv/bin/streamlit run app/ui/app.py
   ```
2. Open http://localhost:8501. Between raters press **Next rater** in the sidebar (clears nickname and
   consent tick). Changing the nickname also clears the tick.
3. Raters follow the instructions. Watch the "Human feedback collected N / 100" counter in the sidebar.
   **Target: ≥ 100 feedback items, most with a comment** (comments are what gets decomposed).
4. Each answer is a Groq call. If the API starts answering slowly or with errors, the budget is
   exhausted: pause, and continue later (the database keeps everything).
5. Do not rate answers yourself under a nickname. You are the gold labeller (Day 3), and your own
   feedback would make you label your own comments.

## Day 1 (evening): export, anonymise, check

```
python scripts/export_feedback.py                 # DB -> data/feedback/human/feedback.jsonl
python scripts/anonymise_feedback.py              # nicknames -> rater_01...; mapping stays local
python scripts/anonymise_feedback.py --check      # must print 0 nicknames; read any CHECK BY HAND lines
python scripts/anonymise_feedback.py --share      # committable copy: consented + pseudonymised + unflagged
```
- For every `CHECK BY HAND` line: open the item and decide. Edit the comment in the database if it
  holds a personal detail (then export + anonymise again). Links to docs or `@decorator` mentions are fine.
- Re-run `anonymise_feedback.py` after **every** export (the export writes nicknames back).
- `--share` leaves out (and lists) items without consent and items with a CHECK BY HAND flag. After
  checking a flagged item, include it with `--share --reviewed fb_0007,fb_0012` (saved as id + a hash of the
  item's text, so the check lapses if the item changes). Then `git add data/feedback/human_anonymised/` and
  commit. The pre-push hook re-checks **every committed version** of that folder, and refuses if the rater map
  is missing, so push from your laptop. A bad version already committed must be removed from history.
- Analysis (`load_human`) uses only consented items, because the consent note covers sending comments to Groq.
- `data/feedback/human/rater_map.json` must never leave your laptop (gitignored and blocked by the
  pre-push hook).

## Day 2: remove synthetic data, then run Phase 3 on human data

1. **Purge synthetic** (deletes files: it's your call, so it's not automated):
   ```
   python scripts/purge_synthetic.py            # dry run: read the list
   python scripts/purge_synthetic.py --yes      # delete synthetic files + remove marked rows
   python -m pytest tests/test_purge_synthetic.py
   ```
   Read the MANUAL_REVIEW lines it prints. The synthetic history stays in git if you ever need it.
2. **Prompt v3 is already selected for human feedback** (`PROMPT_VERSIONS` in `pipeline/decompose.py`,
   approved 2026-12-11, before any labelling, so gold labels stay valid). Nothing to switch.
   v2's examples echo synthetic items (AUDIT.md, finding 1); v3's examples are invented. Synthetic stays on v2.
3. **(Groq)** Run Phase 3:
   ```
   LLM_MAX_RETRY_WAIT=600 python -m pipeline.run_phase3 --source human
   ```
   Exit code 2 = rate limit: run the same command later, it resumes. Exit 1 = version mismatch: read the message.
4. Check `results/run_<date>/phase3_human_report.json`: invalid-JSON rate, units per item, `other` share.

## Day 3: Phase 4, gold labels and evaluation

1. Write the split (by question; ~40% of questions held out) **before labelling**. It freezes the sides
   in `data/gold/split_human.json`. Retyped questions ("...pipeline?" vs "...pipeline") and close
   rewordings count as one question and share a side. Running it again later only adds new questions.
   ```
   python -m pipeline.split --source human
   ```
2. Label every unit, dev first (the helper orders it that way):
   ```
   python scripts/label_units.py --source human
   ```
   Keys: `1-9` label · `x` not one real point · `s` skip · `u` undo · `a` show answer · `?` definitions · `q` quit.
   After each comment it asks for points the LLM missed. You never see the LLM's labels (blind labelling).
   - **Merged unit** (one unit holding two points): press `x`, then type each point under "missed".
   - Comments the LLM got no units from are shown with only the missed-points step: type their points.
   Quit any time; running it again resumes. **Label held-out units too**, but don't look at any
   held-out results until step 6.
3. Evaluate on **dev** (as often as you like):
   ```
   python -m pipeline.evaluate --source human --side dev
   ```
4. Dev checks to do now (PROGRESS.md "Checks pending for the human run"):
   - **Hypothesis:** "the classifier under-uses `retrieval.outdated_version`". Look at its recall in
     `per_label_problem` and the `other` column of its row in `confusion_all_units`.
   - Decomposition quality: `decomposition.precision` and `recall` (prompt v3 on human comments).
   - Which setup is better on dev (zero-shot or few-shot)? That becomes the reported setup.
5. Only if a dev check says so, change the **classifier** prompt (`prompts/v2/classify_*`,
   `PROMPT_VERSION = "v2"` in `pipeline/classify.py`), then **(Groq)**:
   ```
   python -m pipeline.run_phase3 --source human --reclassify
   python -m pipeline.evaluate --source human --side dev --units-file units_human_v1_classifyv2.jsonl
   ```
   This keeps the units (and your gold labels), so nothing needs re-labelling. From then on pass
   `--units-file units_human_v1_classifyv2.jsonl` to **every** later step (evaluate, discover, testgen),
   so all phases use the same frozen classifier. If you instead change the **decomposer**, units
   change: the helper re-asks the changed units and the evaluator refuses stale labels until you've
   done that.
6. **Freeze** the prompts and the setup (commit), then look at held-out **once**:
   ```
   python -m pipeline.evaluate --source human --side heldout --final [--units-file ...]
   ```
   Every held-out run is appended to `results/heldout_access_log.jsonl` (committed), so a second
   look is visible. If you do change something after seeing held-out, say so in the README.
7. Record the headline in `results/RESULTS_LOG.md` with the file and date: problem-label accuracy and κ
   with 95% CIs, the majority baseline next to it, praise reported separately, n, and "small sample"
   if n < 100.

## Day 3–4: Phases 5 and 6 on human data

```
# add --units-file units_human_v1_classifyv2.jsonl to propose and testgen if you re-classified on Day 3
python -m pipeline.discover propose --source human                    # (Groq) few calls
# edit results/run_<date>/phase5_proposals_human.yaml: decision accept/reject per proposal
python -m pipeline.discover apply results/run_<date>/phase5_proposals_human.yaml
python -m pipeline.testgen --source human --max-questions 30          # (Groq)
python -m pipeline.run_tests --source human                            # (Groq) answers for baseline + A+B+C
```
- Accepting a proposal creates taxonomy v2. Units were labelled with v1: report Phase 4 on v1, and
  say so if v2 exists.

## Day 4: final numbers and write-up

1. `FINAL_RESULTS=1 python -m pytest tests/test_final_results_human_only.py`: proves nothing synthetic
   remains in final results.
2. `python -m pytest`: the whole suite must pass.
3. Update README: the results table from the human files only (each number with its file + date),
   Limitations (n, one labeller, Claude-written suggested questions, raters are friends, free-tier
   model), and the held-out access log count.
4. `scripts/run_everything.py` should reproduce the table; then push. These stay **local** (gitignored,
   and the pre-push hook blocks them): `.env`, databases, `data/feedback/human/`, `data/processed/*human*`,
   `data/gold/`, the rater map, `results/**/phase5_proposals_human*` (they quote unit texts) and
   `regression_tests/human/` (raters' questions). Before pushing, also skim the human result JSONs
   you're committing (phase 3, 4, 6 reports): they should hold numbers and test ids, not comments.
   This matches the consent text: no comment is published word for word without asking.
