# RESULTS_LOG.md — every reported number, with where it came from

Rules (CLAUDE.md + Rishita, 2026-12-08):
- Every number comes from a real run; the file it came from is named.
- Anything computed on synthetic feedback is marked **SYNTHETIC — not a headline result**. Synthetic data is for development only.
- Headline numbers (classifier agreement, decomposition P/R) need the human gold set (Phase 4), which waits for ≥100 human feedback items.

| Date | Phase | Result | Data | Status | Source file |
|---|---|---|---|---|---|
| 2026-12-08 | 1 | Retrieval diagnostic on baseline `docs_v0`, k=5: v1-legacy top-1 for 8/20 questions; v1 fills 47/100 top-5 slots; 16/20 questions retrieve a lead-in without its code | 20 dev questions written by Claude (no feedback involved) | Dev result, n=20 (small) | `results/run_2026-12-08/retrieval_diagnostic.json` |
| 2026-12-08 | 2 | Synthetic generator (qwen/qwen3.8-27b, prompt v1): 140/140 outputs valid JSON on the first try | 140 synthetic items | **SYNTHETIC — not a headline result** | `results/run_2026-12-08/synthetic_generation.json` (main run, 134) + pilot (6) |
| 2026-12-08 | 2 | Style of synthetic comments: median 172 chars, 1.4% "please", 5.0% multi-line, 24.3% with an edited answer; ratings −1/0/+1 = 44/40/56 | 140 synthetic items | **SYNTHETIC — not a headline result** | `results/run_2026-12-08/style_stats_synthetic.json` |
