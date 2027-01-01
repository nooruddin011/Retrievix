# Project Status

Updated: 2027-01-02

## Current state (0.7.0)

The approved plan in `AGENTS.md` is implemented. Commits and pushes are left to the user.

| Area | State | Evidence |
|---|---|---|
| Groq, Gemini and offline answers | Implemented; **not tried with live keys** | `tests/test_providers.py`, HTTP and SDK errors stubbed |
| Uploads (PDF, DOCX, TXT, CSV, MD) | Verified | `tests/test_uploads.py`, browser run on desktop and 390 px width |
| Real models on 8 GB | Verified | BGE-small and SPLADE-mini together: about 1 GB peak, about 30 s start, 0.79 GB was free beforehand |
| Retrieval, bundled 18 queries | MRR 0.97 routed hybrid, same for SPLADE-mini and -small | Five sample documents: not a quality claim |
| Router training | 37 s on CPU; 60/60 held-out against 53/60 for the rules | Queries and templates share an author. Opt in with `ROUTER_MODEL=models/router` |
| Dense and sparse training | Three-step run only; checkpoints load | Not a useful fine-tune |
| On-disk Qdrant without Docker | Verified | 4 parallel questions, restart with 0 passages re-embedded |
| Liquid glass UI | Verified | Beige, matte black and 390 px in Chromium. 1,758 pieces of text measured on screen across both themes and all six accents: body text is at least 4.5:1. Chart labels pass too (checked on 0.6.1 with Ocean). The decorative "/" between headings is below 4.5:1. 60 fps on Home during constant cursor movement on the 8 GB laptop. Safari and Firefox not checked |
| Chat, follow-ups, ratings, insights, map | Verified | `tests/test_chats.py`; every screen driven in Chromium on desktop and 390 px; real models in Docker. Follow-ups without a key use simple rules |
| Document scope, answer length, pin, download, stop, edit | Verified | `tests/test_workspace.py`, browser run, and scope and length in Docker with the real models |
| Interface updates | Verified | Files are served under a per-version address; another version returns 404 |
| Warm-up | Measured | First answer 1.1 s after warm-up in Docker, about 11.5 s without |
| Show in document | Verified | `tests/test_collections_links.py`, and a real 24-page PDF in Chromium: the cited lines were marked on the right page. Drawing a page took 0.1 to 0.4 s |
| Collections | Verified | Same tests: a move keeps the vectors, and an empty collection finds nothing |
| Web links | Verified | 13 private address forms and a redirect to one are refused. A docs.python.org page and an arXiv PDF were read for real; Wikipedia refused the request |
| My test questions | Verified | Kept per browser; missing documents are skipped and counted |
| Chat storage | Verified | Chats survive a container stop/start; another browser id gets 404. A 0.5.0 database opens in 0.6.0 |
| Saved answers, `/metrics` | Verified with a stand-in model | `tests/test_production.py` |
| Read-only demo | Verified locally | `docker-compose.demo.yml`: ready 63 s after the container started, about 610 MB, every change refused with 403. Not deployed to a host |
| Docker | Verified 2027-01-02 | Built and run in Docker Desktop: search, ask, upload, and stop/start with the index kept. About 0.5 GB for both containers shortly after a restart |
| GitHub Actions | Passed on `b761e9c` | Linux, Python 3.10 and 3.12, plus the UI checks. Earlier runs failed |

The 2 GiB free-memory rule used earlier is no longer needed for the default models: they were measured well below it.

Next: add keys to `.env` and check one live answer from each provider, then evaluate on real documents.

---

# History (November 2026)

Everything below describes the project as it was then and is kept for reference.

## Current phase

Phases 0 and 1 are complete. Phase 2 has started; BGE is downloaded but not loaded because post-restart available RAM remains below the requested 2 GiB threshold. Gemini integration, Docker runtime, and Git history were not changed.

## Phase 2 checkpoint (2026-11-27)

- Resource check before the approved BGE download: 7.70 GiB total RAM, 1.77 GiB available, 77% memory load, and 9.4% CPU utilization over a one-second sample. C: had 202.54 GiB free.
- Downloaded only `BAAI/bge-small-en-v1.5` to the Git-ignored `models/hf-cache/` directory. The selected files total 128.18 MiB. The Hugging Face snapshot revision is `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`. Its model card identifies MIT licensing, 33.4M parameters and 384-dimensional output.
- After download, available RAM was 0.99 GiB and memory load 87%. The model was not loaded; no inference, training, sparse-model download or retrieval quality test was performed. Stopped to avoid exhausting memory.
- The downloaded weights are ignored by `/models/`; no source code or five untracked `src/ahsr/models/` files were modified. Phase 2 remains incomplete. Resume only after a new resource check shows safe headroom.
- Post-restart recheck (before any model load): 7.70 GiB total RAM, 1.20 GiB available, 84% memory load, 5.1% CPU utilization over a one-second sample. This is below the user's 2 GiB minimum, so BGE was not loaded. The local model snapshot was verified present; no network/download call was made.
- Current top working sets included Memory Compression 0.62 GiB, VS Code processes 0.41/0.36/0.24/0.21/0.13 GiB, Chrome processes 0.29/0.14 GiB, and MsMpEng 0.30 GiB. These are current contributors, not proof of what caused the earlier 0.78 GiB fall. The downloaded files total 128.18 MiB, and no per-process snapshot from immediately before and after that download exists; the prior drop cannot be attributed confidently.

## Phase 0 findings

### Repository and instructions

- Repository: `C:\Users\Admin\Projects\Retrievix`, branch `main`, tracking `origin/main`.
- The working tree was clean before this status file was added. No commits were made.
- `AGENTS.md` is substantially out of date relative to the current Master Project Brief:
  - It requires Claude/Anthropic (`ANTHROPIC_API_KEY`, `ClaudeLLM`, Anthropic SDK, Claude labels and prompts); the Master Brief requires Gemini via `google-genai` and `GEMINI_API_KEY`.
  - It requires one commit per phase; the Master Brief explicitly prohibits commits and Git-history changes.
  - Its phase order and deliverables differ from the Master Brief. The Master Brief is the governing plan.
  - Its Python 3.10+ and no-build/CSP/security rules remain compatible and should be retained when instructions are reconciled.
- Phase 1 replaced the outdated `AGENTS.md` instructions with concise Master Brief guidance: Google Gemini via `google-genai`/`GEMINI_API_KEY` when approved, no commits, CPU-first 8 GB/Intel constraints, Python 3.10+, offline behavior, CSP and security rules. Application integration remains unchanged in Phase 1.

### Important clean-checkout defect

- `src/ahsr/models/` exists in this local working directory and contains `__init__.py`, `cached.py`, `dense.py`, `hashing.py`, and `sparse.py`.
- At the Phase 0 baseline Git ignored this directory and tracked none of these files. Phase 1 anchored the ignore rule to `/models/`; `git check-ignore` now confirms root checkpoint paths remain ignored and `git status --short --untracked-files=all src/ahsr/models` lists all five Python source files. They are visible to Git but remain untracked because commits/staging were not authorized.
- The cause is the unanchored `.gitignore` rule `models/`, which also ignores the Python source package named `src/ahsr/models/`. `src/ahsr/container.py` imports `ahsr.models`; consequently, tests pass in this populated working directory but a clean clone will lack a required package and fail imports.
- The ignore-rule defect is fixed. The isolated candidate-tree import and test passed. A literal remote clone cannot include uncommitted source files; the user must include these visible source files in a future repository commit for remote checkouts to receive them. No Git history was changed.

### Current implementation and gaps

- The codebase is a Python/FastAPI application, Qdrant store, LangGraph agent and build-free vanilla-JavaScript UI. Offline hash encoders and `OfflineLLM` exercise the retrieval/agent paths without model downloads or API keys.
- The current LLM code is `ClaudeLLM`; there is no `google-genai` dependency or Gemini adapter. Claude references remain in `src/ahsr/agent/llm.py`, `src/ahsr/config.py`, `src/ahsr/training/synth_data.py`, frontend labels, `.env.example`, README and CHANGELOG.
- `pyproject.toml` uses lower bounds rather than tested upper/lower compatibility ranges. It includes `anthropic`, not `google-genai`; development extras currently have pytest and pyflakes only.
- Current HF defaults are BGE small dense, Naver SPLADE sparse, and heuristic routing unless `ROUTER_MODEL` is configured. No model files were downloaded or loaded in Phase 0.
- `build_container()` constructs dense and sparse encoders immediately and then an optional transformer router; there is no lazy loading or explicit model unload path. Encoder calls have batch-size defaults (dense 32, sparse 8), but no application-level CPU-thread limit was found in inspected configuration.
- Test fixtures set `ENCODER_BACKEND=hash`, in-memory Qdrant, and an empty Anthropic key. This is appropriate for offline tests, but does not verify real HF inference, a live Gemini call, remote Qdrant, Docker, or production retrieval quality.
- CI currently targets Python 3.10 and 3.12 and runs pyflakes, pytest, the hash retrieval gate, JS syntax checks and Node unit tests. It has no HF/live-key or browser E2E job.
- Bundled evaluation is 18 queries over five bundled docs and uses hash encoders in CI. It is a pipeline/regression fixture, not a representative real-corpus quality evaluation.

### Environment and hardware

Observed on 2026-11-27:

| Item | Result |
|---|---|
| Python / pip | Python 3.12.1; global pip 26.2.1 |
| CPU | 8 logical processors |
| RAM | 7.70 GiB total; about 0.80 GiB available at the time of inspection |
| Disk | C: 475.75 GiB total, 202.91 GiB free |
| GPU | Intel Iris Plus Graphics, started; `nvidia-smi` unavailable |
| PyTorch | 2.12.0+cpu; `torch.cuda.is_available()` is false; 4 PyTorch CPU threads reported |
| Docker | CLI 29.9.2 and Compose 5.6.1 installed; Docker daemon pipe is unavailable. Docker CLI also reports access denied reading `%USERPROFILE%\.docker\config.json`; its contents were not read. Container health, Docker memory allocation and image builds were not verifiable. |
| Node | v22.19.0; npm PowerShell shim is blocked by execution policy. The project UI tests and syntax checks run directly with Node and need no npm install. |
| GNU Make | Not installed; equivalent target commands were run directly where possible. |

This is a CPU-only inference target. The low available RAM observed during audit is a meaningful constraint even though total RAM and disk capacity are adequate. Avoid loading dense, sparse and router transformer models simultaneously until measured on this machine; start with small batches/sequence lengths, cap PyTorch/OpenMP threads, and measure peak resident memory before enabling default model startup. Do not run CPU training while Docker or multiple HF models are loaded.

### Dependency baseline

A `.venv` was created with `--system-site-packages` and the local package installed editable using `pip install --no-build-isolation -e ".[dev]"`. All declared dependencies were already present as real packages; no models or new dependency wheels were downloaded. Because this venv inherits global site packages, it is not a fully isolated clean dependency-resolution test.

Observed versions include FastAPI 0.142.2, Starlette 1.7.0, Pydantic 2.13.5, qdrant-client 1.20.0, LangGraph 1.2.24, Anthropic 2.12.0, httpx 0.28.1, NumPy 2.4.6, PyTorch 2.12.0+cpu, Transformers 5.12.0, pytest 9.1.1 and pyflakes 4.1.0. `google-genai` is absent. These installed versions exceed the current project's minimum bounds, but the unbounded dependency declarations and Transformers 5.x compatibility with older code paths need controlled verification.

## Baseline checks

All checks below were run against the local source and real installed libraries. No tests were removed, skipped or weakened.

| Command | Result |
|---|---|
| `.venv\Scripts\python.exe -m pip install --no-build-isolation -e ".[dev]"` | Passed; declared dependencies were already satisfied and `ahsr==0.2.0` installed editable. |
| `.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q` | **99 passed in 6.10s.** Disabling pytest's cache provider was necessary because its attempt to create `.pytest_cache` hung under this session's filesystem restrictions; all test cases still ran. |
| `.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q tests/test_api.py tests/test_pipeline.py::test_api_endpoints` | **13 passed in 3.82s**, including the FastAPI API tests and the previously unverified pipeline API integration test. |
| `python -m pyflakes src tests` | Passed, no findings. |
| `node --test tests/web/*.test.mjs` | **14 passed.** |
| `node --check` for each `src/ahsr/web/**/*.js` module | Passed. |
| `AHSR_SKIP_DOTENV=1 ENCODER_BACKEND=hash QDRANT_URL=:memory: .venv\Scripts\python.exe -m ahsr.eval.evaluate --min-hybrid-mrr 0.8` | Passed against bundled synthetic fixtures: dense overall MRR 0.93, sparse 1.00, hybrid-flat 0.97, routed hybrid 0.96. These figures are not real-corpus quality claims. |
| `docker info`, `docker compose ps` | Not verified: Docker daemon named pipe not found; Docker config permission warning. |
| `make test` / `make lint` | GNU Make unavailable. Their Python and JavaScript constituent checks above were run directly. |

## Proposed model and runtime choices

No model was downloaded, and no model has been verified by local inference.

1. **Dense: retain `BAAI/bge-small-en-v1.5` as the first candidate.** It is already configured, has 33.4M parameters, 384 dimensions and 512-token input, and its model card reports MIT licensing. Its documented CLS pooling and retrieval query instruction align with this code's current pooling/prefix settings. This avoids an unnecessary model swap; it still needs a real CPU load/inference check and a reindex check. [Model card](https://huggingface.co/BAAI/bge-small-en-v1.5)
2. **Alternative dense candidate: `sentence-transformers/all-MiniLM-L6-v2`.** It is smaller at 22.7M parameters, 384 dimensions and Apache-2.0 licensing, but its recommended Transformers path uses attention-mask mean pooling and it truncates beyond 256 wordpieces. It is not a drop-in semantic replacement for an existing BGE index; compare only after implementing/configuring the right pooling and rebuilding the index. [Model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)
3. **Sparse: preserve the learned SPLADE retrieval architecture, but do not download the current Naver default for a hosted/commercial path without resolving licensing.** The configured `naver/splade-cocondenser-ensembledistil` is actually a 12-layer, 768-hidden BERT masked-LM checkpoint and its Hugging Face card marks it CC-BY-NC-SA-4.0. That is both a CPU/RAM concern and a non-commercial/share-alike constraint. [Model card](https://huggingface.co/naver/splade-cocondenser-ensembledistil)
4. **Sparse candidate to investigate, not yet select:** `sparse-encoder/example-inference-free-splade-distilbert-base-uncased-nq` is Apache-2.0 and uses DistilBERT for document-side SPLADE encoding, but its query side is a static sparse embedding and the model card requires the Sentence Transformers `SparseEncoder` API. It is not compatible with the current symmetric `AutoModelForMaskedLM` adapter without a deliberate adapter and index-compatibility work; it was trained on Natural Questions rather than this developer-document domain. Keep SPLADE; do not silently substitute BM25. [Model card](https://huggingface.co/sparse-encoder/example-inference-free-splade-distilbert-base-uncased-nq)
5. **Routing: keep the current heuristic router as the default.** It adds no model memory or download and is already exercised by tests. Load a trained transformer router only if labeled evaluation demonstrates a useful gain and the total three-model RAM profile is acceptable.

These are candidates based on official model-card metadata, not measured recommendations from this machine. Before downloads, check license suitability for intended distribution, stage one model at a time, configure low batch/sequence limits and CPU threads, record peak memory and latency, and validate output dimensions. Actual retrieval selection requires the supplied corpus and labeled queries; no quality comparison is claimed here.

## Outstanding blockers and risks

- Resolved locally: `src/ahsr/models/` is no longer ignored; the five files are Git-visible and import/tests pass from an isolated candidate copy. Still outstanding for remote clones: those files are untracked until the user records them in a future commit.
- `AGENTS.md` now follows the Gemini Master Brief. The current application still implements its pre-existing Anthropic adapter; replacing it with Gemini was explicitly deferred and is not part of Phase 1.
- The Gemini SDK/configuration/provider adapter is not implemented; a live key and actual live verification remain outstanding for the Gemini phase. No secret or `.env` content was inspected.
- Current model defaults require HF downloads at runtime (`ENCODER_BACKEND=hf`); real model loading and memory behavior have not been tested. Available RAM was only ~0.80 GiB at audit time.
- Docker daemon, Docker resource configuration and container behavior could not be verified in this session.
- Only Python 3.12.1 was tested locally. CI defines 3.10 and 3.12, but this audit did not run GitHub Actions.
- No production corpus or hand-labeled evaluation set was supplied; retrieval-quality tuning remains pending.
- No Playwright browser E2E, axe-core audit, pip-audit, HF-model tests, training, or live Gemini calls were run in Phase 0.

## Phase 1 verification and results

| Check | Result |
|---|---|
| Instruction reconciliation | `AGENTS.md` updated. No commit directive or obsolete phase plan remains; CPU-first hardware, Python 3.10+, offline mode, CSP and security constraints are explicit. |
| Ignore rule | `.gitignore` now contains `/models/`. `src/ahsr/models/{__init__,cached,dense,hashing,sparse}.py` are visible to Git; a generated root model checkpoint path remains ignored. |
| Isolated candidate checkout | Copied the project to a temporary directory excluding `.git`, `.venv`, secrets and generated root checkpoints. `ahsr.models` resolved from the copied tree, and the full suite passed there: **99 passed in 6.41s**. This proves the intended working tree; remote clone availability still awaits a future user commit because commits are prohibited. |
| Installed dependency health | Existing real dependencies were used: FastAPI 0.142.2, Starlette 1.7.0, Pydantic 2.13.5, qdrant-client 1.20.0 and LangGraph 1.2.24. `pip check`: **No broken requirements found**. No dependency upgrades or model installations were made. |
| Local HTTP smoke | `python scripts/smoke.py`: **passed**. Started Uvicorn and exercised health, route, search, ask, SSE start/synthesize/done, document create/list/delete, and ingest with hash encoders and in-memory Qdrant. |
| Python tests | `.venv\\Scripts\\python.exe -m pytest -p no:cacheprovider -q`: **99 passed in 6.06s**. Cache provider remains disabled due the previously observed filesystem hang. |
| Lint and frontend checks | `python -m pyflakes src tests scripts`: passed; `node --test tests/web/*.test.mjs`: **14 passed**; `node --check` for every frontend JS module: passed; `git diff --check`: passed. |
| Retrieval regression | `AHSR_SKIP_DOTENV=1 ENCODER_BACKEND=hash QDRANT_URL=:memory: python -m ahsr.eval.evaluate --min-hybrid-mrr 0.8`: passed. Bundled fixture MRR: dense 0.93, sparse 1.00, flat hybrid 0.97, routed hybrid 0.96. Synthetic fixture only, not a real-corpus quality claim. |
| Python 3.10/3.12 | CI matrix and install/import/smoke checks are configured for both versions. Only Python 3.12.1 was executable locally; GitHub Actions has not been run from this session. |
| Docker | `docker compose ps` failed to connect to `npipe:////./pipe/docker_engine` (permission denied; Docker config also reports access denied). No Docker image build or runtime result is claimed. |

The CI workflow adds an installed-package import check and the offline local HTTP/SSE smoke step to its existing Python 3.10/3.12 matrix. Existing pytest, lint and evaluation gates remain enabled. No test was skipped, removed or weakened.

## Recommended next sequence (Phase 2 approved; resource-blocked)

1. Recheck memory after more applications are closed. If at least 2 GiB is available, load the existing local BGE snapshot only, run a small CPU inference, measure memory and timing, then unload it.
2. Reassess RAM after BGE is unloaded; do not start sparse-model work unless there is adequate headroom. Investigate license and architecture compatibility before choosing an alternative to the configured Naver checkpoint.
3. Run tiny CPU training and evaluation only if measured resources permit; otherwise document the hardware limit without claiming model-quality results.
4. Keep Gemini, Docker, and later hardening work in their approved later phases.
## Next action

Phase 1 is complete. Phase 2 is in progress but paused: current available RAM (1.20 GiB) is below the user's 2 GiB minimum. Wait for more memory to be freed, recheck resources, then resume with local-only BGE loading. No commits, staging or Git-history changes were made.