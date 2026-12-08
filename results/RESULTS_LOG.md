# RESULTS_LOG.md — every reported number, with where it came from

Rules (CLAUDE.md + Rishita, 2026-12-08):
- Every number comes from a real run; the file it came from is named.
- Anything computed on synthetic feedback is marked **SYNTHETIC — not a headline result**. Synthetic data is for development only.
- Headline numbers (classifier agreement, decomposition P/R) need the human gold set (Phase 4), which waits for ≥100 human feedback items.

| Date | Phase | Result | Data | Status | Source file |
|---|---|---|---|---|---|
| 2026-12-08 | 1 | Retrieval diagnostic on baseline `docs_v0`, k=5: v1-legacy top-1 for 8/20 questions; v1 fills 47/100 top-5 slots; 16/20 questions retrieve a lead-in without its code | 20 dev questions LLM-written (no feedback involved) | Dev result, n=20 (small) | `results/run_2026-12-08/retrieval_diagnostic.json` |
| 2026-12-08 | 2 | Synthetic generator (qwen/qwen3.8-27b, prompt v1): main run 134/134 outputs valid JSON on the first try; the 6 pilot items have no saved report (UNVERIFIED) | 140 synthetic items | **SYNTHETIC — not a headline result** | `results/run_2026-12-08/synthetic_generation.json` (main run, 134) + pilot (6) |
| 2026-12-08 | 2 | Style of synthetic comments: median 172 chars, 1.4% "please", 5.0% multi-line, 24.3% with an edited answer; ratings −1/0/+1 = 44/40/56 | 140 synthetic items | **SYNTHETIC — not a headline result** | `results/run_2026-12-08/style_stats_synthetic.json` |
| 2026-12-08 | 6 | Fixes on retrieval bugs (k=5, no LLM). v1-legacy top-1: baseline 15/44 → Fix A 4/44, Fix C 10/44, A+B+C 4/44. Questions with a code chunk retrieved: 15/44 → Fix B 27/44, Fix C 23/44, A+B+C 34/44. Orphan lead-ins 21/44 → 0/44 with Fix B (**true by construction**: B attaches exactly that code) | 44 version-neutral, in-scope questions from `questions_v1.jsonl` (LLM-written; not the 20 dev questions; no feedback involved) | Dev result, n=44 (small). "v1 top-1" is a proxy, not a verified wrong answer | `results/run_2026-12-08/fix_diagnostic.json` |
| 2026-12-09 | 3 | Decompose + classify (decompose prompt v2, classify prompt v1, taxonomy v1, gpt-oss-20b): 168 units from 65 items (2.58/item); invalid JSON on first try 0/65 decompose, 0/65 zero-shot, 0/65 few-shot; zero- vs few-shot agreement 76.2%, κ = 0.706 (stability, not accuracy); 50/168 units labelled `other`; 40 low-confidence | 69 of 140 synthetic items (stopped by design); syn_0001-0003 and syn_0061 excluded | **SYNTHETIC — not a headline result** | `results/run_2026-12-09/phase3_synthetic_report.json` |
