# NOTES.md — Design decisions

| Date | Decision | Alternatives considered | Why |
|---|---|---|---|
| | Regression tests checked by deterministic code | LLM judge | Judges add their own errors; tests must be repeatable |
| | Synthetic feedback labelled `source=synthetic`, kept out of the gold evaluation | Mix real and synthetic | Headline numbers must reflect real human feedback |
| | Human-labelled gold set with dev / held-out split | Evaluate on everything | Avoid tuning prompts on the numbers we report |
| | New taxonomy categories need my approval | Auto-add LLM clusters | Clusters can be noise; a human decides what is a real category |
| | Start with SQLite, move to Postgres in Phase 7 | Postgres from day 1 | Simpler to learn first; same SQLAlchemy code later |
