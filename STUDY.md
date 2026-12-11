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
- **`data/questions/questions_v1.jsonl`**: 70 questions (55 neutral, 8 about v2, 7 about v1; 11 deliberately outside the corpus), LLM-written. The in/out-of-scope labels are unverified hints.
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
- Our run: 213 calls (140 synthetic-feedback + 73 RAG answers) with no failures; 3 retries after a 429, on 2 of the calls; about 40 minutes of waiting in total (local call log `results/llm_calls.jsonl`, calls before 15:00 UTC on 2026-12-08).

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

## Phase 3 — Decompose + classify (built 2026-12-08; synthetic run stopped at 69/140 by design on 2026-12-09, no human data yet)

### What was built, file by file
- **`app/structured.py`**: `call_structured()` asks the LLM for JSON, validates it with a pydantic schema plus an optional extra `check`, and on failure **shows the model its own bad reply and the exact error**, up to 3 attempts. It returns the value *and* how many attempts it took, so the invalid-JSON rate can be measured. `JSON_MODE` turns on Groq's JSON mode and low reasoning effort.
- **`taxonomy.yaml` + `app/taxonomy.py`**: version 1 has the 9 starting labels from CLAUDE.md (two levels: e.g. `retrieval.outdated_version`), each with a one-line definition. The loader checks ids are unique and that `other` exists, and renders the list for prompts.
- **`pipeline/decompose.py`**: one feedback item → a list of atomic units, each `{text, polarity: problem | praise | neutral}`. A bare rating with no comment returns no units without calling the LLM. **Prompt v2** (`prompts/v2/decompose_system.txt`) replaced v1 after a 3-item pilot showed v1 split "thanks" and background into separate units and copied the corrected answer as units (pilot outputs kept in `results/run_2026-12-08/pilots/`).
- **`pipeline/classify.py`**: labels all units of one item in one call, in two setups: **zero-shot** (definitions only) and **few-shot** (plus 10 handwritten examples in `prompts/v1/classify_examples.yaml`, written for the prompt, not taken from data). A custom check rejects answers with missing units, wrong order or labels outside the taxonomy. `is_low_confidence()` marks a unit low-confidence when the two setups disagree or either says "low".
- **`pipeline/run_phase3.py`**: runs decompose + both classifiers over a source (`synthetic` or `human`), writes one line per item to `data/processed/units_<source>_v1.jsonl` (resumable), then a report: invalid-first-try rate per step, label counts, zero- vs few-shot agreement and Cohen's κ, low-confidence count. Synthetic reports carry "SYNTHETIC — not a headline result". It now stops cleanly with a resume hint when Groq's limit is hit.

### How data flows
```
FeedbackItem (load_feedback, one source only)
  └─ has comment/edit? ──no──> units = []   (no LLM call)
        └─yes─> decompose (JSON, validated, ≤3 tries) ─> units [{text, polarity}]
                  ├─> classify zero_shot ─> label + confidence per unit
                  └─> classify few_shot  ─> label + confidence per unit
                        └─> final label = few_shot (provisional); low_confidence = disagree or "low"
  ─> data/processed/units_<source>_v1.jsonl ─> report: results/run_<date>/phase3_<source>_report.json
```

### Most important functions to read
1. `call_structured()` in `app/structured.py`: the whole "reliable JSON from an LLM" pattern in ~25 lines.
2. `make_check()` in `pipeline/classify.py`: validation beyond the schema (right number of units, right order, only known labels), the part pydantic alone can't do.
3. `build_report()` in `pipeline/run_phase3.py`: how invalid-JSON rate, agreement and κ are computed.

### Interview questions, with model answers

**Q1. Why split feedback into atomic units before classifying?**
- One comment often holds several problems ("wrong command, and the table is cut off"). One label per comment would lose all but one, and counts per problem type would be wrong.
- Units make every downstream step simpler: one unit = one label, one cluster point, one possible regression test. This follows Abridge's "atomic units" idea for clinician feedback.

**Q2. Your zero-shot and few-shot classifiers agree on most units. Does that mean the classifier is accurate?**
- No. Agreement between two setups of the *same* model measures **stability**, not correctness: both can be wrong in the same way. Accuracy needs human gold labels (Phase 4), which wait for human data.
- I report setup agreement with Cohen's κ only as a consistency check, and I use disagreement as a cheap low-confidence signal (consistency-based confidence, Xiong et al.). Those units go to discovery.

**Q3. What do you do when the LLM returns invalid JSON?**
- Validate with a schema (pydantic) plus business checks, and if it fails, retry *with the model's own reply and the exact error message*. Specific feedback fixes more than "try again".
- Cap retries (3), record attempts per call, and report the invalid-first-try rate, so prompt or model changes can be compared on reliability, not just on labels.
- Turn on the provider's JSON mode where it exists, but still validate: JSON mode guarantees syntax, not the right fields or labels.

**Bonus Q. You changed the decomposition prompt after a 3-item pilot. Isn't that tuning on your data?**
- It was tuned on 3 *synthetic development* items, never on evaluation data, and both pilots are kept. But yes, it's a risk: the prompt may suit synthetic text better than real text. That's why the purge plan re-checks every prompt on the human dev set, and the human held-out set is never used for prompt changes.

### Practice task for later
Write `tests/test_unit_quality.py` with a function `units_look_atomic(units)` that flags a unit containing " and " joining two verbs, or two sentences. Run it over `data/processed/units_synthetic_v1.jsonl` and count how many units it flags (by hand, check 5 of them: real over-merges or false alarms?).

### What I researched this phase, what we adopted, and why
- **TnT-LLM (Wan et al.):** LLMs can produce and apply a taxonomy, but labels need human validation. **Adopted:** LLM labels are provisional until Phase 4's human comparison.
- **Xiong et al., "Can LLMs express their uncertainty?":** verbalised confidence is over-confident; consistency across samples or prompts is a better signal. **Adopted:** low confidence = zero-shot and few-shot disagree, not just the model saying "low".
- **FActScore (abstract only):** split long text into atomic facts before judging. **Adopted** the atomic-unit idea for feedback (it also matches Abridge's approach).
- **Our own finding this phase:** Groq's free plan allows gpt-oss-20b 200,000 tokens per day (Groq's own 429 message, `results/llm_calls.jsonl`, 2026-12-08T17:41:36Z), and we hit it with only 306 of 1,000 daily requests used. Budget tokens, not just requests. The run now stops itself instead of silently sleeping.

## Phase 4 — Gold labels + evaluation (tooling built 2026-12-09; waiting for human data, no gold labels yet)

### What was built, file by file
- `pipeline/split.py`: decides dev or held-out **per question**, using a hash of the normalised question text
  (~40% held out). Same question → same side, always, in any order. `python -m pipeline.split` writes the list.
- `pipeline/gold.py`: where your labels live (`data/gold/labels_<source>.jsonl`, append-only) and the labelling queue
  (dev first, no LLM labels in it).
- `scripts/label_units.py`: the labelling helper. One key per label, `x` for "not a real unit", missed points typed
  after each comment, undo, resume. You never see what the LLM said.
- `pipeline/evaluate.py`: joins your labels with the LLM's, and reports accuracy and Cohen's κ on **problem labels
  only**, the majority-class baseline, per-label precision/recall/F1, a confusion matrix, praise separately,
  decomposition precision/recall, and 95% bootstrap intervals that resample whole questions.
- `pipeline/run_phase3.py --reclassify`: re-labels the same units with a new classifier prompt, so your gold labels
  stay valid.
- `scripts/anonymise_feedback.py`: nicknames → rater_01..., and flags emails/links/phones/@handles for you to check.
- `HUMAN_RUN.md`: the day-by-day runbook.

### How data flows
```
feedback.jsonl (human) → Phase 3 → units_human_v1.jsonl (LLM labels)
                                         │
             split (by question hash) ───┤
                                         ▼
   label_units.py (blind) → data/gold/labels_human.jsonl (your labels + unit text + side)
                                         │
     evaluate.py: join on unit id (refuse if the text changed or the side changed)
        → dev report (any time) / held-out report (--final, logged)
```

### Most important functions to read
- `pipeline/split.py::side_of`: the whole leakage guarantee is these three lines.
- `pipeline/evaluate.py::full_report` and `bootstrap_ci`: what the headline is and how its interval is computed.
- `pipeline/evaluate.py::join_rows`: the two refusals (side changed, unit text changed) that keep results honest.

### Interview questions, with model answers
- **Why split by question instead of randomly?** Each answer gets several pieces of feedback, often saying the same
  thing. A random split puts near-copies on both sides, so held-out partly measures memorised dev cases and looks
  better than it is. Grouping by question means held-out questions are genuinely unseen.
- **Why is the headline problem-labels only?** The decomposer already tags each unit as praise or problem, and
  the classifier sees that tag. Agreeing on "praise" is nearly free, so including it would inflate accuracy and κ.
  Praise gets its own precision/recall.
- **What does κ add over accuracy?** Accuracy counts agreement; κ subtracts the agreement you'd expect by chance
  given how often each label is used. With one dominant label, 70% accuracy can be κ ≈ 0.
- **Why a majority baseline, and why pick its label on dev?** It answers "is the classifier better than always
  guessing the most common problem?" Picking that label on held-out would use held-out labels, which is a small leak.
- **Why bootstrap by question?** Units about one question share context, so their errors are correlated.
  Resampling single units pretends they are independent and gives an interval that is too narrow. A test shows the
  question-level interval is wider when errors cluster.
- **How do you stop yourself tuning on held-out?** Held-out needs `--final`, and every look is appended to a
  committed log, so a second look is visible in git history.
- **Why is labelling blind?** If you see the model's label you tend to accept it (anchoring), which inflates agreement.

### Practice task for later
Run `pytest tests/test_evaluate_full.py -k by_hand` and recompute κ for the 5-pair fixture on paper
(po = 0.8, pe = 0.48 → κ = 0.615). Then change one prediction and predict the new κ before running the test.

### What I researched this phase, what we adopted, and why
No new web research this session (no outside sources were opened). The design follows two decisions you
approved on 2026-12-09 (grouped split; problem-only headline with a majority baseline) and the independent
review's finding 11 (AUDIT.md). The question-level bootstrap and dev-chosen baseline are standard
evaluation practice, applied here and logged in NOTES.md.

## Phase 5 — Discovery (built 2026-12-08; run 2026-12-09 on 69 synthetic items: 3 proposals, all rejected by Rishita)

### What was built, file by file
- **`pipeline/discover.py`**:
  1. `select_candidates()`: units labelled `other` or low-confidence; praise on which both setups agree is never a candidate.
  2. Embeds them with the same MiniLM model as the RAG and clusters with **HDBSCAN** (`cluster_vectors()`), which chooses the number of clusters itself and marks points that fit nowhere as noise.
  3. `group_clusters()`: a cluster must span **≥3 different feedback items** (one long comment can't create a category); failing clusters go to the noise bucket. Members are sorted by closeness to the cluster centre.
  4. `name_cluster()`: the LLM returns a name, level-1 group, **one-sentence inclusion criterion**, 1–3 example unit ids, whether the cluster is coherent, and `covered_by` if an existing label already fits. Checks reject example ids that weren't shown and labels that don't exist.
  5. `build_proposals()` writes a YAML for review, every proposal with `decision: pending`, plus the **whole noise bucket** for reading.
  6. `apply_decisions()` (`python -m pipeline.discover apply <file>`): only proposals Rishita marked `accept` (with a new unique label id) are added; the old taxonomy is saved to `taxonomy_versions/`, the version number goes up, `other` stays last, and each new label records `discovered_from` and the approval date.
- **`prompts/v1/name_cluster.txt`**: the naming prompt.
- **`scripts/purge_synthetic.py`** now also treats any taxonomy label with `discovered_from: synthetic` as a remnant, so a category found on synthetic data can't survive into final results.

### How data flows
```
units_<source>_v1.jsonl ─> candidates (other / low-confidence, not agreed praise)
   ─> MiniLM embeddings ─> HDBSCAN ─> clusters (≥3 feedback items) + noise
   ─> LLM names each cluster (name, criterion, examples, covered_by)
   ─> results/run_<date>/phase5_proposals_<source>.yaml  (decision: pending)
   ─> Rishita edits decisions ─> discover apply ─> taxonomy.yaml v2 (+ taxonomy_versions/v1.yaml)
```

### Most important functions to read
1. `group_clusters()`: the item-spread rule and how noise is kept, not thrown away.
2. `apply_decisions()`: how "a human approves before anything changes" is enforced in code (it refuses a file with no decisions).

### Interview questions, with model answers

**Q1. Why HDBSCAN rather than k-means for discovering new categories?**
- k-means needs k up front and forces *every* point into a cluster, so one-off remarks get pushed into fake "categories". HDBSCAN finds dense groups, picks their number itself, and leaves the rest as noise.
- The noise bucket matters: LLooM reports topic models leaving many examples uncategorised, and in safety work real problems hide in the long tail (Dai et al.), so the noise is listed for a human to read.

**Q2. How do you stop the LLM from inventing categories?**
- The LLM only *proposes*; it must name concrete member units as examples (checked in code), give an inclusion criterion that can be tested, and say if an existing label already covers the cluster. A cluster must come from ≥3 feedback items.
- A human accepts or rejects each proposal; only accepted ones enter a new taxonomy version, and the run is reproducible from the saved proposals file.

### Practice task for later
Add `--min-cluster-size` to `python -m pipeline.discover propose` and print how the number of clusters and the noise size change for 3, 4, 6 and 8 (no LLM needed if you comment out naming). Which value gives clusters you would actually accept?

### What I researched this phase, what we adopted, and why
- **LLooM (Lam et al., CHI 2024):** distil text into short points, cluster them, have an LLM synthesise concepts with explicit inclusion criteria. **Adopted:** atomic units play the role of distilled points; every proposal has a one-sentence criterion. (First half of the paper read.)
- **Clio (Anthropic, 2024):** embed a facet, k-means, LLM names clusters from samples, minimum cluster sizes. **Adopted:** minimum size and naming from sampled members. (First 100k characters read; k selection not covered there.)

## Phase 6 — Test generation + fix loop (built 2026-12-08; run 2026-12-09 on synthetic data: 6 tests, 1 flip)

### What was built, file by file
- **The three fixes** (parameters fixed in advance from docs-agent issues, not tuned on our tests):
  - **Fix A, version-aware ranking** (`app/rag/fixes.py: version_aware_rerank`): retrieve 20, subtract 0.10 from v1-legacy scores unless the question asks about v1, keep the top 5. 0.10 is the value tested in docs-agent #331.
  - **Fix B, attach lead-in code** (`attach_lead_in_code`): if a retrieved prose chunk ends with ":" and the next chunk on the page is code, add that code chunk right after it (query time, no re-index; docs-agent #342/#343).
  - **Fix C, contextual headers** (`chunk_page(context_headers=True)`, collection `docs_v1_ctx`): every chunk, code included, starts with "page title › heading" (docs-agent #295; a no-LLM version of Anthropic's Contextual Retrieval).
- **`app/rag/pipeline.py`**: `RagConfig` switches fixes on and off; `CONFIGS` has baseline, fix_a, fix_b, fix_c, fix_abc. **The default is the buggy baseline**, so human feedback is collected on the system being studied. `retrieve_for()` gives retrieval without the LLM.
- **`pipeline/testgen.py`**: for each question with problem units, the LLM writes one test from a fixed menu of deterministic checks (`must_retrieve_from`, `must_not_retrieve_from`, `answer_must_contain_code`, `answer_must_contain`, `answer_must_not_contain`, `must_not_refuse`). **`validity_problems()`** rejects tests that could never be fair: changed question, no checks, path prefixes not in the snapshot, the same prefix required and forbidden, or required strings that don't occur in the current docs. Resumable via a per-question cache.
- **`pipeline/run_tests.py`**: runs every test on every config with plain string checks (`app/textnorm.py` normalises Unicode first). Retrieval verdicts run for all configs; answers are generated only for baseline and fix_abc (budget). **Retrieval and full verdicts are kept separate**, so a config that skipped the answer step is never compared with one that ran it. `--retrieval-only` needs no LLM or key (used in CI).
- **`scripts/fix_diagnostic.py`**: measures each config on the known bugs with no LLM.

### How data flows
```
units (problem labels) ─group by question─> LLM test spec ─validity filter─> regression_tests/<source>/tests_v1.yaml
                                                                     └────> rejected_v1.yaml (with reasons)
tests × {baseline, fix_a, fix_b, fix_c, fix_abc}
   ─> retrieve_for() ─> retrieval checks (all configs)
   ─> generate_answer() (baseline, fix_abc only) ─> answer checks
   ─> data/processed/phase6_rows_<source>_v1.jsonl ─> results/run_<date>/phase6_<source>_report.json (flips)
```

### Results so far (development, not headline)
From `results/run_2026-12-08/fix_diagnostic.json` (run 2026-12-08; 44 version-neutral in-scope questions from `questions_v1.jsonl`, LLM-written; no feedback involved):

| | baseline | Fix A | Fix B | Fix C | A+B+C |
|---|---|---|---|---|---|
| v1 page is top-1 | 15/44 | 4/44 | 15/44 | 10/44 | 4/44 |
| a code chunk in the top 5 | 15/44 | 16/44 | 27/44 | 23/44 | 34/44 |

- Fix B's drop in orphan lead-ins (21/44 → 0/44) is true by construction; "code retrieved" is its fair measure.
- Why Fix C lowered v1 top-1 (`results/run_2026-12-08/fixc_investigation.json`): in all 6 v1→v2 changes, the old v1 chunk's score *fell* (0.03–0.12) once its off-topic title › heading was prepended. It's a topic-mismatch penalty, not a version signal, and only 3 of the 6 new top-1s actually answer the question (judged without a human check).

**Generated tests, before/after** (`results/run_2026-12-09/phase6_synthetic_report.json`, run 2026-12-09, SYNTHETIC, n = 6):
8 questions → 6 valid tests (2 rejected: they required strings that aren't in the docs). Baseline passes 1/6, A+B+C 2/6.
One test flipped (t_025: the baseline refused, A+B+C answered with the spec fields). No retrieval check flipped:
for two version questions the legacy pages still fill most of the top 5, because Fix A only adds a small penalty.
**Interview line:** "The loop works end to end, and it showed my version fix is too soft: a test caught it, not me."
With one answer per config and six tests, a single flip is an anecdote, not a rate.

**Retrieval experiment** (`results/run_2026-12-09/retrieval_experiment.json`, run 2026-12-09, same 44 questions, no LLM):

| | baseline | A+B+C (5 + attached code) | A+B+C capped at 5 | hybrid BM25 + dense | hybrid + reranker |
|---|---|---|---|---|---|
| v1 page is top-1 | 15/44 | 4/44 | 4/44 | 10/44 | 12/44 |
| a code chunk retrieved | 15/44 | 34/44 | 33/44 | 11/44 | 6/44 |

- Fair comparison: Fix B *adds* the code chunk after a lead-in, so uncapped A+B+C returns 253 chunks for 44 questions
  against 220 for the others. Capped at the same 5, it still finds code for 33/44, so the gain isn't just extra slots.

- The cross-encoder reranker (`ms-marco-MiniLM-L-6-v2`) had code among its candidates for 34/44 questions but scored
  code chunks lower (median −3.78 vs −1.57), so code nearly disappeared from the top 5. Likely reason (not tested):
  it was trained on web passages, where a fluent sentence looks more "relevant" than a code block.
- **Interview line:** "Off-the-shelf rerankers aren't neutral. On a docs corpus mine pushed code out of the context,
  the same missing-code failure I saw in Phase 1 (an invented compile command) and that the synthetic feedback describes.
  I measured chunk *kinds* before and after, at an equal chunk budget, and kept the targeted fix."
- Limitation: neither metric is relevance. Hybrid might retrieve more relevant prose; we have no relevance labels to say.

### Most important functions to read
1. `version_aware_rerank()` and `attach_lead_in_code()` in `app/rag/fixes.py`: two real RAG fixes in ~30 lines.
2. `validity_problems()` in `pipeline/testgen.py`: why an LLM may propose tests but code decides which are fair.
3. `run_one()` and `flips()` in `pipeline/run_tests.py`: deterministic checks and like-for-like before/after comparison.

### Interview questions, with model answers

**Q1. Why are your regression checks deterministic code instead of an LLM judge?**
- They must give the same verdict every run, cost nothing, and run in CI without an API key. An LLM judge varies between runs, has its own biases, and would need its own validation against humans.
- The trade-off is coverage: string and path checks can't judge "is this explanation good". So the tests target concrete, checkable symptoms that users reported (old pages retrieved, missing code, a wrong command, a false refusal).

**Q2. How do you know a fix really helped, and didn't just pass tests you designed for it?**
- The fix parameters were chosen from docs-agent issues *before* any test was generated, and not tuned afterwards.
- I measured on questions not used while designing the fixes (44 neutral questions, not the 20 dev questions).
- I report metrics that the fix can't satisfy by construction (code retrieved, not "orphan lead-ins" for Fix B), and I read changed cases by hand: Fix C's v1 drop turned out to be a side effect, and half its new top results weren't relevant.
- The final numbers should come from human feedback and a held-out question set.

**Q3. What does "a test flipped from fail to pass" really tell you?**
- That the specific symptom the user reported is gone *for that question*. It doesn't prove the answer is good overall, and a fix can also flip tests from pass to fail, so the report lists both directions per config.

### Practice task for later
Add a `must_retrieve_page` check (an exact page path, not a prefix) to the test menu: update `TestSpec`, `validity_problems()` (the page must exist) and `check_retrieval()`, with one test each.

### What I researched this phase, what we adopted, and why
- **Contextual Retrieval (Anthropic, 2024):** prepending chunk-specific context cut retrieval failures by 35% (embeddings) to 67% (with BM25 and reranking). **Adopted** a deterministic, no-LLM version as Fix C; the LLM version would cost ~1,400 calls on the free plan.
- **SPADE (Shankar et al., 2024; abstract only):** generated assertions need filtering to avoid false failures. **Adopted:** the validity filter that rejects tests built on paths or strings that don't exist.
- **Our own findings:** heading context made code findable (15/44 → 23/44), and its effect on v1 results is a topic-mismatch penalty, not a version effect (files above).

### Update 2026-12-11: soft vs hard version filter (Fix A-hard)
- **What was built:** `drop_v1_unless_asked()` in `app/rag/fixes.py` removes every v1-legacy chunk (from the same 20 candidates) unless the question asks about v1. It is a separate config, `fix_a_hard`, not a change to Fix A. `scripts/version_filter_experiment.py` compares baseline, Fix A and A-hard with no LLM on three sets: the 44 neutral questions, 8 "probe" questions whose answer exists only on legacy-path pages (`data/questions/v1_only_probe.jsonl`), and the regression tests' retrieval checks.
- **The rule was written before the run** (NOTES.md): A-hard becomes the default only if it wins on version mix *and* doesn't lose code, regression tests or probe answers.
- **Result** (`results/run_2026-12-11/version_filter_experiment_synthetic.json`): A-hard put a v1 page first on 1/44 (Fix A 4/44) and passed 6/6 regression retrieval checks (Fix A 4/6), but found 0/8 probe answers (Fix A 7/8) and retrieved code on 15/44 (Fix A 16/44). **Soft Fix A stays the default.**
- **What the review taught me:** criterion 4 was decided by construction (a hard filter can never find a legacy-only answer), so "fixed beforehand" didn't make the outcome uncertain; and 2 of the 8 probes are v2 content stored under the legacy path, which is a second argument against filtering by path.

**Interview Q. Why not just drop all old-version docs?**
- Because some answers only exist there, and here even some *current* content lives under the legacy path. A hard filter trades "old pages first" for "no answer at all". I measured that cost with a probe set written before the run: 0/8 answers found, against 7/8 with a soft penalty.
- The better fix is version metadata per page or section, or a fallback: allow v1 when no current chunk is good enough.

## Phase 7 — Productionise (built 2026-12-08; Docker tested 2026-12-11; CI pushed, result on GitHub not checked)

### What was built, file by file
- **Postgres** (`app/db/session.py`): `postgresql://` URLs are rewritten to the psycopg 3 driver (`psycopg[binary]`, approved by Rishita). Tests check the driver and that the schema compiles for Postgres; a live round-trip test runs only when `TEST_POSTGRES_URL` is set. Local development keeps SQLite.
- **`Dockerfile`, `.dockerignore`, `docker-compose.yml`**: Postgres 17, the API, the ask/feedback UI and the dashboard. The image installs CPU-only torch and builds both indexes. **Tested 2026-12-11**: build, `compose up`, an ask + feedback round trip on Postgres, and a fresh clone all worked. `.env`, human feedback, gold labels, drafts and `.claude/` are excluded from the image (the first version of `.dockerignore` had no rules for gold labels, human-derived outputs, drafts or `.claude/`, so `COPY . .` would have copied them once such files existed; added before the first build and confirmed by listing the image contents).
- **Dashboard** (`app/ui/dashboard.py` + `dashboard_data.py`): top problem themes, feedback per day, regression pass rate per config per run. It reads result files only; synthetic data appears only behind a warning banner.
- **`scripts/run_everything.py --source human|synthetic`**: runs every step in order (indexes, tests, diagnostic, Phase 3, 5, 6) and writes `main_table_<source>.md`.
- **CI** (`.github/workflows/ci.yml`): installs CPU torch, runs pytest, builds the indexes and runs the retrieval-only regression checks on every push, with no API key.
- **`scripts/check_before_push.sh`** (installed as a pre-push hook): blocks a push if `.env`, a database, human feedback, a nickname map or a key-like string is tracked.

### How data flows
```
push ─> pre-push hook (no secrets / private data) ─> GitHub ─> CI: pytest + retrieval-only regression checks
docker compose up ─> db (Postgres) <─ api <─ ui ;  dashboard ─> result files
run_everything.py ─> every phase in order ─> results/run_<date>/main_table_<source>.md
```

### Most important functions to read
1. `normalize_postgres_url()` in `app/db/session.py`: a one-line fix for a real SQLAlchemy driver gotcha.
2. `main_table()` in `scripts/run_everything.py`: how the headline table is built only from report files, never typed by hand.

### Interview questions, with model answers

**Q1. What runs in CI for an LLM application, when calls cost money and vary between runs?**
- Everything deterministic: unit tests with fakes, plus regression checks that need no LLM (here, retrieval checks). Husain calls these Level-1 evals and runs them on every change.
- LLM-dependent evaluations run separately, on a schedule or on demand, with saved outputs, because they cost money, need a key and aren't exactly repeatable. The pass rate is tracked over time rather than required to be 100%.

**Q2. How do you make sure secrets and private data never reach a public repo?**
- Keys live only in `.env`, which is gitignored and excluded from the Docker image; the key is passed at runtime.
- A pre-push hook scans tracked files and the current tree for `.env`, databases, human feedback, nickname maps and key-like strings, and blocks the push.
- Before the first push I also scanned the full history, because a file deleted later is still in old commits.

### Update 2026-12-11: endpoints, consent and push checks
- **`GET /themes` and `GET /tests/report`** (`app/api/main.py`): read the Phase 3 units file and the latest Phase 6 report, like the dashboard; 404 until a source has output, and synthetic responses carry the "SYNTHETIC — not a headline result" status.
- **Consent per feedback row** (`feedback.consent`): the API returns 422 without it, the UI shows the consent section of `RATER_INSTRUCTIONS.md` with a tick box that clears when the nickname changes or "Next rater" is pressed (raters share one laptop), `load_human()` analyses only consented rows, and `/stats` counts only them. An existing DB gets the column via a one-off `ALTER TABLE` (old rows = no consent).
- **Committable copy** (`scripts/anonymise_feedback.py --share`): consented + pseudonymised + no unchecked personal detail (including a known nickname inside the text). A hand check is stored as id + hash of the item's text, so it lapses if the id is reused or the text changes.
- **Pre-push hook** now checks **every committed version** of the shared folder, not the file on disk (independent review 3 showed that a bad version in history, or a tracked file deleted on disk, used to pass), blocks unexpected files there, and refuses if the private rater map is missing.

**Interview Q. Why check history in a pre-push hook, not just the current file?**
- A push sends commits, not the working tree. If an earlier commit holds a bad version and a later one fixes it, the bad version is still published. So the hook walks every commit that touched the folder, the same way the key scan walks all history.

### Practice task for later
Run `docker compose up --build`, then start a second throwaway `postgres:17` container on port 55432 and run `TEST_POSTGRES_URL=postgresql://t:t@127.0.0.1:55432/t pytest tests/test_postgres.py` (never against the compose database: the live test drops tables). Then try `docker compose exec api python -m pytest tests/test_postgres.py` and explain why the two live tests are skipped there.

### What I researched this phase, what we adopted, and why
- **"Your AI Product Needs Evals" (Husain, 2024):** Level-1 assertion tests are cheap enough to run on every change, are built from observed failures, and the pass rate is a product decision. **Adopted:** CI runs the retrieval-only regression checks on every push, and the dashboard tracks pass rate per config instead of gating on 100%.

### Update 2026-12-11: Docker, CI and reproducing results without Groq
- **Docker, tested:** `docker compose build` and `up` work (both indexes are built inside the image), the four services answer, an ask + feedback round trip stores a consented row in Postgres, and a fresh clone of GitHub's `main` comes up. Listing the image contents is what showed `.dockerignore` had no rules for gold labels, drafts or `.claude/`.
- **CI, checked through the GitHub API** (using the credential git already holds, never printed): every finished run on `main` is green; the run with the Postgres service shows 227 passed, 1 skipped (locally, without Postgres, 225 passed, 3 skipped: the two live Postgres tests ran in CI).
- **`run_everything.py --source synthetic --no-llm`:** rebuilds every saved development result from files in the repo with no Groq call. Phase 3 only rewrites its report from saved units (`--report-only`); Phase 6 reads saved rows (`run_tests --cached-only`, which fails instead of calling the LLM). It prints which steps it skipped and why (discovery naming, test generation).

**Interview Q. How do you make an LLM pipeline's results reproducible when the API call itself isn't?**
- Save every LLM output (units, proposals, generated tests, answers) as data and make the later steps read it, so numbers are recomputed from saved outputs, not from new calls. Give each step a mode that refuses to call the model (`--report-only`, `--cached-only`) so reproduction can't silently spend money or change a number.

## Phase 8 — Held-out + write-up (preparation done 2026-12-11; NOT run: needs human data)

### What was built, file by file
- **`scripts/fill_readme_tables.py`**: builds the README's headline table from the newest human result files (held-out evaluation, Phase 3/5/6 reports, the held-out access log), between two markers. Anything missing is "pending human run"; any input that isn't human data makes it refuse. Every row names its file and run date.
- **`scripts/finalize.py`**: the whole human run as stages (`prepare`, `dev`, `heldout`, `discover`, `tests`), each a tested list of commands. It stops where only the author can act (labelling, accept/reject), refuses stages whose inputs aren't ready (no gold labels, undecided proposals), and deletes synthetic data only with an explicit `--purge`.
- **README**: question, architecture, how to run, the headline table (placeholders), development and synthetic results, limitations, relation to docs-agent. `FINAL_STATUS.md` lists what is done and what waits.

### How data flows
```
human feedback -> finalize prepare (export, anonymise, share copy, Phase 3, split) -> [you label] -> finalize dev
 -> [freeze prompts] -> finalize heldout (evaluate once, logged) -> fill_readme_tables -> README
 -> finalize discover -> [you decide] -> finalize tests -> fill_readme_tables -> README
```

### Most important functions to read
1. `build()` in `scripts/fill_readme_tables.py`: how every table cell comes from a file, and why synthetic input is refused.
2. `plan()` and `preflight()` in `scripts/finalize.py`: the order of the run and the conditions that stop it.

### Interview questions, with model answers

**Q1. Why generate the results table by script instead of writing the numbers into the README?**
- A typed number can drift from the file it came from, or be a development number copied into a headline table. The script reads the final files, shows the source and date beside each value, and the test checks that a filled row points at an existing file.

**Q2. How do you keep the held-out set honest in a project this small?**
- The split is frozen by question before labelling, the majority-class baseline is chosen on dev, held-out is evaluated once with `--final`, and every look is appended to an access log that the README reports. If anything changes after looking, the README says so.

### Practice task for later
Add a row to the headline table for the per-label recall of `retrieval.outdated_version` (the hypothesis from the synthetic discovery run), including the test that checks it against a hand-computed value.

### What I researched this phase, what we adopted, and why
- **docs-agent's own source (commit 4a04560):** read its chunker and embedding code; **adopted** as evidence that its chunk structure matches our baseline (0/243 code chunks with a heading path, 191/205 lead-ins followed by a separate code chunk) and **did not adopt** any claim about its ranking, which needs Milvus and an embeddings service we haven't run.
