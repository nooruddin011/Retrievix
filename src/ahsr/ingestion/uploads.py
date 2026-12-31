"""Background processing for uploaded files.

An upload is checked while it is received, then handled by one worker thread: read the text, move the
file into the documents folder, index it. One worker keeps memory use flat on small machines.

Job records live in memory only. That is safe because the documents folder is the source of truth: if
the server stops after the file was stored, the start-up sync finishes indexing it.
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ahsr.errors import Conflict, ServiceError
from ahsr.ingestion.extract import ExtractionError, extract_chunks
from ahsr.ingestion.ingest import Interrupted, sync_chunks
from ahsr.ingestion.library import TEMP_PREFIX, DocumentLibrary

log = logging.getLogger(__name__)
MAX_ACTIVE = 20
MAX_REMEMBERED = 100
ACTIVE = ("queued", "processing")


@dataclass
class UploadJob:
    path: str
    bytes: int
    sha256: str
    replace: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    status: str = "queued"          # queued | processing | indexed | failed
    stage: str = "queued"           # queued | reading | indexing | done | failed
    progress: int = 0
    chunks: int = 0
    error: str | None = None
    created: float = field(default_factory=time.time)

    def public(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k not in ("sha256", "replace")}


class UploadManager:
    def __init__(self, library: DocumentLibrary, store, dense, sparse, index_lock: threading.Lock, on_change=None):
        self.library, self.store, self.dense, self.sparse = library, store, dense, sparse
        self._index_lock, self._on_change = index_lock, on_change or (lambda: None)
        self._jobs: OrderedDict[str, UploadJob] = OrderedDict()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="upload")
        self._hashes: dict[tuple, str] = {}

    # -- queries ---------------------------------------------------------------------------------
    def get(self, job_id: str) -> UploadJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self) -> list[dict]:
        with self._lock:
            return [j.public() for j in reversed(self._jobs.values())]

    def _file_hash(self, path: Path, st: os.stat_result) -> str:
        key = (str(path), st.st_mtime_ns, st.st_size)
        if key not in self._hashes:
            with path.open("rb") as fh:
                self._hashes[key] = hashlib.file_digest(fh, "sha256").hexdigest() if hasattr(hashlib, "file_digest") \
                    else hashlib.sha256(fh.read()).hexdigest()          # Python 3.10
        return self._hashes[key]

    def duplicate_of(self, sha256: str, size: int) -> str | None:
        """Library path that already holds exactly these bytes. Only same-sized files are hashed."""
        for rel in self.library.paths():
            path = self.library.root / rel
            st = path.stat()
            if st.st_size == size and self._file_hash(path, st) == sha256:
                return rel
        return None

    # -- work ------------------------------------------------------------------------------------
    def submit(self, temp: Path, job: UploadJob) -> UploadJob:
        with self._lock:
            active = [j for j in self._jobs.values() if j.status in ACTIVE]
            if any(j.path == job.path for j in active):
                raise Conflict(f"{job.path} is already being processed.", code="upload_in_progress")
            if len(active) >= MAX_ACTIVE:
                raise Conflict("Too many uploads are waiting. Try again when some have finished.", code="upload_queue_full")
            self._jobs[job.id] = job
            for old in [k for k, j in self._jobs.items() if j.status not in ACTIVE][: max(0, len(self._jobs) - MAX_REMEMBERED)]:
                del self._jobs[old]
        self._pool.submit(self._run, temp, job)
        return job

    def _run(self, temp: Path, job: UploadJob) -> None:
        try:
            job.status, job.stage, job.progress = "processing", "reading", 5
            chunks = extract_chunks(temp, job.path)
            job.stage, job.progress = "indexing", 20
            while not self._index_lock.acquire(timeout=0.5):
                if self._stop.is_set():
                    raise Interrupted
            try:
                self.library.adopt(temp, job.path, replace=job.replace)
                self._on_change()

                def progress(done: int, total: int) -> None:
                    job.progress = 20 + int(79 * done / max(1, total))
                sync_chunks(self.store, self.dense, self.sparse, job.path, chunks, progress=progress, stop=self._stop)
            finally:
                self._index_lock.release()
            job.chunks, job.progress, job.stage, job.status = len(chunks), 100, "done", "indexed"
        except (ExtractionError, ServiceError) as e:
            self._fail(job, getattr(e, "message", None) or str(e))
        except Interrupted:
            self._fail(job, "The server stopped before this finished. It continues at the next start if the file was stored.")
        except Exception:
            log.exception("upload %s failed", job.path)
            stored = not temp.exists()
            self._fail(job, "The file was saved but couldn’t be indexed. Use Re-index to retry." if stored
                       else "Something went wrong while processing this file.")
        finally:
            temp.unlink(missing_ok=True)

    @staticmethod
    def _fail(job: UploadJob, message: str) -> None:
        job.error, job.stage, job.status = message, "failed", "failed"

    def wait_idle(self) -> None:
        """Block until everything submitted so far is finished (used by tests)."""
        self._pool.submit(lambda: None).result()

    def close(self) -> None:
        self._stop.set()
        self._pool.shutdown(wait=True, cancel_futures=True)
        for path in self.library.root.glob(f"{TEMP_PREFIX}*.tmp") if self.library.root.is_dir() else ():
            path.unlink(missing_ok=True)                        # uploads that never started
