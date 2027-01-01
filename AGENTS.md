# Repository guidance

Read this first if you lose track. The approved plan and its live progress are at the bottom.

## Project direction

- Retrievix (Python package `ahsr`) is a documentation search app: FastAPI + Qdrant + LangGraph, with a no-build vanilla-JS UI in `src/ahsr/web`.
- Work only on the approved plan below. Do not start something outside it without the user's approval.
- Keep changes focused, preserve working APIs and retrieval behavior, and do not weaken or remove tests.
- **Never commit, push, stage or alter Git history.** The user does that by hand. End a piece of work with a short suggested commit message.
- Update documentation and `PROJECT_STATUS.md` to match verified behavior. Never claim unverified capabilities or runtime results.
- `C:\Users\Admin\Projects\Retrievix OLD` is the earlier draft. Treat it as read-only reference; do not modify or delete it.

## Runtime and integrations

- Support Python 3.10 and newer. Keep the application usable offline with the configured local/hash components and no API key.
- **LLM: free tiers only.** Groq is first, Gemini is the backup, and offline extraction is the last resort. Do not add Claude/Anthropic or any paid-only requirement.
  - Groq uses its OpenAI-compatible HTTP API through `httpx` and `GROQ_API_KEY`. Gemini uses Google's `google-genai` SDK and `GEMINI_API_KEY`.
  - Groq limits apply per organization *and per model*, so `GROQ_MODELS` is a list and each model is tried in turn.
  - One key per provider. Do not pool keys from several accounts: Groq's Services Agreement (6.3) bars use "intended to avoid incurring Fees", and breach can mean suspension.
  - Keep calls per question low (free Groq is about 100 requests/day per model): split and write use the LLM, grading and rewriting stay local unless `LLM_GRADING=1`.
- Never expose keys to the browser, logs or error messages.
- Approved Hugging Face models: `BAAI/bge-small-en-v1.5` (MIT), `rasyosef/splade-mini` and `rasyosef/splade-small` (MIT), `google/bert_uncased_L-2_H-128_A-2` (Apache-2.0). Any other download needs explicit approval after documenting its size and license. Do not return to `naver/splade-*`: it is non-commercial.
- Preserve the current dense plus learned-sparse retrieval design unless an architectural change is explicitly approved.

## Documents

- Files in `DOCS_DIR` are the single source of truth, including uploaded PDF/DOCX/TXT/CSV. Re-indexing removes anything that has no file there, so never index content without a file behind it.

## Resource constraints

- Develop and verify for an 8 GB RAM, CPU-first Windows machine with Intel integrated graphics (a 16 GB upgrade may come later). Do not assume CUDA.
- Load models lazily, use small batches, and cap CPU threads. Load or train one model at a time when measuring, and check free memory first.
- Do not claim throughput or quality without measurements.

## Engineering and security

- Keep frontend content compatible with the existing Content Security Policy. Avoid inline scripts, `eval`, unsafe HTML injection, and exposing credentials in client code.
- Validate external input at API boundaries and keep document and collection operations scoped. Preserve existing error handling and API contracts.
- Keep dependencies and architectural changes minimal. Use the repository's existing patterns and test the affected behavior.
- Do not inspect or print secrets from `.env`, credentials, or local configuration files.

## How to verify

```powershell
.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q   # offline; the cache provider can hang here
.venv\Scripts\python.exe -m pyflakes src tests scripts
.venv\Scripts\python.exe scripts\smoke.py
node --test tests/web/pure.test.mjs
```

## Approved plan (2026-12-31)

- [x] 1. Rules: this file, and `PROJECT_STATUS.md`
- [x] 2. LLM: remove Claude, add Groq then Gemini then offline, few calls, tested failures
- [x] 3. Branding: "Hybrid Search" becomes Retrievix
- [x] 4. Uploads: PDF, DOCX, TXT, CSV with page/row numbers, duplicate detection, progress, 20 MB limit, safe across re-index
- [x] 5. Small models: lazy loading, thread cap, measured memory and speed
- [x] 6. Router training on CPU; adopt only if it beats the heuristic on held-out queries
- [x] 7. Testing: full suite, smoke, browser check. Docker verified 2027-01-01. The Compose project is `retrievix-app`, because the old draft owns `retrievix`
- [x] 8. Handover: README, CHANGELOG, status, commit message

## Approved additions (2027-01-01)

- [x] Liquid glass UI. The material lives in `css/glass.css`: only floating layers use `backdrop-filter`, cards use light only.
  Keep text at 4.5:1 or better over the brightest part of the backdrop.
- [x] Saved answers (`answer_cache.py`). Every change to documents must go through `SearchService._documents_changed`.
- [x] `/metrics` (`metrics.py`), UI cache headers, pinned and hardened Docker setup

## Approved additions, 0.5.0 (2027-01-01)

- [x] App shell (sidebar, phone tab bar, Ctrl+K palette) with Home, Chat, Knowledge map, Insights and Settings
- [x] Beige and matte black themes. Colours live in `css/tokens.css`; the dark values appear twice and must match.
- [x] Saved chats (`history.py`). Every query must be limited to the owner, which is the hash of `X-Client-Id`.
  Questions that depend on an earlier turn must not be written to, or read from, the answer cache.
- [x] Knowledge map (`knowledge_map.py`), built from vectors already in the index, with no extra model

## Approved additions, 0.6.0 (2027-01-02)

- [x] Interface files are served from `/assets/<build>/`. Use relative imports only, and never add `?v=` or a fixed `/assets` path,
  or a browser can mix versions again.
- [x] Accent pairs in `css/tokens.css` change `--accent` and `--accent-2` only. Ocean is the default (0.6.1), also in `favicon.svg`. Meaning and Exact keep their own colours.
- [x] Movement lives in `js/ui/motion.js`. Work only while the pointer moves, respect `motion()`, and re-measure the frame
  rate after adding an effect: repainting large panels every frame halved it.
- [x] `sources` and `length` change an answer, so they are part of the saved-answer key.
- [x] No dead ends: an empty or failed screen uses `guide()` or `problem()` to say what to do next.

## Approved additions, 0.7.0 (2027-01-02)

- [x] Collections are the top-level folders of `DOCS_DIR`. A `sources` entry ending in `/` means the whole folder; an empty folder
  must match nothing, never everything.
- [x] Source viewer (`ingestion/pdfview.py`, `js/ui/sourceview.js`). Page images are data URLs, because of the CSP and the API key header.
- [x] Web links (`ingestion/weblink.py`). Every address, including redirects, must pass `check_url`, and the request goes to the
  address that was checked. Do not fetch user-supplied URLs any other way.
- [x] Own test questions (`tests` in `history.py`), limited to the owner like chats.
- [x] Read-only demo (`docker-compose.demo.yml`). It must never read `.env`.
- [x] `data/docs` is ignored by Git and Docker except for the five samples, so private documents are not published.
- [ ] Reading scanned PDFs (OCR): waiting for the user's approval of the download.

Still open: live Groq/Gemini check once the user adds keys to `.env`; evaluation on the user's own documents.

Left out on purpose: React frontend, landing page, multi-user workspaces.
