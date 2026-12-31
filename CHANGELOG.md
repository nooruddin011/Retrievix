# Changelog

## 0.3.0 (2026-12-31)

**Added**
- Free hosted answers: Groq first, then Gemini, then quoted passages. Rate-limited, failing or rejected models are rested and
  the next is tried. Answers and `/health` report who is answering.
- Uploads of PDF, Word, text, CSV and Markdown files (`POST /uploads`, `GET /uploads/{id}`): page and row numbers in results,
  duplicate detection, replace confirmation, progress, 20 MB limit.
- Small default models for CPU-only machines, loaded on first use, with batch size, thread and token limits in `.env`.
- Router training on BERT-tiny with a held-out comparison against the built-in rules; `--max-steps` for dense/sparse training.

**Changed**
- The app is now called Retrievix throughout. Claude/Anthropic support and `ANTHROPIC_API_KEY` / `LLM_MODEL` are removed.
- Default sparse model is `rasyosef/splade-mini` (MIT) instead of a non-commercial one.
- `.env.example` keeps the index on disk, so no Qdrant server is needed.
- PDF, Word, text and CSV files already in `DOCS_DIR` are now indexed too.
- The index records which models built it and is rebuilt when they change, even if the vector size is the same. Existing
  indexes are rebuilt once.

**Fixed**
- Blank settings followed by a comment in `.env` (`API_KEY=   # note`) took the comment as their value.
- The routing note mentioned an identifier when the query had none; the status panel was cut off on phones.

## Phase 1 (2026-11-27)

- Reconciled repository guidance with the Master Project Brief, CPU-first hardware constraints, CSP/security requirements and no-commit policy.
- Anchored the generated `models/` ignore rule at repository root so `src/ahsr/models/` source files are visible to Git while root model checkpoints remain ignored.
- Added checkout import verification and an offline HTTP/SSE smoke check to the Python 3.10/3.12 CI matrix.
- Docker runtime, downloaded model inference and Gemini integration remain unverified or out of scope for this phase.

## 0.2.0

**Added**
- Web UI (served at `/`): live routing readout, streamed agent work log, answers with clickable citations,
  ranked and side-by-side search, document library (upload/edit/delete/reader), evaluation dashboard,
  light/dark themes, keyboard shortcuts, responsive layout, accessible dialogs and live-region announcements.
- API: `POST /route`, `GET /suggestions`, `GET|PUT|DELETE /documents/{path}`, `GET /documents`,
  `POST /eval`, `POST /ingest?full=`; richer `/health`; SSE `start` and `error` events.
- Incremental, zero-downtime indexing with content-derived chunk ids; automatic rebuild on vector-size change.
- Agent: structured step records, "closest matches" fallback flagged as unconfirmed instead of a dead end,
  per-tool failure isolation, per-question timings, citation passage text.
- Security/ops: constant-time API-key check, token-bucket rate limiting, input limits, path validation,
  read-only mode, security headers + CSP, request ids, uniform JSON errors, optional CORS.

**Fixed**
- `.env` was only honoured by Docker; it is now loaded for local runs (and invalid values give clear errors).
- `/ingest` dropped the collection before rebuilding, so searches failed mid-reindex.
- `/ask/stream` gave no signal when the agent failed mid-stream.
- Offline decomposer dropped bare-identifier fragments (`--dry-run and also ...` lost the flag).
- Offline grader accepted passages about a *different* error code for an exact code lookup.
- Offline synthesis flattened code blocks, cut text mid-word and left dangling "Via the API:" fragments.
- Anthropic client used the SDK's 10-minute default timeout.
- Single-engine search modes still ran both encoders; repeated queries were re-embedded.
- Docker: ran as root, Qdrant unpinned and published on all interfaces, API raced Qdrant at start-up.
- Over-long prose paragraphs were never split by the chunker.
