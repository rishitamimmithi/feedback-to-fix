# e2e_smoke_NOT_HUMAN.db — test data, NOT human feedback

Written 2026-12-08 by Claude's automated end-to-end check of Phase 1 (Streamlit AppTest → live API → SQLite).
It holds 2 answers and 1 feedback row whose `source` column says `human`, but no human wrote them.

- Kept on Rishita's request (2026-12-08). Not in git (`*.db` is ignored).
- `app/data_guard.py` makes every DB engine and data loader refuse any path containing `NOT_HUMAN`,
  so evaluation code can never load it (tested in `tests/test_data_guard.py`).
