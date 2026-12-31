"""Chunk documents, encode with both pipelines, and keep the Qdrant index in sync.

Indexing is incremental and never leaves the index empty: new chunks are upserted first, then chunks
that no longer exist are deleted. Search keeps working while a re-index runs.
"""
from __future__ import annotations

import argparse
import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ahsr.ingestion.chunker import chunk_markdown
from ahsr.ingestion.extract import ExtractionError, file_chunks
from ahsr.ingestion.library import document_paths
from ahsr.types import Chunk

log = logging.getLogger(__name__)


@dataclass
class SyncReport:
    added: int = 0
    removed: int = 0
    unchanged: int = 0
    documents: int = 0
    chunks: int = 0
    rebuilt: bool = False
    took_ms: int = 0
    failed: list[dict] = field(default_factory=list)      # files that could not be read

    def as_dict(self) -> dict:
        return asdict(self)


class Interrupted(Exception):
    """Indexing was asked to stop. What is already stored stays valid and the next sync resumes."""


def load_chunks(docs_dir: str | Path, failed: list[dict] | None = None) -> list[Chunk]:
    """Passages of every readable document. Unreadable files are skipped and reported in ``failed``."""
    chunks: list[Chunk] = []
    for rel in document_paths(docs_dir):
        try:
            chunks += file_chunks(docs_dir, rel)
        except ExtractionError as e:
            log.warning("skipping %s: %s", rel, e)
            if failed is not None:
                failed.append({"path": rel, "error": str(e)})
    return chunks


def _embed_upsert(store, dense, sparse, chunks: list[Chunk], batch: int, progress=None, stop=None) -> None:
    for i in range(0, len(chunks), batch):
        if stop is not None and stop.is_set():
            raise Interrupted
        if progress:
            progress(i, len(chunks))
        part = chunks[i:i + batch]
        texts = [c.text for c in part]
        store.upsert(part, dense.encode(texts), sparse.encode(texts))


def _reconcile(store, dense, sparse, wanted: list[Chunk], existing: set[str], batch: int,
               progress=None, stop=None) -> tuple[int, int]:
    """Make the index hold exactly ``wanted`` (within the scope that ``existing`` was read from)."""
    wanted_ids = {c.id for c in wanted}
    fresh = [c for c in wanted if c.id not in existing]
    stale = existing - wanted_ids
    _embed_upsert(store, dense, sparse, fresh, batch, progress, stop)   # upsert first, delete after: no empty window
    store.delete_ids(sorted(stale))
    return len(fresh), len(stale)


def sync_directory(store, dense, sparse, docs_dir: str | Path, batch: int = 32,
                   full: bool = False) -> SyncReport:
    """Bring the index in line with ``docs_dir``. ``full`` drops and rebuilds from scratch."""
    t0 = time.perf_counter()
    root = Path(docs_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"documents directory not found: {root}")
    failed: list[dict] = []
    chunks = load_chunks(root, failed)
    report = SyncReport(documents=len({c.metadata["source"] for c in chunks}), chunks=len(chunks), failed=failed)
    if store.exists() and (full or not store.compatible(dense.dim)):
        if not full:
            log.warning("the index was built with different models; rebuilding")
        store.drop()
        report.rebuilt = True
    store.ensure_collection(dense.dim)
    unreadable = {f["path"] for f in failed}                   # keep what we last knew about these
    existing = set().union(*(ids for src, ids in store.ids_by_source().items() if src not in unreadable))
    report.added, report.removed = _reconcile(store, dense, sparse, chunks, existing, batch)
    report.unchanged = len(chunks) - report.added
    report.took_ms = int((time.perf_counter() - t0) * 1000)
    return report


def sync_document(store, dense, sparse, docs_dir: str | Path, rel: str, text: str, batch: int = 32) -> tuple[int, int]:
    """Index one document. Returns (chunks added, chunks removed)."""
    return sync_chunks(store, dense, sparse, rel, chunk_markdown(text, source=rel), batch)


def sync_chunks(store, dense, sparse, rel: str, wanted: list[Chunk], batch: int = 32,
                progress=None, stop=None) -> tuple[int, int]:
    """Make the index hold exactly ``wanted`` for one document. Returns (chunks added, chunks removed)."""
    store.ensure_collection(dense.dim)
    existing = store.ids_by_source(rel).get(rel, set())
    return _reconcile(store, dense, sparse, wanted, existing, batch, progress, stop)


def remove_document(store, rel: str) -> int:
    if not store.exists():
        return 0
    ids = store.ids_by_source(rel).get(rel, set())
    store.delete_ids(sorted(ids))
    return len(ids)


def ingest_directory(store, dense, sparse, docs_dir: str | Path, batch: int = 32,
                     recreate: bool = True) -> int:
    """Back-compat wrapper: returns the number of chunks now indexed. ``recreate`` forces a full rebuild."""
    return sync_directory(store, dense, sparse, docs_dir, batch=batch, full=recreate).chunks


if __name__ == "__main__":
    from ahsr.container import build_container
    ap = argparse.ArgumentParser(description="Index the documents directory into Qdrant")
    ap.add_argument("--docs", default=None, help="documents directory (default: DOCS_DIR)")
    ap.add_argument("--full", action="store_true", help="drop the collection and rebuild from scratch")
    args = ap.parse_args()
    c = build_container(auto_ingest=False)
    rep = sync_directory(c.store, c.dense, c.sparse, args.docs or c.settings.docs_dir, full=args.full)
    print(f"'{c.settings.collection}': {rep.chunks} chunks from {rep.documents} documents "
          f"(+{rep.added} / -{rep.removed} / {rep.unchanged} unchanged{', rebuilt' if rep.rebuilt else ''}) "
          f"in {rep.took_ms} ms")
    for f in rep.failed:
        print(f"  skipped {f['path']}: {f['error']}")
