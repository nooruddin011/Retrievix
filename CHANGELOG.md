# Changelog

## 0.7.0 (2027-01-02)

**Added**
- Show in document: a citation opens the PDF page it came from with the passage marked. Other formats show the passage
  between its neighbours.
- Collections: group documents into folders, upload into one, and ask or search only that one. Moving a document does not
  embed it again.
- Add link: save the text of a public web page or PDF. Adding the same address again updates it.
- My questions, on Evaluate: measure search on your own questions. Rate an answer in Chat to keep its question, or add one
  by hand.
- `docker-compose.demo.yml`: a read-only demo in one container.
- API: `/source`, `/links`, `/documents/move`, `/tests`, `collection` on `/uploads`, `set` on `/eval`, and `Folder/` in `sources`.

**Changed**
- Your own files in `data/docs` are ignored by Git and left out of Docker images. Only the bundled samples are included.
- Without an API key, a quote starts at the sentence that best matches the question, not always at the start of the passage.
- New dependency: `pypdfium2` (draws PDF pages). `lxml`, already used for Word files, is now listed directly.

## 0.6.1 (2027-01-02)

**Changed**
- Ocean is the default accent, and the logo and browser icon use its colours. The earlier blue and amber pair is still in
  Settings, now named Cobalt.

**Fixed**
- On medium-sized windows, the picture on Home touched the text beside it.

## 0.6.0 (2027-01-02)

**Added**
- Home is now a dashboard: an interactive picture of your passages, key figures, suggested next steps, recent chats and
  recently changed documents.
- Chat: limit a question to chosen documents, stop an answer, edit a question, pin a chat, and download it as Markdown.
- Settings: six accent colours, movement, text size, start page, answer length, search steps, suggestions and send key.
- Library: find, sort and "Ask about this". Files can be dropped on any screen.
- Glass lights up near the cursor and pages animate in. The system's reduced-motion setting turns this off.
- API: `sources` on `/search` and `/ask`, `length` on `/ask`, `pinned` on `PATCH /conversations/{id}`, and `POST /warmup`.

**Changed**
- Empty and failed screens say what to do next. Dropdowns match the rest of the interface, and navigation is text only.
- The search models start loading when the page opens, and a slow first answer explains why. Models already on disk are
  used without contacting Hugging Face.

**Fixed**
- After an update, a browser could run old and new interface files together, leaving blank buttons and screens that would
  not load. Every version now has its own file addresses, and an open page offers to reload when the app is updated.
- Blue buttons turned grey, or blank in the dark theme, when pointed at.

## 0.5.0 (2027-01-01)

**Added**
- Chat: saved conversations with rename, delete and export, follow-up questions, answer ratings and suggested next topics.
- Home, Knowledge map, Insights and Settings screens, and a command palette (Ctrl+K).
- Matte black and beige themes, a glass sidebar on desktop, a tab bar on phones, and clear, frosted or solid glass.
- API: `/conversations`, `/turns/{id}/rating`, `/insights`, `/map`, `/map/locate`, and `conversation_id` on `/ask/stream`.
- `HISTORY_PATH` and `MAX_CONVERSATIONS`. Chats are kept in SQLite, separately for each browser; Docker stores them in a new volume.

**Changed**
- Asking moved from the Search page to Chat. Old links still open the right screen.

## 0.4.0 (2027-01-01)

**Added**
- Liquid glass interface in light and dark. Chromium browsers also bend the page behind the app bar. Solid surfaces are used
  when the system asks for reduced transparency.
- Model-written answers are saved in memory and reused until a document changes or a day passes. "Write again", or
  `"fresh": true` in the API, asks for a new one. Quoted answers are never saved.
- `GET /metrics` in Prometheus format. Labels never contain queries or file names.
- Docker: `RETRIEVIX_PORT`, support for a host-assigned `PORT`, memory and log limits, and dropped privileges.

**Changed**
- The Docker image installs the exact versions in `constraints.txt`, and code changes no longer reinstall dependencies.
- Compose uses Qdrant 1.21 to match its client. The index moves to a new volume and is rebuilt from your files once.

**Fixed**
- UI files had no caching rules, so a browser could mix old and new files after an update.
- A long recent question made the home page wider than a phone screen, and the status panel stayed open after navigation.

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
