<div align="center">

<img src="src/ahsr/web/favicon.svg" width="88" alt="Retrievix logo">

# Retrievix

**Documentation search that understands both exact codes and plain questions, and shows how it found each answer.**

[![CI](https://github.com/nooruddin011/Retrievix/actions/workflows/ci.yml/badge.svg)](https://github.com/nooruddin011/Retrievix/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-2ea44f)](LICENSE)
[![Version 0.7.0](https://img.shields.io/badge/version-0.7.0-0E7490)](CHANGELOG.md)

[Features](#features) ·
[Installation](#installation) ·
[Usage](#usage) ·
[How it works](#how-it-works) ·
[Configuration](#configuration) ·
[API](#api) ·
[Development](#development)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/home-dark.png">
  <img src="docs/img/home.png" width="860" alt="Retrievix Home: a picture of the indexed passages, key figures, next steps and recent chats">
</picture>

</div>

## Overview

Keyword search finds `ERR_0x884A` but misses "how to stop billing". Semantic search does the opposite. Retrievix runs
both, weighs them for each query and merges the results. An agent then splits multi-part questions, checks what it
found, retries weak searches and writes an answer with citations.

It runs on an ordinary CPU-only laptop with 8 GB of RAM. Written answers use the free tiers of Groq and Gemini. Without
an API key, Retrievix quotes the matching passages instead.

## Features

| Feature | What it does |
|---|---|
| **Hybrid search** | Combines dense (meaning) and learned sparse (exact term) retrieval, with weights chosen per query |
| **Chat with follow-ups** | Conversations are saved and searchable from any screen; "how do I fix it?" keeps the topic. Limit a chat to chosen documents, pin it, or download it |
| **Cited answers** | Every answer links to its sources. One click opens the PDF page with the passage marked |
| **Agent workflow** | Splits complex questions, grades results, rewrites failed queries, and can fall back to code or GitHub issue search |
| **Document library** | Upload PDF, Word, CSV, text and Markdown files, or add a web page by its address |
| **Collections** | Group documents, then ask or search just one group |
| **Free answer models** | Tries Groq, then Gemini, then quotes your documents, so a used-up quota never blocks a question |
| **Saved answers** | A repeated question reuses its answer until your documents change, so it costs no quota |
| **Knowledge map** | Plots every passage by meaning and shows where a question lands |
| **Insights** | Shows usage, answer ratings, and the questions your documents could not answer |
| **Liquid glass interface** | Beige and matte black themes, six accent colours, light that follows the cursor, phone layout, and a command palette |
| **Transparent results** | A live balance bar and a side-by-side view show what each search engine contributed |
| **Built-in evaluation** | Measures each retrieval method on sample questions, or on your own questions saved from Chat |
| **Trainable** | Includes scripts to fine-tune the router and both retrieval models |

## Built with

<div align="center">

**Backend**<br>
![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-E92063?style=for-the-badge&logo=pydantic&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?style=for-the-badge&logo=langgraph&logoColor=white)

**Search and AI**<br>
![Qdrant](https://img.shields.io/badge/Qdrant-DC244C?style=for-the-badge&logo=qdrant&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?style=for-the-badge&logo=pytorch&logoColor=white)
![Hugging Face](https://img.shields.io/badge/Hugging_Face-FFD21E?style=for-the-badge&logo=huggingface&logoColor=black)
![Groq](https://img.shields.io/badge/Groq-F55036?style=for-the-badge)
![Google Gemini](https://img.shields.io/badge/Google_Gemini-8E75B2?style=for-the-badge&logo=googlegemini&logoColor=white)

**Frontend**<br>
![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?style=for-the-badge&logo=javascript&logoColor=black)
![HTML5](https://img.shields.io/badge/HTML5-E34F26?style=for-the-badge&logo=html5&logoColor=white)
![CSS](https://img.shields.io/badge/CSS-663399?style=for-the-badge&logo=css&logoColor=white)

**Tooling**<br>
![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![Pytest](https://img.shields.io/badge/Pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-2088FF?style=for-the-badge&logo=githubactions&logoColor=white)

</div>

## Installation

**You need** Python 3.10 or newer and Git. A GPU, Docker and a separate Qdrant server are not required.

### 1. Get the code

```bash
git clone https://github.com/nooruddin011/Retrievix.git
cd Retrievix
```

### 2. Install and configure

**Windows (PowerShell)**

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev,ml]"
Copy-Item .env.example .env
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,ml]"
cp .env.example .env
```

### 3. Add a free API key (optional)

Put one or both keys in `.env` to get written answers:

| Provider | Setting | Get a key |
|---|---|---|
| Groq (tried first) | `GROQ_API_KEY` | [console.groq.com/keys](https://console.groq.com/keys) |
| Google Gemini (backup) | `GEMINI_API_KEY` | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) |

> [!IMPORTANT]
> With a key set, your questions and the matching passages are sent to that provider. Google may use free-tier content
> to improve its products, so leave `GEMINI_API_KEY` empty for confidential documents.

### 4. Start the app

**Windows (PowerShell)**

```powershell
.venv\Scripts\python.exe -m uvicorn ahsr.api.main:app --port 8000
```

**macOS / Linux**

```bash
uvicorn ahsr.api.main:app --port 8000
```

Open **http://localhost:8000**. The first start downloads about 175 MB of model weights; after that, search works offline. The search index is kept in
`./qdrant_data`.

<details>
<summary><b>Quick demo without downloading models</b></summary>

<br>

Install with `".[dev]"` instead of `".[dev,ml]"`, skip the `.env` file, and use the offline stand-in encoders:

```powershell
# Windows (PowerShell)
$env:ENCODER_BACKEND = "hash"; $env:QDRANT_URL = ":memory:"
.venv\Scripts\python.exe -m uvicorn ahsr.api.main:app --port 8000
```

```bash
# macOS / Linux
ENCODER_BACKEND=hash QDRANT_URL=:memory: uvicorn ahsr.api.main:app --port 8000
```

This mode is for demos and tests. It does not reflect real search quality, and the UI says so while it is active.

</details>

<details>
<summary><b>Docker Compose</b></summary>

<br>

```bash
docker compose up --build -d
```

This builds and starts the app and a Qdrant server; then open **http://localhost:8000**. The first build takes several
minutes. Afterwards, no terminal is needed: in Docker Desktop, open **Containers** and use the start and stop buttons
next to **retrievix-app**.

If another project already uses port 8000, set `RETRIEVIX_PORT` in `.env`.

Documents stay in `./data`, model weights in `./models`, and the index and chats in Docker volumes, so they survive restarts. Run
the build command again after changing the code. The app is reachable only from your own computer by default.

</details>

<details>
<summary><b>Read-only demo to share</b></summary>

<br>

```bash
docker compose -f docker-compose.demo.yml up --build -d
```

This runs one container at **http://localhost:8010** with the sample documents and no way to change them. To put it online,
deploy the [`Dockerfile`](Dockerfile) on a host that offers about 1 GB of memory or more (2 GB is safer), using the environment values from
[`docker-compose.demo.yml`](docker-compose.demo.yml).

</details>

## Usage

1. **Add documents.** Open **Library** and drop in your files, or use **Add link** for a public web page. Group them with
   **Add to collection**.
2. **Ask in Chat.** You get a cited answer and can follow up. **Show in document** opens the exact place. Use
   **All documents** under the box to ask only some files or one collection.
3. **Search.** List the matching passages, or open **Side by side** to compare meaning-only, exact-only and combined results.
4. **Explore.** **Knowledge map** shows how your documents relate. **Insights** lists what is missing from them.
5. **Measure.** Rate answers and keep their questions, then run **Evaluate** with **My questions**.

<p align="center"><img src="docs/img/source.png" width="720" alt="A citation opened on its PDF page, with the cited passage marked"><br><sub>Show in document: the cited passage, marked on its page</sub></p>

| Chat, beige | Chat, matte black |
|:---:|:---:|
| ![A two-part question answered with numbered citations](docs/img/chat.png) | ![The same answer in the matte black theme](docs/img/chat-dark.png) |
| **Knowledge map** | **Insights** |
| ![Map of passages with a question placed among them](docs/img/map.png) | ![Usage figures, a daily chart and most used documents](docs/img/insights.png) |
| **Side-by-side search** | **Document library** |
| ![Meaning, exact and fused results next to each other](docs/img/compare.png) | ![Library page with two collections and a PDF split into passages](docs/img/library.png) |
| **Evaluation** | **Settings** |
| ![Evaluation page comparing retrieval methods on sample questions](docs/img/evaluate.png) | ![Theme, accent colour, glass and movement settings](docs/img/settings.png) |

**Shortcuts:** <kbd>Ctrl</kbd>/<kbd>Cmd</kbd>+<kbd>K</kbd> opens the command palette, <kbd>/</kbd> focuses the question box,
<kbd>Enter</kbd> sends and <kbd>Shift</kbd>+<kbd>Enter</kbd> adds a line. Change colours, movement, text size and answer length in
**Settings**.

### Supported files

| Format | How it is split |
|---|---|
| Markdown | By heading; code blocks stay whole |
| PDF | By page. Scanned PDFs need OCR, which is not included |
| Word (`.docx`) | By heading; tables become rows of text |
| CSV | Up to 20 rows per passage, labelled with row numbers and column names |
| Text | By paragraph |

Web pages are saved as Markdown. Pages that need a login or are drawn by JavaScript can't be read; save them as PDF
instead. Uploads are limited to 20 MB each by default.

Your files stay in `data/docs`, where collections are ordinary folders. Git ignores everything there except the samples.

## How it works

```mermaid
flowchart LR
    Q([Question]) --> S[Split into<br>sub-questions]
    S --> R[Router<br>sets weights]
    R --> D[Dense search<br>meaning]
    R --> X[Sparse search<br>exact terms]
    D --> F[Weighted<br>rank fusion]
    X --> F
    F --> G{Relevant?}
    G -- yes --> W[Write answer]
    G -- "no, retry" --> P[Rewrite query]
    P --> R
    G -- "retries used up" --> T[Code and<br>issue search]
    T --> W
    W --> A([Answer with<br>citations])
```

| Component | Default | Notes |
|---|---|---|
| Dense model | [`BAAI/bge-small-en-v1.5`](https://huggingface.co/BAAI/bge-small-en-v1.5) | 33M parameters, MIT |
| Sparse model | [`rasyosef/splade-mini`](https://huggingface.co/rasyosef/splade-mini) | 11M parameters, MIT; `rasyosef/splade-small` is a larger option |
| Router | Built-in rules | Set `ROUTER_MODEL` to add a classifier you trained |
| Vector store | Qdrant, on disk | Can also use a Qdrant server or Qdrant Cloud |
| Answers | Groq, then Gemini | Passages are quoted when neither is available |

**Indexing** is incremental: only new or changed passages are embedded, and search keeps working meanwhile. Files in
`DOCS_DIR` are the single source of truth. Changing a retrieval model rebuilds the index automatically.

**Free quotas:** a question usually takes two model calls, one to split it and one to write the answer. Groq's free tier
allowed 100 requests a day per model when checked on 2026-12-31. A model that hits its limit is rested and the next one
takes over. Only one key per provider is supported, because Groq's
[Services Agreement](https://console.groq.com/docs/legal/services-agreement) bars use intended to avoid fees.

### Performance

Measured on an Intel laptop with 8 logical CPUs, 7.7 GB of RAM and no GPU:

| Model | Passages per second | One query |
|---|---|---|
| `bge-small-en-v1.5` | 12 | 31 ms |
| `splade-mini` | 16 | 29 ms |
| `splade-small` | 9 | 54 ms |

With both default models and a trained router, the app peaked at about 1 GB of memory and started in about 30 seconds.

## Configuration

Settings are read from `.env`; real environment variables take precedence. The most useful ones:

| Setting | Default | Purpose |
|---|---|---|
| `GROQ_API_KEY`, `GEMINI_API_KEY` | empty | Turn on written answers |
| `QDRANT_URL` | `path:./qdrant_data` | On-disk index, `:memory:`, or a server URL |
| `DOCS_DIR` | `data/docs` | Folder that holds your documents |
| `DENSE_MODEL`, `SPARSE_MODEL`, `ROUTER_MODEL` | see above | Swap in other or fine-tuned models |
| `ANSWER_CACHE_SIZE`, `ANSWER_CACHE_TTL_S` | `200`, one day | How many written answers to keep in memory, and for how long |
| `HISTORY_PATH`, `MAX_CONVERSATIONS` | `data/history.db`, `500` | Where chats are saved (empty turns saving off), and how many to keep per browser |
| `ENCODE_BATCH_SIZE`, `TORCH_THREADS` | `4`, automatic | Lower them to use less memory and CPU |
| `API_KEY` | empty | Require a key to use the app |
| `READ_ONLY` | `0` | `1` disables uploads, edits, deletes and re-indexing |

Defaults shown are those in [`.env.example`](.env.example), which lists and explains every setting.

## API

Interactive documentation is at **http://localhost:8000/docs** while the app is running.

```bash
curl -X POST http://localhost:8000/search \
  -H "Content-Type: application/json" \
  -d '{"query": "ERR_0x884A", "top_k": 3}'
```

<details>
<summary><b>All endpoints</b></summary>

<br>

| Endpoint | Purpose |
|---|---|
| `POST /ask` | Full agent: answer, citations, sub-questions and trace. `sources` limits it to some documents (`"Physics/"` means a whole collection), `length` is `short`, `normal` or `detailed`, and `"fresh": true` skips a saved answer |
| `POST /ask/stream` | The same, as server-sent events. Add `"conversation_id": "new"`, or an existing id, to save the exchange and follow up |
| `GET`, `DELETE /conversations` | List or delete all of your chats |
| `GET`, `PATCH`, `DELETE /conversations/{id}` | Open, rename, pin or delete one chat |
| `POST /turns/{id}/rating` | Rate an answer: `1`, `0` or `-1` |
| `GET /insights?days=30` | Usage, ratings and unanswered questions |
| `GET /map`, `POST /map/locate` | Passage positions, and where a query lands among them |
| `POST /search` | Retrieval only. `mode`: `hybrid`, `hybrid_flat`, `hybrid_server`, `dense` or `sparse`. `sources` limits it to some documents |
| `POST /route` | The router's decision for a query |
| `GET /suggestions` | Example queries drawn from your documents |
| `GET /documents` | List documents |
| `GET`, `PUT`, `DELETE /documents/{path}` | Read, write or delete one document |
| `POST /documents/move` | Move a document to a collection: `path`, `collection` |
| `GET /source?path=…&passage=…` | Where a citation came from: the PDF page as an image with the passage's position, or the passages around it |
| `POST /uploads?name=report.pdf&collection=Physics&replace=false` | Add a file; the request body is the file itself |
| `POST /links` | Add a public web page: `url`, `collection` |
| `GET /uploads/{id}` | Upload progress: `queued`, `processing`, `indexed` or `failed` |
| `POST /ingest?full=false` | Sync the index with `DOCS_DIR` |
| `GET`, `POST /tests`, `DELETE /tests/{id}` | Your own test questions and the documents that answer them |
| `POST /eval` | Measure search with `"set": "samples"` or `"mine"` |
| `POST /warmup` | Start loading the search models |
| `GET /health` | Status, counts and active models |
| `GET /metrics` | Request, latency and answer counts in Prometheus format |

Chats and test questions belong to the `X-Client-Id` header, a random id the web UI creates for each browser.

Errors have the form `{"error": {"code", "message", "request_id"}}`.

</details>

## Security

- **Access:** set `API_KEY` to require an `X-API-Key` header on everything, including `/metrics`, except `/health` and the static UI.
- **Chats:** questions and answers are stored unencrypted in a local SQLite file, separated by browser. Whoever runs the server can read them.
- **Limits:** requests are rate-limited per client, and query, document and upload sizes are capped.
- **Web links:** only public addresses on the standard web ports are fetched, and every redirect is checked, so a link can't reach
  your private network.
- **Files:** paths and file contents are validated, and writes are atomic.
- **Browser:** a strict Content Security Policy applies, and document text is never inserted as raw HTML.
- **Model prompts:** retrieved passages are marked as untrusted data.

> [!WARNING]
> Set `API_KEY` before exposing the app to a network. Without it, anyone who can reach the app can edit your documents.
> Add persistent storage at `/app/data` and `/app/state` if you deploy the container, or set `READ_ONLY=1`.

## Development

| Task | Command |
|---|---|
| Python tests (offline) | `python -m pytest -q` |
| UI tests (Node 18+) | `node --test tests/web/pure.test.mjs` |
| Lint | `python -m pyflakes src tests scripts` |
| HTTP smoke test | `python scripts/smoke.py` |
| Retrieval evaluation | `python -m ahsr.eval.evaluate` |
| Rebuild the index | `python -m ahsr.ingestion.ingest --full` |

Run these inside the virtual environment. On macOS and Linux, the [`Makefile`](Makefile) has shortcuts such as
`make test`, `make lint` and `make serve`.

<details>
<summary><b>Train your own models</b></summary>

<br>

```bash
make data            # build training pairs from data/docs
make train-router    # exact or conceptual query? About 40 s on a laptop CPU
make train-dense     # fine-tune the meaning model
make train-sparse    # fine-tune the exact-term model
```

Then point `ROUTER_MODEL`, `DENSE_MODEL` or `SPARSE_MODEL` at the new folder under `models/`, rebuild the index and run
the evaluation. Trained weights are not included in this repository.

On 60 hand-written queries kept out of training, the trained router got 60 right and the built-in rules 53. The queries
and training templates share an author, so test on your own queries before relying on this.

</details>

<details>
<summary><b>Project structure</b></summary>

<br>

```text
src/ahsr/
├── agent/        LangGraph workflow, Groq and Gemini chain, offline answers
├── api/          FastAPI app: routes, auth, limits, streaming
├── eval/         retrieval evaluation and CI gate
├── ingestion/    file extraction, chunking, uploads, indexing
├── models/       dense and sparse encoders, offline stand-ins
├── retrieval/    Qdrant store and rank fusion
├── router/       query router
├── tools/        code and GitHub issue search
├── training/     data synthesis and fine-tuning
├── web/          UI: HTML, CSS and JavaScript modules, no build step
├── history.py    saved chats, ratings and insights (SQLite)
├── knowledge_map.py  passage positions for the map
└── service.py    application layer used by the API
tests/            Python and UI tests
scripts/          HTTP smoke test
data/             sample documents and evaluation queries
```

</details>

## Project status

Version 0.7.0. CI runs the tests on Linux with Python 3.10 and 3.12, and the app has been run on Windows 11 with the
real models, both directly and in Docker Desktop.

Not yet verified: live Groq and Gemini answers, and search quality on a large real-world collection.
On the 18 bundled sample queries, combined search scores 0.97 MRR (mean reciprocal rank; 1.0 is perfect), but five short
documents are too few to draw conclusions from. See [`PROJECT_STATUS.md`](PROJECT_STATUS.md) and
[`CHANGELOG.md`](CHANGELOG.md) for details.

## License

Released under the [MIT License](LICENSE). Bundled fonts: DM Sans and Bitter (SIL Open Font License) and DejaVu Sans Mono
(Bitstream Vera license).
