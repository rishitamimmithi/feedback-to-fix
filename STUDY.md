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
