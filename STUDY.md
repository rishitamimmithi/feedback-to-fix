# STUDY.md — What each phase built, and how to explain it

One section per phase, written at the end of the phase (CLAUDE.md section 9).

---

## Phase 0 — Setup (done 2026-12-08)

### What was built, file by file
- **`scripts/fetch_docs.py`**: downloads only the Pipelines and Trainer folders of the `kubeflow/website` git repo, using a shallow, sparse clone. It copies 103 markdown pages into `data/docs_snapshot/` and writes two more files:
  - `manifest.jsonl`: one line per page with path, section, title, size, and a **version tag** (`v2`, `v1-legacy` or `n/a`) taken from the folder name.
  - `SNAPSHOT_INFO.md`: commit `78ea25a`, date, licence (CC BY 4.0) and page counts (62 v2, 38 v1-legacy, 3 Trainer).
- **`app/config.py`**: the only place that reads `.env`. `get_settings()` returns the key, model name, embedding model and database URL. It stops with a clear message if the key is missing or still the placeholder.
- **`app/llm.py`**: `chat(messages)` sends one HTTP POST to Groq's OpenAI-compatible endpoint with httpx and returns the reply text. Temperature defaults to 0 for repeatability. The HTTP client can be passed in, which is how tests fake Groq.
- **`app/rag/smoke.py`**: a throwaway check that the pieces connect. It scores every page by counting question words, with title words counting 5×. It puts the best page into a prompt, calls `chat` and prints the answer and the source page. Phase 1 replaces this retriever.
- **`tests/`**: 7 tests (config, llm, smoke) that use no network and no real key.
- **`requirements.txt`**: 4 pinned packages. **`NOTES.md`** has a "Model record" section: `openai/gpt-oss-20b` on Groq, chosen 2026-12-08.

### How data flows
```
kubeflow/website ──fetch_docs.py──> data/docs_snapshot/*.md + manifest.jsonl   (once)

question ──> smoke.load_pages() ──> pick_best_page() ──> build_messages()
                                                            │
             config.get_settings() ──key, model──> llm.chat() ──HTTPS──> Groq
                                                            │
                                              answer + source page printed
```

### Most important functions to read
1. `chat()` in `app/llm.py`: a raw LLM API call (URL, auth header, JSON body, parsing the reply). It also shows the testing trick of passing in the client.
2. `score_page()` and `pick_best_page()` in `app/rag/smoke.py`: the simplest retriever possible. Its weakness is why Phase 1 needs better retrieval.
3. `guess_version()` in `scripts/fetch_docs.py`: tiny, but its version tag is what lets us measure "outdated version" bugs later.

### Interview questions, with model answers

**Q1. Why read the API key through one config module instead of `os.getenv` everywhere?**
One place to read it means one place to check it. A missing key fails at start-up with a clear message ("copy .env.example to .env") instead of a confusing 401 deep inside a request. It also makes the rule "keys only in `.env`" easy to keep: no other file touches secrets, `.env` is in `.gitignore`, and tests can swap in fake settings. If a key is committed, it's in git history for good. You have to revoke it, because deleting the line doesn't remove it from history.

**Q2. How do you unit-test code that calls a remote LLM API without hitting the network?**
Inject the dependency. `chat()` accepts an `httpx.Client`. In the test we pass a client built on `httpx.MockTransport`, whose handler records the request and returns a fake Groq-style JSON reply. We then assert on what we sent (URL, `Bearer` header, model in the body) and on what we parsed. The tests are fast, free, deterministic and safe for CI. Separately, one real call (the smoke script) checks the live integration.

**Q3. Why does whole-page keyword counting favour long pages, and how do BM25 and embeddings deal with that?**
A raw count adds up every occurrence. A long page says "pipeline" 80 times just because it is long, so it beats a short page that is exactly about the question. We saw this happen: for "How do I compile a pipeline…?" it picked `migration.md` over `compile-a-pipeline.md`.
- **BM25** fixes this two ways. Term frequency saturates (the 80th "pipeline" adds almost nothing), and scores are normalised by document length against the average length (parameter `b`). It also weights rare words higher (IDF), so "compile" counts more than "pipeline".
- **Embeddings** turn each chunk into a fixed-size vector, so length doesn't add up the same way. Chunking also keeps the units small and similar in size.

### Practice task for later
Write `score_page_normalized(question_words, page)` in `app/rag/smoke.py`. Divide the body count by `math.log(len(body_words) + 2)` and keep the title bonus. Add a test with a fake long page that repeats "pipeline" and a short page titled "Compile a Pipeline", and check that the short page wins. Then run the smoke script and see which page it picks now.

### What I researched this phase, what we adopted, and why
- **Abridge, "Continual Monitoring… Part 2"** is the blueprint for this project. It splits feedback into atomic units, sorts them into more than 50 categories, and reports 78% agreement with experts against a 17% majority-class baseline.
  - **Adopted:** the pipeline shape.
  - **Adopted for Phase 4:** the majority-class baseline (approved).
  - Abridge gives no kappa or sample size; being open about those is where we add something.
- **Abridge, "Validating and Using LLM Judges":** raw agreement misleads when labels are skewed, and prompt work needs separate splits. **Adopted:** κ and a dev/held-out split.
- **Dai et al. 2025 (arXiv 2512.04118):** clustering put 148 of 467 real safety comments into "noise". **Adopted for Phase 5:** inspect and report the noise bucket.
- **Barnett et al. 2024, "Seven Failure Points" of RAG:** a citable list of RAG failure types. **To try in Phase 3** (needs approval): map our taxonomy labels onto it.
- **kubeflow/docs-agent README:** it indexes the same repo. **Adopted:** the same corpus source, so findings transfer. We could not use its model family (Llama is not available on our Groq key), which is a limitation for the write-up.

---

## Phase 1 — Target RAG + API (done 2026-12-08)

### What was built, file by file
**RAG (`app/rag/`)**
- **`loader.py`** reads `manifest.jsonl` and returns each page with its text and version tag.
- **`chunker.py`** cuts pages into 1,439 chunks:
  - removes front matter and shortcodes, splits at headings, keeps code blocks whole, groups paragraphs up to 1,000 characters
  - **naive on purpose** in three ways, each copied from a real docs-agent issue:
    - a code block is separated from the "run this:" sentence that introduces it
    - code chunks don't get the heading in their text
    - long tables are cut mid-row
- **`embed.py`** turns texts into 384-number vectors with `all-MiniLM-L6-v2`. An "embedder" is just a function, which lets tests use a fake one.
- **`index.py`** (`python -m app.rag.index`) stores every chunk, its vector and its metadata (path, version, kind, heading) in Chroma collection `docs_v0`.
- **`retrieve.py`** embeds the question and returns the 5 nearest chunks with a cosine score. It deliberately has no version filter.
- **`answer.py`** builds the prompt from `prompts/v1/rag_answer_system.txt` plus numbered chunks, and asks the LLM to cite chunk ids. If nothing was retrieved it skips the LLM.
- **`pipeline.py`** has `ask(question)`, which runs retrieve and then answer. It loads the model once and tags each answer with `rag_version`.

**Storage, API and UI**
- **`app/db/models.py`** defines the tables `answers` (question, answer, chunk ids, model, rag_version) and `feedback` (rating −1/0/1, comment, edited answer, source human/synthetic). The database itself rejects bad ratings and sources.
- **`app/db/session.py`** creates the engine. For SQLite it turns on foreign keys, and tests use an in-memory database.
- **`app/api/main.py`** is the FastAPI app:
  - `POST /ask` saves the answer and returns it with its sources.
  - `POST /feedback` checks the answer exists (404 if not) and saves the rating.
  - `GET /health`.
  - The database and the RAG are passed in as *dependencies*, so tests can swap them for fakes.
- **`app/ui/app.py` + `client.py`** are the Streamlit page. Ask, see the answer and sources, then pick a rating, add a comment or a corrected answer, and send. The page talks to the API over HTTP.

**Logging and checks**
- **`app/llm.py`** now logs every call's metadata (model, server fingerprint, tokens, latency, status) to `results/llm_calls.jsonl`, never the key or the prompt.
- **`scripts/retrieval_diagnostic.py`** checks retrieval with no LLM, on 20 version-neutral dev questions: how often old v1 docs win, and how often a lead-in arrives without its code.

### How data flows
```
(once)  docs_snapshot ─loader─> pages ─chunker─> chunks ─embed─> vectors ─index─> Chroma docs_v0

(each question)
Streamlit ──HTTP POST /ask──> FastAPI ──> pipeline.ask()
                                             ├─ retrieve(): embed question → top-5 chunks from Chroma
                                             └─ generate_answer(): prompt v1 + chunks → Groq (logged)
                              FastAPI <── answer + chunks ── saves row in `answers` (id, chunk_ids, rag_version)
Streamlit <── answer, sources, answer_id

(rating)  Streamlit ──POST /feedback {answer_id, rating, comment, edited}──> FastAPI ──> row in `feedback`
```

### Most important functions to read
1. `chunk_page()` in `app/rag/chunker.py`: where the deliberate bugs come from. Every later phase depends on understanding them.
2. `retrieve()` in `app/rag/retrieve.py`: the whole of vector search in 10 lines (embed, query, distance → score).
3. `ask()` and `feedback()` in `app/api/main.py`: request validation with pydantic, dependencies, saving rows, the 404 case.

### Interview questions, with model answers

**Q1. Your RAG answered "How do I compile a pipeline?" with a command that doesn't exist. Walk me through why.**
- The two top chunks were both just "Compile pipelines / For example:", a heading plus a lead-in. A short chunk made almost entirely of the question's words gets a vector very close to the question, so it scored 0.864, the highest.
- The useful part, the `kfp dsl compile --py` code, was a separate chunk and wasn't retrieved.
- So the model saw "there is a CLI way to compile" with no command, and filled the gap with a plausible but wrong `kfp compile …` and an invented flag.
- Fixes: attach the next code chunk to a retrieved lead-in, merge very short lead-ins into the next block, or give every chunk its page and section context.
- It's one example, so I'd measure it over a question set before claiming a rate. Our diagnostic shows 16/20 dev questions retrieve a lead-in without its code.

**Q2. Why store `rag_version` and `chunk_ids` with every answer?**
- Feedback is only useful if you can trace it to what produced the answer. `chunk_ids` tell us *what was retrieved*, so "wrong version" feedback can be checked against the actual chunks (was a v1 chunk there?). Phase 6 regression tests can then assert on retrieval directly.
- `rag_version` (`docs_v0+prompt_v1+k5`) separates feedback on the baseline from feedback after a fix, so before/after comparisons don't mix systems. It's the same idea as logging model and prompt versions in any ML experiment.

**Q3. How do you test a FastAPI route without the real RAG or a real database?**
- Use dependency injection. The routes get their database session from `get_db` and the RAG from `get_rag` via `Depends`.
- In tests, `app.dependency_overrides` swaps these for a fresh in-memory SQLite database (`sqlite://` with a `StaticPool`, so every session sees the same database) and a fake RAG function that returns a fixed answer.
- `TestClient` then sends real HTTP requests to the app in-process. We assert on status codes (201, 404, 422) and query the database to check the stored row.
- The tests take milliseconds, need no network or API key, and give the same result every run.

**Bonus Q. Why is "v1 fills 47/100 top-5 slots" not as damning as it sounds, and what would make it damning?**
- v1 chunks are 45% of the index, so 47% of slots means retrieval is *indifferent* to version, not biased toward old docs. The problem is that nothing prefers current docs for a version-neutral question.
- It would be worse if v1 beat a v2 chunk that answers the question better. That needs per-question relevance labels, which is a Phase 6 job.
- Also, n=20 dev questions is small, and they were written by us.

### Practice task for later
Write `merge_short_lead_ins(chunks, max_chars=80)` in a new file `app/rag/fixes.py`. Given one page's chunk list, when a prose chunk ends with ":", is shorter than `max_chars` (not counting the heading), and is followed by a code chunk, merge the two into one chunk (prose text + "\n" + code text, kind "prose+code"). Test it with a 3-chunk fake page. Then think about why this changes chunk ids, and what that would break in `answers.chunk_ids` history.

### What I researched this phase, what we adopted, and why
- **docs-agent #331, #342 (your own issues) and #295:** the three real bugs our baseline reproduces on purpose (old versions winning, lead-ins without code, chunks without context). **Adopted:** your #331 metric (v1 share of top-1/top-5) as our diagnostic, and the #342 query-time fix as a planned Phase 6 fix. In the write-up these count as your prior work, not outside evidence.
- **docs-agent issues list, page 1 of 5:** most open issues are about chunking, version ranking and evaluation; none are about user feedback. **Adopted as motivation:** our starting taxonomy labels match real bug reports, and feedback is the gap.
- **Shaukat et al. 2026 (arXiv 2603.06976), 36 chunking strategies:** grouping paragraphs beat fixed character chunks (nDCG@5 ≈ 0.459 vs 0.244). MiniLM is a bit weaker than bge-m3 but ranks strategies the same way. **Adopted:** paragraph grouping and MiniLM. The paper didn't test docs with code, so we can't claim it covers our case.
- **Ideas implemented (logged in NOTES.md):** version metadata on every chunk plus the retrieval diagnostic, and the per-call LLM log. The log already turned up something useful: Groq's server fingerprint changes from call to call.

---

## Phase 2 — Collect feedback (built 2026-12-08; human collection still open: 0/100)

### What was built, file by file
**Your three requests**
- **`app/data_guard.py`** refuses any path or database URL containing `NOT_HUMAN` or `quarantine`. `make_engine` and every feedback loader call it, so `e2e_smoke_NOT_HUMAN.db` can't reach evaluation (tested).
- **`app/ratelimit.py`** keeps calls inside the Groq free plan. It keeps a 60-second sliding window of calls and their token counts, and waits when the next call wouldn't fit under 80% of the per-minute limits (24 requests, 6,400 tokens). It refuses to spend the last 100 requests of the day. **`app/llm.py`** retries a 429 after `retry-after` seconds, takes a `model=` override, and keeps one limiter per model, because Groq counts limits per model.
- **The #342 draft** now has a 9-step reproduction checklist to complete on docs-agent before posting.

**Collecting human feedback**
- **`data/questions/questions_v1.jsonl`**: 70 questions (55 neutral, 8 about v2, 7 about v1; 11 deliberately outside the corpus), written by Claude. The in/out-of-scope labels are unverified hints.
- **UI (`app/ui/app.py`)**:
  - a 🎲 "suggest a question" button and a nickname box
  - a sidebar counter, "Human feedback collected: N / 100"
  - the form disappears after sending, so one answer isn't rated twice by accident
  - a **neutral** tip, which names no problem types
- **API:** feedback now stores an optional `rater` nickname, and `GET /stats` returns the progress counts. `data/feedback/RATER_INSTRUCTIONS.md` is a neutral instruction sheet for friends.

**Shared feedback format and loading**
- **`app/feedback/schema.py`**: `FeedbackItem`, one validated shape for every feedback item. It has the same fields for human and synthetic items, plus provenance fields for synthetic ones.
- **`app/feedback/load.py`**: the *only* way analysis code reads feedback. It applies the quarantine guard, validates every line, and fails if a file has the wrong `source` or duplicate ids.
- **`scripts/export_feedback.py`**: database (human rows only) → `data/feedback/human/feedback.jsonl`. It isn't committed to git until you decide about your friends' privacy.

**Synthetic feedback**
- **`app/feedback/synthetic.py` + `scripts/generate_synthetic_feedback.py`**:
  - For each question, it gets the real RAG answer (cached) and picks 2 of 5 personas.
  - `qwen/qwen3.8-27b` writes feedback as that persona and returns JSON. The JSON is validated with pydantic, with one retry if invalid.
  - Items are labelled `source=synthetic` with the generator model, prompt version, persona and temperature.
  - The run can resume, and writes a report.
- **`prompts/v1/synthetic_feedback_system.txt`, `synthetic_personas.yaml`**: the generator prompt (it never contains our label names) and the 5 style cards.
- **`scripts/style_stats.py`**: comment length, "please" rate, multi-line rate, lowercase rate and rating mix, per source.

### How data flows
```
HUMAN:      rater ─UI─> POST /ask ─> RAG ─> answers table
                    └─> POST /feedback {rating, comment, edited, rater} ─> feedback table (source=human)
            export_feedback.py ─(guard: no NOT_HUMAN)─> data/feedback/human/feedback.jsonl

SYNTHETIC:  questions_v1 ─> RAG (gpt-oss-20b) ─> data/rag_answers/answers_v1.jsonl (cache)
                         └─> persona plan (seed 13) ─> qwen3.8-27b ─JSON─> pydantic ─> data/feedback/synthetic/synthetic_v1.jsonl

PHASE 3+:   load_feedback(files, expected_source) ─> FeedbackItem list    (human and synthetic loaded separately)
All LLM calls ─> RateLimiter(model) ─> Groq ─> results/llm_calls.jsonl
```

### Most important functions to read
1. `RateLimiter.wait_for_slot()` in `app/ratelimit.py`: a sliding-window rate limiter in about 20 lines. It's a classic interview topic.
2. `load_feedback()` in `app/feedback/load.py`: how one small function enforces the "synthetic never mixed with human" rule in code.
3. `generate_one()` and `parse_output()` in `app/feedback/synthetic.py`: getting reliable structured output from an LLM (extract the JSON, validate it with pydantic, retry with a reminder). Phase 3 builds on exactly this.

### Interview questions, with model answers

**Q1. Why generate synthetic feedback with a different model than the one that will classify it?**
- Models tend to do better on text they or their model family wrote. Maheshwari et al. (2024) measured a positive "bias factor" for smaller models on their own data.
- If gpt-oss-20b wrote the feedback and then classified it, agreement could look better than it would on real users' text.
- So qwen writes the feedback and gpt-oss classifies it. Even then, synthetic results only compare setups (prompt A vs B, *relative*). They never give an absolute accuracy, because research shows synthetic data tracks rankings better than absolute scores.

**Q2. Why is synthetic feedback never used for the headline accuracy number?**
- The headline claim is about how well the pipeline handles *real users'* feedback, and synthetic feedback differs from it in measurable ways. Our 140 items have a median comment of 172 characters, and personas drift long: the "annoyed" persona's median is 271 characters.
- The generator prompt also mentions issues like versions and made-up content, which nudges comments towards our problem areas. And the generator sometimes "knows" facts that are wrong.
- Mixing synthetic into the gold set would inflate the score and hide those differences. So the two sources live in separate files, are loaded separately, and the loader fails on mixed files.

**Q3. How do you stay inside an API's rate limits when calls have very different sizes?**
- A fixed sleep between calls is either too slow for small calls or too fast for big ones. Instead, keep a sliding window of the last 60 seconds of (time, tokens) and, before each call, estimate its tokens (characters ÷ 4 plus expected output). Wait until the oldest calls leave the window and the new call fits under the limit.
- Aim below the real limit (80%), because estimates are rough. Still handle 429 responses by waiting `retry-after` seconds and retrying: our run had 3 such retries out of 140 calls.
- Track the daily budget from response headers and stop early to keep a reserve for real users.
- Our run: 212 calls with no failures, at the cost of about 40 minutes of waiting in total.

**Bonus Q. You found your refusal detector said "0/11" when the truth was "11/11". What happened, and what's the general lesson?**
- The model wrote "couldn’t" with a typographic apostrophe (U+2019), and my check matched only the plain `'`.
- The lesson for deterministic checks on LLM output is to normalise text (Unicode quotes, case, whitespace) before matching.
- More generally, when a result looks surprising, read a few raw examples before believing the number. I caught this by reading three answers, which overturned the "conclusion" in one step.

### Practice task for later
In `app/ratelimit.py`, add a `seconds_until_reset_today` field read from the `x-ratelimit-reset-requests` header (format like `1m26.4s` or `2h3m`). Write a function `parse_duration("1m26.4s") -> 86.4` with tests for `"705ms"`, `"59.9s"` and `"2h3m"`. Then make `DailyBudgetExhausted`'s message say how long to wait.

### What I researched this phase, what we adopted, and why
- **RealUserSim (Salesforce, 2026):** LLM user simulators write polished, wordy text ("Formalism Ceiling"); gpt-oss-20b averages 223 characters with "please" in 32% of messages. Persona profiles with example messages and a "don't clean up the writing" instruction helped (style match rose from 6.2% to 26.2%).
  - **Adopted:** style cards, the anti-cleanup instruction, and a style-stats script to measure the gap.
  - **Result:** politeness was fixed (only 1.4% "please") but length wasn't (median 172 characters, and the "annoyed" persona's median was 271).
- **Maheshwari et al. 2024, "Efficacy of Synthetic Data as a Benchmark":** synthetic data preserves rankings better than absolute scores, and small models are biased towards their own data. **Adopted:** a different generator family (qwen) from the classifier (gpt-oss), and synthetic results used for relative comparisons only.
- **Our own findings this phase:**
  - The RAG correctly declines all 11 out-of-scope questions, but also says "couldn't find" on up to 10 of the 59 in-scope ones. One hand-checked case is the lead-in bug again: same root cause as the Phase 1 invented command, different symptom.
  - My own analysis bug (curly apostrophe) and a corrupted PROGRESS.md table, both fixed and logged.
