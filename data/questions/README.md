# Question sets

| File | What | Written by | Use |
|---|---|---|---|
| `diagnostic_dev.txt` | 20 version-neutral how-to questions | Claude, 2026-12-08 | Retrieval diagnostic while building fixes (DEV only, never final numbers) |
| `questions_v1.jsonl` | 70 questions for feedback collection: topic, `version_hint` (neutral / v1 / v2), `scope` (in / out of the corpus) | Claude, 2026-12-08, from the snapshot's page titles | Suggested questions in the UI; input to the synthetic feedback generator |

Notes:
- `scope` is Claude's judgment from page titles, **not verified** page by page. Treat it as a hint, not a label.
- The two files share no questions (checked by `tests/test_questions.py`).
- Questions typed freely by raters in the UI are stored in the DB, not here.
