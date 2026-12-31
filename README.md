# Retrievix - Agentic Hybrid Search Router

Documentation search for developers that handles **both** `ERR_0x884A` (exact identifiers) **and**
"how to stop billing" (concepts), then goes further: it splits multi-part questions, checks its own
results, rewrites failed queries, and falls back to external tools. It ships with a web UI that shows
*how* it found each answer.

![Live routing: typing an error code shifts the balance toward exact matching](docs/img/home.png)

```
question ─► decompose ─┬─► research(sub-query 1) ─┐
                       ├─► research(sub-query 2) ─┼─► synthesize ─► answer + citations
                       └─► research(sub-query N) ─┘
research =  retrieve ─► grade ─┬─ relevant ───────────────────────► finish
              ▲                ├─ not relevant, retries left ─► rewrite ─┐
              └────────────────┘                                          │
                               └─ retries exhausted ─► tools (code / issues) ─► finish
                                   (nothing at all? the closest matches are kept, flagged "unconfirmed")

retrieve = router ─► dense (Qdrant "dense") ─┐
                 └─► learned sparse ("sparse") ─┴─► weighted RRF
```

## Quickstart (no GPU, no downloads, no API key)

```bash
pip install -e ".[dev]"
ENCODER_BACKEND=hash QDRANT_URL=:memory: make serve      # then open http://localhost:8000
make test                                                # Python + UI unit tests, fully offline
```

Windows PowerShell:

```powershell
python -m venv .venv; .venv\Scripts\python.exe -m pip install -e ".[dev]"
$env:ENCODER_BACKEND = "hash"; $env:QDRANT_URL = ":memory:"
.venv\Scripts\python.exe -m uvicorn ahsr.api.main:app --port 8000
```

`ENCODER_BACKEND=hash` uses offline stand-in encoders so the whole pipeline runs anywhere. They are for
CI and demos, **not** for judging retrieval quality; the UI says so (banner + Evaluate page) while active.

## The interface

The UI is served by the API at `/` (no build step, no CDN: plain ES modules, self-hosted fonts, strict CSP).

| | |
|---|---|
| **Live routing.** The bar under the search box shows how the router weighs *Meaning* (dense, cobalt) against *Exact* match (sparse, amber) as you type. The same two colours mark each result's per-engine rank and highlight exact matches. | ![Ask](docs/img/ask.png) |
| **Ask** streams the agent's work (split, search, check, rewrite, fall back) and renders the answer with clickable `[n]` citations and a sources rail. **Search** returns ranked passages; **Side by side** shows Meaning-only, Exact-only and Fused so you can see why fusion helps. | ![Compare](docs/img/compare.png) |
| **Library**: upload PDF, Word, text, CSV and Markdown files (drag & drop) with live progress, or write and edit Markdown in place. The reader shows how a document is split into passages. | ![Library](docs/img/library.png) |
| **Evaluate** runs the labelled queries through every method, with a per-query breakdown of where each one misses. | ![Evaluate](docs/img/evaluate.png) |

Keyboard: `/` focuses search · `Enter` runs · `Shift+Enter` new line · `Ctrl/Cmd+Enter` runs in the other mode.
Light and dark themes follow the system and can be toggled. The UI is responsive down to phone width.

## Real models

Runs on a CPU-only laptop with 8 GB of RAM. No Docker or Qdrant server is needed: the index is kept in `./qdrant_data`.

```bash
pip install -e ".[dev,ml]"
cp .env.example .env            # add GROQ_API_KEY and/or GEMINI_API_KEY for written answers (both have free tiers)
uvicorn ahsr.api.main:app --port 8000
```

The first start downloads about 175 MB of model weights into `models/hf-cache`.

`.env` is loaded automatically (real environment variables take precedence).

| Component | Default | Notes |
|---|---|---|
| Dense | `BAAI/bge-small-en-v1.5` (33M parameters, MIT) | CLS pooling, query prefix; swap for your fine-tuned checkpoint |
| Learned sparse | `rasyosef/splade-mini` (11M parameters, MIT) | `log(1+ReLU(logits))` max-pooled over tokens; includes expansion. `rasyosef/splade-small` is a larger drop-in |
| Router | heuristic (regex features) | set `ROUTER_MODEL` to blend in a classifier you trained |
| Answers | Groq, then Gemini | used when their keys are set; otherwise passages are quoted directly (the UI labels them "Quoted from sources") |

All settings, with defaults and comments, are in [`.env.example`](.env.example). Models load on first use, run in
small batches and use at most four CPU threads (`ENCODE_BATCH_SIZE`, `TORCH_THREADS`).

Measured on an Intel laptop (8 logical CPUs, 7.7 GB RAM, under 1 GB free, 2026-12-31):

| | Load | Passages/s | One query |
|---|---|---|---|
| `BAAI/bge-small-en-v1.5` | 16 s cold, 1.5 s warm | 12 | 31 ms |
| `rasyosef/splade-mini` | 64 s cold (includes starting PyTorch), 0.3 s warm | 16 | 29 ms |
| `rasyosef/splade-small` | 17 s cold | 9 | 54 ms |

The whole server with both default models and the router peaked at about 1 GB and started in about 30 s.

## Free answers: Groq and Gemini

Each model in `GROQ_MODELS` and then `GEMINI_MODELS` is tried in turn. One that is rate-limited, down or rejects its key
is rested for as long as the provider asks, and the next one takes over. If none can answer, passages are quoted instead,
so a question never fails because a quota ran out. The answer always says who wrote it.

- A question costs **two calls**: one to split it, one to write the answer. Questions of up to three words cost one.
- Groq's free limits (100 requests a day per model when checked on 2026-12-31) are counted **per model and per
  organization**, so the two default models add up. Extra accounts are not supported on purpose: Groq's Services
  Agreement bars use "intended to avoid incurring Fees".
- Questions and matching passages leave your machine when a key is set. Google may use free-tier content to improve its
  products, so leave `GEMINI_API_KEY` empty for confidential documents.

## Indexing

Indexing is **incremental and zero-downtime**. Chunk ids derive from content, so only new or changed
passages are embedded, removed ones are deleted *after* new ones are upserted, and search keeps working
throughout. The index syncs with `DOCS_DIR` at start-up (`AUTO_INGEST=1`), on every upload/edit/delete in the
UI, and via `make ingest` (`python -m ahsr.ingestion.ingest --full` rebuilds). Swapping the dense model (different vector size) is detected and
triggers a rebuild automatically instead of failing at upsert time.

Files in `DOCS_DIR` are the single source of truth, including uploads, so a re-index can always rebuild them. A file that
can't be read is reported and skipped, and its last good passages stay searchable.

| Format | How it is split |
|---|---|
| Markdown | by heading; code blocks are never split |
| PDF | by page, so results and citations show the page number. Scanned PDFs need OCR, which is not included |
| Word (.docx) | by heading; tables become rows of text |
| CSV | up to 20 rows per passage, labelled with their row numbers and column names |
| Text | by paragraph |

## API

Interactive docs at `/docs`. Errors always look like `{"error": {"code", "message", "request_id"}}`.

| Endpoint | Purpose |
|---|---|
| `POST /search` `{query, top_k, mode}` | retrieval only; `mode` = `hybrid` (router-weighted RRF), `hybrid_flat`, `hybrid_server` (Qdrant-side RRF), `dense`, `sparse`. Returns the route decision, per-engine ranks, relative scores |
| `POST /route` `{query}` | just the router's decision (cheap; powers the live balance bar) |
| `POST /ask` `{question}` | full agent: answer, citations (with passage text), sub-queries, per-step records, trace |
| `POST /ask/stream` | same, as server-sent events: `start`, `decompose`, `research` (one per sub-question), `synthesize`, `done`, or `error` |
| `GET /suggestions` | example queries derived from your indexed corpus |
| `GET /documents` · `GET\|PUT\|DELETE /documents/{path}` | list, read (with passage split), create/replace, delete; PUT/DELETE re-index that document |
| `POST /uploads?name=report.pdf&replace=false` | add a file; the request body is the file itself (`curl --data-binary @report.pdf`). Returns a job, or `duplicate: true` if the library already has the same content |
| `GET /uploads/{id}` | progress of an upload: `queued`, `processing`, `indexed` or `failed` with a reason |
| `POST /ingest?full=false` | sync the index with `DOCS_DIR`; returns added/removed/unchanged counts |
| `POST /eval` `{k}` | run the labelled queries; aggregates plus a per-query breakdown |
| `GET /health` | status, counts, encoder/LLM mode, whether a key is required (503 if the vector store is down) |

## Security and operations

- **Auth:** set `API_KEY` to require `X-API-Key` on everything except `/health` and the static UI (the UI prompts for the key and keeps it in `sessionStorage` only). Keys are compared in constant time.
- **Rate limiting:** per-client token bucket (`RATE_LIMIT_PER_MIN`, default 120; agent calls cost 5, re-index/eval 20). Responses carry `Retry-After`. In-memory, so for multiple replicas use a shared limiter at your gateway. Set `TRUST_PROXY=1` only behind a proxy you control.
- **Input limits:** query length (`MAX_QUERY_CHARS`), document size and count, and upload size (`MAX_UPLOAD_BYTES`, enforced while bytes arrive). Paths are validated (relative, supported types only, no traversal or symlink escape), file contents must match their extension, oversized Word archives are refused before parsing, and writes are atomic.
- **Read-only mode:** `READ_ONLY=1` disables every mutation.
- **Browser hardening:** strict Content-Security-Policy (no inline script/style, no `eval`), `nosniff`, `X-Frame-Options: DENY`. Untrusted text (documents, model output) is rendered through a small safe Markdown renderer that never uses `innerHTML` and only allows `http(s)`, `mailto`, relative and `#` links.
- **Prompt injection:** the synthesis prompt treats retrieved passages as untrusted data.
- **Resilience:** the API waits for Qdrant at start-up; language-model calls share one bounded timeout and fall back to offline answers; a failing tool is isolated; `/ask/stream` always ends with `done` or `error`; the container runs as a non-root user.
- **Logging:** one access-log line per request with a request id (`X-Request-Id` is echoed back; send your own to correlate).

## Improving the models (the part that makes this yours)

```bash
make data            # synthesize (query, passage) pairs + router labels from data/docs
                     #   add --llm to have Groq/Gemini write paraphrased queries (one call per passage)
make train-router    # BERT-tiny: identifier vs conceptual. About 40 s on a laptop CPU
make train-dense     # contrastive fine-tune, in-batch negatives (+ optional hard negatives)
make train-sparse    # SPLADE fine-tune: contrastive + FLOPS sparsity regulariser
# then point DENSE_MODEL / SPARSE_MODEL / ROUTER_MODEL at models/* and re-run: python -m ahsr.ingestion.ingest --full && make eval
```

## Evaluate

`make train-router` finishes by comparing the new router with the built-in rules on 60 hand-written queries it never saw
(`data/eval/router.jsonl`). Here it got 60 right against 53 for the rules. Those queries and the training templates share an
author, so treat that as encouraging rather than proof, and add your own queries. Trained weights are not in the repository.

`make eval` prints a dense / sparse / flat-hybrid / router-hybrid table (Recall@k, MRR by query type); the
**Evaluate** page shows the same with a per-query drill-down. CI fails if router-hybrid MRR drops below a
threshold. Replace `data/docs` and `data/eval/queries.jsonl` with your real corpus and 100-200 labelled
queries before trusting any number.

## Deploy

- **Local/demo:** `make up` (Qdrant + API via Docker Compose; HF weights cached in a volume; documents bind-mounted from `./data`). Qdrant is published on localhost only.
- **Cloud:** Qdrant Cloud (free tier) + the Docker image on Cloud Run / Fly.io / Railway; set `QDRANT_URL`, `QDRANT_API_KEY`, `GROQ_API_KEY` and/or `GEMINI_API_KEY`, and **`API_KEY`** (the UI can edit your documents). Use a CUDA torch build for GPU hosts. Mount persistent storage at `/app/data` if users will upload documents, or set `READ_ONLY=1`.
- **Next for production:** shared (Redis) query-embedding cache and rate limiter, LangGraph checkpointer, Langfuse/LangSmith tracing, token-level answer streaming, multi-turn follow-ups.

## Testing

```bash
make test                 # Python + UI unit tests, offline
make lint                 # Pyflakes + JavaScript syntax checks
python scripts/smoke.py   # Start the real API locally and exercise HTTP + SSE paths
```

CI installs the package and runs the smoke check on Python 3.10 and 3.12. The smoke check uses hash encoders and in-memory Qdrant; it does not download models or require an API key.

## Status

| Verified locally (2026-12-31, Windows 11, Python 3.12) | Not verified |
|---|---|
| Offline test suite, HTTP smoke test, and a browser run covering uploads, duplicates, replacement, failures, search, answers and phone width | Docker image and Compose (the Docker daemon was not running) |
| Real `bge-small` and `splade-mini` / `splade-small` inference on CPU, on-disk Qdrant across a restart, parallel questions | Live Groq and Gemini answers (no keys were available). Error handling is tested against stubbed responses |
| Router training end to end; dense and sparse training for three steps, with the checkpoints loading in the app | Retrieval quality on a real corpus, and full dense/sparse fine-tuning |

With the real models the bundled 18 queries score MRR 0.97 (routed hybrid). Five short documents are far too few to
separate the methods, so use your own corpus before drawing conclusions.

The bundled hash encoder evaluation is a small synthetic regression fixture, not evidence of retrieval quality on a real corpus. Downloaded and trained weights under the root `models/` folder are ignored by Git; the source package `src/ahsr/models/` is not.

## Layout

```
src/ahsr/
  models/      runtime.py dense.py sparse.py hashing.py cached.py   encoders (PyTorch/HF + offline stand-ins, query cache)
  router/      heuristic.py classifier.py                 query router
  ingestion/   chunker.py extract.py library.py uploads.py ingest.py   file formats, document store, uploads, indexing
  retrieval/   store.py hybrid.py                         Qdrant wrapper, weighted RRF
  agent/       graph.py llm.py providers.py               LangGraph workflow, Groq/Gemini chain, offline answers
  tools/       external.py                                code search, GitHub issues
  service.py   suggest.py                                 framework-free application layer (what the API calls)
  api/         main.py                                    FastAPI: auth, limits, errors, SSE, static UI
  web/                                                    the UI: index.html, css/, js/ (ES modules), fonts/
  eval/        evaluate.py                                ablation + CI gate
  training/    synth_data.py train_*.py                   data synthesis and fine-tuning
tests/         pytest suite; tests/web/ = node:test for Markdown parser, highlighter, term matcher
```

Fonts: Bitter and DM Sans (SIL OFL, licences in `src/ahsr/web/fonts/`), DejaVu Sans Mono (Bitstream Vera licence).
