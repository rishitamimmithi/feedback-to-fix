# NOTES.md — Design decisions

| Date | Decision | Alternatives considered | Why |
|---|---|---|---|
| | Regression tests checked by deterministic code | LLM judge | Judges add their own errors; tests must be repeatable |
| | Synthetic feedback labelled `source=synthetic`, kept out of the gold evaluation | Mix real and synthetic | Headline numbers must reflect real human feedback |
| | Human-labelled gold set with dev / held-out split | Evaluate on everything | Avoid tuning prompts on the numbers we report |
| | New taxonomy categories need my approval | Auto-add LLM clusters | Clusters can be noise; a human decides what is a real category |
| | Start with SQLite, move to Postgres in Phase 7 | Postgres from day 1 | Simpler to learn first; same SQLAlchemy code later |
| 2026-12-08 | Python 3.11 from the deadsnakes PPA (Rishita runs the sudo install) | Python 3.10 (system); uv | CLAUDE.md asks for 3.11+; the system had 3.10 with no venv/pip |
| 2026-12-08 | Call Groq with plain httpx against its OpenAI-compatible endpoint | `groq` SDK; `openai` SDK | httpx is already allowed (no new dependency); the raw request is easy to explain and to mock in tests |
| 2026-12-08 | `temperature=0` by default for LLM calls | Default temperature | Makes experiment runs as repeatable as the API allows |
| 2026-12-08 | Corpus = kubeflow/website `components/pipelines` (v2 + legacy-v1) + `components/trainer`, snapshot commit 78ea25a (2026-12-07) | Also scrape trainer.kubeflow.org; also the KFP SDK readthedocs | Same source repo docs-agent indexes, so findings transfer. One git repo with one licence (CC BY 4.0) is simple to snapshot. Trainer's full docs are on another site; only 3 overview pages are included (limitation) |
| 2026-12-08 | "SDK" docs = the KFP SDK pages inside pipelines/ (user-guides, legacy-v1/sdk) | Separate SDK reference site | Section 4 asks for SDK docs; these pages are what users actually read on kubeflow.org |
| 2026-12-08 | Snapshot committed to git (≈1 MB markdown) | Re-download on every clone | Reproducible corpus; CC BY 4.0 allows redistribution with attribution |
| 2026-12-08 | Each page gets a `version` tag (v2 / v1-legacy / n/a) from its folder, stored in manifest.jsonl | Detect the version from page text | Folder is how the site itself separates versions; lets later phases measure version confusion directly (Research idea, Phase 0) |
| 2026-12-08 | Phase 0 smoke uses whole-page keyword retrieval, not embeddings | Build embeddings now | Phase 0 only proves the plumbing; real chunking + embeddings + Chroma are Phase 1's job |
| 2026-12-08 | Phase 4 reports a majority-class baseline next to accuracy and Cohen's κ (approved by Rishita) | Accuracy + κ only | With skewed labels, raw accuracy can look good while beating "always guess the top label" by little (Abridge reports 78% vs a 17% baseline). The baseline makes our number honest |
| 2026-12-08 | Pin exact package versions in requirements.txt (python-dotenv 1.2.4, httpx 0.29.0, PyYAML 6.0.4, pytest 9.2.0) | Unpinned names | A fresh clone must install what we tested (Phase 7/8 reproducibility goal) |
| 2026-12-08 | Smoke run used `openai/gpt-oss-20b` via a one-off `LLM_MODEL=` override; `.env` was not edited | Edit `.env`; `openai/gpt-oss-120b`; `qwen/qwen3.8-27b` | Rishita's Groq key gets `404 model_not_found` for `llama-3.1-8b-instant`, and `/models` lists no Llama chat model for this key. gpt-oss-20b is the smallest general model available. **Open:** choose the project model (see PROGRESS open questions) |
| 2026-12-08 | Project LLM = Groq `openai/gpt-oss-20b` (set in `.env`, `.env.example` and the `config.py` default), chosen by Rishita | Enable Llama-3.1-8B in the Groq console (same family as docs-agent); `gpt-oss-120b` | Available on this key today and free tier. Limitation for the write-up: a different model family from docs-agent's Llama-3.1-8B, so findings may not transfer one-to-one |

## Model record

Exact model in use, as reported by Groq's API (checked 2026-12-08 13:34 UTC, `GET /openai/v1/models/openai/gpt-oss-20b` and one chat call):

| Field | Value |
|---|---|
| Provider / endpoint | Groq, `https://api.groq.com/openai/v1/chat/completions` |
| Model ID (in `.env` as `LLM_MODEL`) | `openai/gpt-oss-20b` |
| Model ID echoed in the chat reply | `openai/gpt-oss-20b` |
| `system_fingerprint` of that reply | `fp_f102a3179c` (changes if Groq updates the serving stack; re-check before final runs) |
| Display name / owner | GPT OSS 20B / OpenAI (model card: https://openai.com/index/gpt-oss-model-card) |
| Hugging Face ID | `openai/gpt-oss-20b` |
| Added to Groq (`created`) | 2025-08-05 (Unix 1754407957) |
| Context window / max output | 131,072 / 65,536 tokens |
| Features listed | tools, json_mode, structured_outputs, reasoning; sampling params incl. `seed` |
| Listed price (if on a paid plan) | $0.00000017 per prompt token, $0.00000036 per completion token |
| Chosen on | 2026-12-08 (by Rishita, replacing `llama-3.1-8b-instant`, which returns `404 model_not_found` for this key) |
| Our settings | `temperature=0` |

Every run in `results/` should record the model ID and `system_fingerprint` it actually got.
