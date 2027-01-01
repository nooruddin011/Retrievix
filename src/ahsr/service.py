"""Framework-free application service. The FastAPI layer is a thin adapter over this class.

Keeping request handling here (validation, serialisation, locking, index maintenance) makes it
testable without an HTTP stack and keeps the API module declarative.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Iterator

from ahsr import __version__
from ahsr.answer_cache import AnswerCache
from ahsr.agent.graph import summarize_result
from ahsr.agent.llm import OfflineLLM
from ahsr.container import Container, get_container
from ahsr.errors import BadRequest, Conflict, Forbidden, NotFound, PayloadTooLarge, ServiceError, Unavailable
from ahsr.eval.evaluate import evaluate_detailed
from ahsr.history import HistoryStore, new_id, owner_of
from ahsr.ingestion.chunker import chunk_markdown
from ahsr.ingestion.extract import LOCATORS, ExtractionError, check_signature, file_chunks, format_of
from ahsr.ingestion import weblink
from ahsr.ingestion.ingest import load_chunks, remove_document, sync_chunks, sync_directory, sync_document
from ahsr.ingestion.library import SUPPORTED, DocumentLibrary, collection_of, normalize_doc_path, upload_path
from ahsr.ingestion.pdfview import render_page
from ahsr.ingestion.uploads import UploadJob, UploadManager
from ahsr.knowledge_map import MAX_POINTS, KnowledgeMap
from ahsr.metrics import METRICS
from ahsr.retrieval.hybrid import MODES
from ahsr.suggest import suggest_queries

log = logging.getLogger(__name__)
MAX_TESTS = 300
_CLIENT_ID = re.compile(r"[A-Za-z0-9-]{16,64}")


def _ms(t0: float) -> int:
    return int((time.perf_counter() - t0) * 1000)


class SearchService:
    def __init__(self, container: Container):
        self.c = container
        self.s = container.settings
        self.library = DocumentLibrary(self.s.docs_dir, self.s.max_doc_bytes, self.s.max_documents)
        self.started_at = time.time()
        self._index_lock = threading.Lock()
        self._eval_lock = threading.Lock()
        self._map_lock = threading.Lock()
        self._warm_lock = threading.Lock()
        self.warm = False
        self._map: KnowledgeMap | None = None
        self.history = HistoryStore(self.s.history_path, self.s.max_conversations) if self.s.history_path else None
        self._suggestions: tuple[tuple, list[dict]] | None = None
        self.answers = AnswerCache(self.s.answer_cache_size, self.s.answer_cache_ttl_s)
        self.uploads = UploadManager(self.library, container.store, container.dense, container.sparse,
                                     self._index_lock, on_change=self._documents_changed)

    def _documents_changed(self) -> None:
        """Call once the index reflects a change (or may): drops everything derived from the old documents."""
        self._suggestions = self._map = None
        self.answers.clear()

    def close(self) -> None:
        self.uploads.close()
        if self.history:
            self.history.close()

    # -- validation ------------------------------------------------------------------------------
    def clean_text(self, text: str, field: str = "query") -> str:
        text = (text or "").strip()
        if not text:
            raise BadRequest(f"The {field} is empty.", code="empty_query")
        if len(text) > self.s.max_query_chars:
            raise BadRequest(f"The {field} is too long (limit {self.s.max_query_chars} characters).",
                             code="query_too_long")
        return text

    def _writable(self) -> None:
        if self.s.read_only:
            raise Forbidden("This server is read-only: documents cannot be changed.", code="read_only")

    # -- status ----------------------------------------------------------------------------------
    def health(self) -> dict:
        info = {"app_name": self.s.app_name, "version": __version__,
                "encoder_backend": self.s.encoder_backend, "demo_mode": self.s.demo_mode,
                "llm": type(self.c.llm).__name__, "llm_mode": self.c.llm.mode,
                "llm_targets": self.c.llm.status(),
                "tools": [t.name for t in self.c.tools], "auth_required": bool(self.s.api_key),
                "history": self.history is not None, "read_only": self.s.read_only, "max_query_chars": self.s.max_query_chars,
                "max_doc_bytes": self.s.max_doc_bytes,
                "max_upload_bytes": self.s.max_upload_bytes, "upload_formats": list(SUPPORTED), "uptime_s": int(time.time() - self.started_at)}
        try:
            info.update(status="ok", chunks=self.c.store.count(), documents=len(self.library.paths()))
        except Exception as e:
            log.error("health: vector store check failed: %s", e)
            info.update(status="degraded", chunks=None, documents=None, error="The vector store is unreachable.")
        return info

    def warm_up(self) -> dict:
        """Load the search models in the background. The UI calls this when someone opens it, so an idle
        server stays small and the first question doesn't wait for the models."""
        if not self.warm and self._warm_lock.acquire(blocking=False):
            threading.Thread(target=self._load_models, name="warm-up", daemon=True).start()
        return {"ready": self.warm}

    def _load_models(self) -> None:
        try:
            for encoder in (self.c.dense, self.c.sparse):
                encoder.encode(["warm up"], is_query=True)
            self.warm = True
        except Exception:                                # the real question will report it properly
            log.warning("warm-up failed", exc_info=True)
        finally:
            self._warm_lock.release()

    def metrics(self) -> str:
        gauges = {"ahsr_uptime_seconds": ("Seconds since the service started.", int(time.time() - self.started_at)),
                  "ahsr_llm_targets_available": ("Hosted models that can be tried right now.",
                                                 sum(bool(t["available"]) for t in self.c.llm.status()))}
        try:
            gauges["ahsr_indexed_passages"] = ("Passages in the search index.", self.c.store.count())
            up = 1
        except Exception:
            log.warning("metrics: vector store check failed", exc_info=True)
            up = 0
        gauges["ahsr_vector_store_up"] = ("1 if the vector store answers.", up)
        return METRICS.render(gauges)

    # -- retrieval -------------------------------------------------------------------------------
    @staticmethod
    def _route_dict(route, routed: bool = True) -> dict:
        return {"label": route.label, "p_identifier": route.p_identifier, "sparse_weight": route.sparse_weight,
                "dense_weight": route.dense_weight, "reasons": list(route.reasons), "routed": routed}

    def route(self, query: str) -> dict:
        q = self.clean_text(query)
        return {"query": q, **self._route_dict(self.c.router.route(q))}

    def search(self, query: str, top_k: int = 5, mode: str = "hybrid", sources: list[str] | None = None) -> dict:
        q = self.clean_text(query)
        if mode not in MODES:
            raise BadRequest(f"mode must be one of {', '.join(MODES)}.", code="invalid_mode")
        t0 = time.perf_counter()
        try:
            res = self.c.retriever.search(q, top_k=top_k, mode=mode, sources=self.scope(sources))
        except ServiceError:
            raise
        except Exception as e:
            log.exception("search failed")
            raise Unavailable("Search is temporarily unavailable. Check the vector store.") from e
        top = max((h.score for h in res.hits), default=0.0)
        hits = [{"id": h.id, "score": round(h.score, 5), "rel": round(h.score / top, 3) if top else 0.0,
                 "source": h.source, "section": h.title, "origin": h.origin, "ranks": h.ranks,
                 "text": h.text, "body": h.body,
                 **{k: h.payload[k] for k in LOCATORS if k in h.payload}} for h in res.hits]
        return {"query": q, "mode": res.mode, "routed": res.routed,
                "route": self._route_dict(res.route, res.routed), "hits": hits, "took_ms": _ms(t0)}

    def scope(self, sources: list[str] | None) -> list[str]:
        """Turn collections ("Physics/") into the documents they hold. An empty one matches nothing, not everything."""
        if not any(s.endswith("/") for s in sources or ()):
            return list(sources or [])
        paths, out = self.library.paths(), set()
        for s in sources:
            out.update([p for p in paths if p.startswith(s)] or [s] if s.endswith("/") else [s])
        return sorted(out)

    # -- agent -----------------------------------------------------------------------------------
    def _inputs(self, q: str, length: str, sources: list[str] | None, topic: str = "") -> tuple[dict, str]:
        """What the agent is given, and the key its answer is saved under."""
        scope = sorted(set(sources or []))
        key = q if length == "normal" and not scope else "\n".join([q, f"length={length}", *scope])
        return {"question": q, "topic": topic, "length": length, "sources": self.scope(scope)}, key

    def _saved_answer(self, question: str, fresh: bool) -> dict | None:
        saved = None if fresh else self.answers.get(question)
        if saved:
            METRICS.count("ahsr_answers_total", "Questions answered, by who wrote the answer.", writer="saved")
        return saved

    def _answered(self, question: str, out: dict, t0: float, generation: int, keep: bool = True) -> None:
        writer = out["answered_by"]
        METRICS.count("ahsr_answers_total", "Questions answered, by who wrote the answer.", writer=writer)
        METRICS.observe("ahsr_answer_seconds", "Time to answer a question.", time.perf_counter() - t0)
        if keep and writer != "offline":                          # quoting is free, and a model may be available next time
            self.answers.put(question, out, generation)

    def ask(self, question: str, fresh: bool = False, length: str = "normal", sources: list[str] | None = None) -> dict:
        q = self.clean_text(question, "question")
        t0, generation = time.perf_counter(), self.answers.generation
        inputs, key = self._inputs(q, length, sources)
        out = self._saved_answer(key, fresh)
        cached = out is not None
        try:
            if not cached:
                out = self.c.agent.invoke(inputs)
                self._answered(key, out, t0, generation)
        except Exception as e:
            log.exception("agent failed")
            raise Unavailable("The agent could not complete this question. Try again.") from e
        return {"question": q, "answer": out["answer"], "citations": out["citations"],
                "sub_queries": out["sub_queries"], "trace": out["trace"], "research": out["research"],
                "took_ms": _ms(t0), "llm_mode": out["answered_by"], "cached": cached}

    def ask_events(self, question: str, fresh: bool = False, topic: str = "", length: str = "normal",
                   sources: list[str] | None = None) -> Iterator[dict]:
        """Yield ``{"event", "data"}`` dicts as the graph progresses. Failures become an ``error`` event."""
        q = self.clean_text(question, "question")
        t0, generation = time.perf_counter(), self.answers.generation
        yield {"event": "start", "data": {"question": q, "llm_mode": self.c.llm.mode}}
        inputs, key = self._inputs(q, length, sources, topic)
        saved = None if topic else self._saved_answer(key, fresh)      # a follow-up means little without its topic
        if saved:
            yield {"event": "decompose", "data": {"sub_queries": saved["sub_queries"], "trace": saved["trace"]}}
            for r in saved["research"]:
                yield {"event": "research", "data": r}
            yield {"event": "synthesize", "data": {
                "answer": saved["answer"], "citations": saved["citations"], "research": saved["research"],
                "took_ms": _ms(t0), "llm_mode": saved["answered_by"], "cached": True}}
            yield {"event": "done", "data": {"took_ms": _ms(t0)}}
            return
        plan: dict = {}
        try:
            for update in self.c.agent.stream(inputs, stream_mode="updates"):
                for node, payload in update.items():
                    for p in (payload if isinstance(payload, list) else [payload]):
                        if not isinstance(p, dict):
                            continue
                        if node == "decompose":
                            plan = {"sub_queries": p["sub_queries"], "trace": p["trace"]}
                            yield {"event": "decompose", "data": {"sub_queries": p["sub_queries"], "trace": p["trace"]}}
                        elif node == "research":
                            for r in p["results"]:
                                yield {"event": "research", "data": summarize_result(r)}
                        elif node == "synthesize":
                            self._answered(key, {**plan, **{k: p[k] for k in ("answer", "citations", "research", "answered_by")}},
                                           t0, generation, keep=not topic)
                            yield {"event": "synthesize", "data": {
                                "answer": p["answer"], "citations": p["citations"], "research": p["research"],
                                "took_ms": _ms(t0), "llm_mode": p["answered_by"], "cached": False}}
            yield {"event": "done", "data": {"took_ms": _ms(t0)}}
        except Exception:
            log.exception("agent stream failed")
            yield {"event": "error", "data": {"code": "agent_failed",
                                              "message": "The agent hit an unexpected error. Try again."}}

    # -- conversations ---------------------------------------------------------------------------
    def _owner(self, client_id: str | None) -> tuple[HistoryStore, str]:
        if self.history is None:
            raise NotFound("Saved conversations are turned off on this server.", code="history_disabled")
        if not client_id or not _CLIENT_ID.fullmatch(client_id):
            raise BadRequest("Send a random id of 16 to 64 letters, digits or dashes as X-Client-Id.", code="client_id_required")
        return self.history, owner_of(client_id)

    def chat_events(self, question: str, client_id: str | None, conversation_id: str = "new", fresh: bool = False,
                    length: str = "normal", sources: list[str] | None = None) -> Iterator[dict]:
        """Like ``ask_events``, but remembers the exchange and understands follow-ups. Checks run before the
        first event, so a bad request still gets a proper status code."""
        q = self.clean_text(question, "question")
        store, owner = self._owner(client_id)
        topic, cid = "", new_id()
        if conversation_id != "new":
            topic, cid = self._topic(self.conversation(client_id, conversation_id)), conversation_id
        return self._chat(store, owner, cid, q, self.ask_events(q, fresh, topic, length, sources), sorted(set(sources or [])))

    @staticmethod
    def _topic(conversation: dict) -> str:
        last = conversation["turns"][-1] if conversation["turns"] else None
        return "; ".join(last["sub_queries"] or [last["question"]])[:300] if last else ""

    def _chat(self, store: HistoryStore, owner: str, cid: str, q: str, events: Iterator[dict], sources: list[str]) -> Iterator[dict]:
        subs: list[str] = []
        for ev in events:
            data = ev["data"]
            if ev["event"] == "start":
                data["conversation_id"] = cid
            elif ev["event"] == "decompose":
                subs = data["sub_queries"]
            elif ev["event"] == "synthesize":
                data["turn_id"] = None
                try:
                    data["turn_id"] = store.add_turn(owner, cid, q, {**data, "sub_queries": subs, "sources": sources}, data["llm_mode"], data["took_ms"])
                except Exception:                        # the answer matters more than its record
                    log.exception("could not save the conversation")
            yield ev

    def conversations(self, client_id: str | None) -> dict:
        store, owner = self._owner(client_id)
        return {"conversations": store.list(owner)}

    def conversation(self, client_id: str | None, cid: str) -> dict:
        store, owner = self._owner(client_id)
        found = store.get(owner, cid)
        if found is None:
            raise NotFound("That conversation doesn’t exist any more.", code="conversation_not_found")
        return found

    def rename_conversation(self, client_id: str | None, cid: str, title: str) -> dict:
        store, owner = self._owner(client_id)
        title = " ".join(title.split())[:120]
        if not title:
            raise BadRequest("The title is empty.", code="empty_title")
        if not store.rename(owner, cid, title):
            raise NotFound("That conversation doesn’t exist any more.", code="conversation_not_found")
        return {"id": cid, "title": title}

    def pin_conversation(self, client_id: str | None, cid: str, pinned: bool) -> dict:
        store, owner = self._owner(client_id)
        if not store.pin(owner, cid, pinned):
            raise NotFound("That conversation doesn’t exist any more.", code="conversation_not_found")
        return {"id": cid, "pinned": pinned}

    def delete_conversations(self, client_id: str | None, cid: str | None = None) -> dict:
        store, owner = self._owner(client_id)
        n = store.delete(owner, cid)
        if cid and not n:
            raise NotFound("That conversation doesn’t exist any more.", code="conversation_not_found")
        return {"deleted": n}

    def rate(self, client_id: str | None, turn_id: str, rating: int) -> dict:
        store, owner = self._owner(client_id)
        if not store.rate(owner, turn_id, rating):
            raise NotFound("That answer doesn’t exist any more.", code="turn_not_found")
        return {"id": turn_id, "rating": rating}

    def insights(self, client_id: str | None, days: int) -> dict:
        store, owner = self._owner(client_id)
        return store.insights(owner, days)

    # -- knowledge map ---------------------------------------------------------------------------
    def _knowledge_map(self) -> KnowledgeMap:
        with self._map_lock:
            if self._map is None:
                generation = self.answers.generation
                try:
                    rows, vectors = self.c.store.dense_vectors(MAX_POINTS)
                    total = self.c.store.count()
                except Exception as e:
                    log.exception("reading vectors for the map failed")
                    raise Unavailable("The map is temporarily unavailable. Check the vector store.") from e
                points = [{"id": r["id"], "source": r.get("source", ""), "section": str(r.get("section") or ""),
                           "text": str(r.get("text", ""))[:400]} for r in rows]
                built = KnowledgeMap(points, vectors, total)
                if generation != self.answers.generation:
                    return built                         # documents changed meanwhile: don't keep an old picture
                self._map = built
            return self._map

    def knowledge_map(self) -> dict:
        return self._knowledge_map().as_dict()

    def locate(self, query: str) -> dict:
        q = self.clean_text(query)
        hits = self.search(q, top_k=5, mode="dense")["hits"]
        x, y = self._knowledge_map().locate(self.c.dense.encode([q], is_query=True)[0])
        return {"query": q, "x": x, "y": y, "hits": [{k: h[k] for k in ("id", "source", "section", "score")} for h in hits]}

    @staticmethod
    def sse(ev: dict) -> str:
        return f"event: {ev['event']}\ndata: {json.dumps(ev['data'], default=str, ensure_ascii=False)}\n\n"

    def suggestions(self) -> dict:
        sig = tuple((i.path, i.bytes, i.modified) for i in self.library.list())
        if self._suggestions and self._suggestions[0] == sig:
            return {"suggestions": self._suggestions[1]}
        root = Path(self.s.docs_dir)
        items = suggest_queries(load_chunks(root)) if root.is_dir() else []
        self._suggestions = (sig, items)
        return {"suggestions": items}

    # -- documents -------------------------------------------------------------------------------
    def _indexed(self) -> dict[str, set[str]]:
        try:
            return self.c.store.ids_by_source()
        except Exception:
            log.warning("could not read the index inventory", exc_info=True)
            return {}

    def list_documents(self) -> dict:
        uploads = self.uploads.list()              # before the index: a job seen as done is then fully visible below
        indexed = self._indexed()
        docs, total_chunks, total_indexed = [], 0, 0
        for info in self.library.list():
            have, error = indexed.get(info.path, set()), None
            try:
                wanted = {c.id for c in file_chunks(self.library.root, info.path)}
            except ExtractionError as e:
                wanted, error = set(), str(e)
            total_chunks += len(wanted)
            total_indexed += len(have & wanted)
            docs.append({"path": info.path, "title": info.title, "bytes": info.bytes, "modified": info.modified,
                         "format": info.format, "error": error, "collection": collection_of(info.path),
                         "chunks": len(wanted), "indexed": len(have & wanted), "in_sync": error is None and have == wanted})
        orphans = sorted(set(indexed) - {d["path"] for d in docs})
        names = [d["collection"] for d in docs if d["collection"]]
        return {"documents": docs, "orphaned": orphans,
                "collections": [{"name": n, "documents": names.count(n)} for n in sorted(set(names), key=str.lower)], "read_only": self.s.read_only,
                "uploads": uploads,
                "totals": {"documents": len(docs), "chunks": total_chunks, "indexed": total_indexed}}

    def get_document(self, path: str) -> dict:
        info = self.library.stat(path)
        editable = info.path.lower().endswith(".md")
        try:
            chunks, error = file_chunks(self.library.root, info.path), None
        except ExtractionError as e:
            chunks, error = [], str(e)
        have = self._indexed().get(info.path, set())
        return {"path": info.path, "title": info.title, "bytes": info.bytes, "modified": info.modified,
                "format": info.format, "editable": editable, "collection": collection_of(info.path), "url": self._web_address(path, info.format), "error": error,
                "markdown": self.library.read(path) if editable else "",
                "in_sync": error is None and have == {c.id for c in chunks},
                "chunks": [{"id": c.id, "section": c.metadata["section"],
                            "body": c.text[len(c.metadata["section"]):].lstrip("\n"), "chars": c.metadata["chars"],
                            **{k: c.metadata[k] for k in LOCATORS if k in c.metadata}}
                           for c in chunks]}

    def _web_address(self, path: str, fmt: str) -> str | None:
        """Where a document saved from a link came from."""
        found = weblink.SOURCE_LINE.search(self.library.read(path)[:3000]) if fmt == "markdown" else None
        return found.group(1) if found else None

    def source(self, path: str, passage: str = "", page: int | None = None, around: int = 2) -> dict:
        """Where a citation comes from: the PDF page with the passage marked, or the passage between its neighbours."""
        info = self.library.stat(path)
        try:
            chunks = file_chunks(self.library.root, info.path)
            at = next((i for i, c in enumerate(chunks) if c.id == passage), None)
            hit = chunks[at] if at is not None else None
            out = {"path": info.path, "title": info.title, "format": info.format, "found": hit is not None,
                   "section": hit.metadata["section"] if hit else "", "url": self._web_address(path, info.format), "page": None, "passages": []}
            if info.format == "pdf":
                home = hit.metadata["page_number"] if hit else None
                page = page or home or 1
                out["page"] = {**render_page(self.library.root / info.path, page, self._body(hit) if page == home else ""), "home": home}
                return out
        except ExtractionError as e:
            raise BadRequest(str(e), code="unreadable_document") from e
        near = range(max(0, at - around), min(len(chunks), at + around + 1)) if hit else range(min(len(chunks), 2 * around + 1))
        out["passages"] = [{"id": chunks[i].id, "section": chunks[i].metadata["section"], "body": self._body(chunks[i]), "hit": i == at} for i in near]
        return out

    @staticmethod
    def _body(chunk) -> str:
        return chunk.text[len(chunk.metadata["section"]):].lstrip("\n")

    def _locked_index(self):
        if not self._index_lock.acquire(blocking=False):
            raise Conflict("The index is being updated. Try again in a moment.", code="index_busy")

    def put_document(self, path: str, content: str) -> dict:
        self._writable()
        rel = normalize_doc_path(path)
        self._locked_index()
        try:
            created = self.library.write(rel, content)
            try:
                added, removed = sync_document(self.c.store, self.c.dense, self.c.sparse, self.s.docs_dir, rel, content)
            except Exception as e:
                log.exception("indexing %s failed", rel)
                raise Unavailable("The document was saved but could not be indexed. Use Re-index to retry.",
                                  code="index_failed") from e
        finally:
            self._documents_changed()
            self._index_lock.release()
        return {"path": rel, "created": created, "added": added, "removed": removed,
                "chunks": len(chunk_markdown(content, rel))}

    # -- collections -----------------------------------------------------------------------------
    def _in_collection(self, name: str, collection: str) -> str:
        """Path of a file inside a collection, reusing an existing folder whatever its capitals."""
        collection = " ".join((collection or "").split())
        if not collection:
            return name
        if "/" in collection:
            raise BadRequest("A collection name can’t contain a slash.", code="invalid_collection")
        known = {c.lower(): c for c in map(collection_of, self.library.paths()) if c}
        return normalize_doc_path(f"{known.get(collection.lower(), collection)}/{name}", SUPPORTED)

    def move_document(self, path: str, collection: str) -> dict:
        """Put a document into a collection, or out of any ("")."""
        self._writable()
        rel = normalize_doc_path(path, SUPPORTED)
        to = self._in_collection(rel.rsplit("/", 1)[-1], collection)
        if to == rel:
            return {"path": rel, "moved": False}
        self._locked_index()
        try:
            self.library.move(rel, to)
            try:
                chunks = file_chunks(self.library.root, to)
            except ExtractionError:
                chunks = []
            try:
                if self.c.store.relocate(rel, chunks):           # some passages were not indexed yet
                    sync_chunks(self.c.store, self.c.dense, self.c.sparse, to, chunks)
                remove_document(self.c.store, rel)
            except Exception as e:
                log.exception("re-indexing %s as %s failed", rel, to)
                raise Unavailable("The document was moved but search isn’t up to date. Use Re-index to fix it.", code="index_failed") from e
            if self.history:
                self.history.document_moved(rel, to)
        finally:
            self._documents_changed()
            self._index_lock.release()
        return {"path": to, "moved": True}

    def add_link(self, url: str, collection: str = "") -> dict:
        """Save a public web page as a document. Adding the same address again updates it."""
        self._writable()
        page = weblink.fetch(url, self.s.max_upload_bytes)
        rel, n = self._in_collection(upload_path(page.name), collection), 1
        stem, _, ext = rel.rpartition(".")
        while (self.library.root / rel).exists() and not (ext == "md" and self._web_address(rel, "markdown") == page.url):
            n += 1
            rel = f"{stem}-{n}.{ext}"
        receiver = self.open_upload()
        try:
            self._check_upload_size(len(page.data))
            receiver.write(page.data)
            digest = receiver.close()
        except BaseException:
            receiver.abort()
            raise
        return self.finish_upload(receiver.path, rel, receiver.size, digest, replace=True)

    # -- uploads ---------------------------------------------------------------------------------
    def begin_upload(self, filename: str, replace: bool = False, size: int | None = None, collection: str = "") -> str:
        """Everything that can be refused before a single byte is accepted. Returns the library path."""
        self._writable()
        rel = self._in_collection(upload_path(filename), collection)
        self._check_upload_size(size or 0)
        if (self.library.root / rel).exists():
            if not replace:
                raise Conflict(f"{rel} already exists in the library.", code="document_exists")
        else:
            self.library.check_room()
        return rel

    def _check_upload_size(self, size: int) -> None:
        if size > self.s.max_upload_bytes:
            raise PayloadTooLarge(f"Files can be at most {self.s.max_upload_bytes / 1048576:.0f} MB.", code="document_too_large")

    def open_upload(self) -> "UploadReceiver":
        return UploadReceiver(self)

    def finish_upload(self, temp: Path, rel: str, size: int, sha256: str, replace: bool = False) -> dict:
        """Check a received file and queue it. ``temp`` is always consumed."""
        try:
            if not size:
                raise BadRequest("The file is empty.", code="empty_document")
            try:
                check_signature(temp, format_of(rel))
            except ExtractionError as e:
                raise BadRequest(str(e), code="invalid_content") from e
            existing = self.uploads.duplicate_of(sha256, size)
            if existing:
                temp.unlink(missing_ok=True)
                return {"duplicate": True, "path": existing, "job": None}
            job = self.uploads.submit(temp, UploadJob(rel, size, sha256, replace))
            return {"duplicate": False, "path": rel, "job": job.public()}
        except BaseException:
            temp.unlink(missing_ok=True)
            raise

    def upload_status(self, job_id: str) -> dict:
        job = self.uploads.get(job_id)
        if job is None:
            raise NotFound("No such upload. The server may have restarted since.", code="upload_not_found")
        return job.public()

    def delete_document(self, path: str) -> dict:
        self._writable()
        rel = normalize_doc_path(path, SUPPORTED)
        self._locked_index()
        try:
            self.library.delete(rel)
            removed = remove_document(self.c.store, rel)
        finally:
            self._documents_changed()
            self._index_lock.release()
        return {"path": rel, "removed_chunks": removed}

    def reindex(self, full: bool = False) -> dict:
        self._writable()
        self._locked_index()
        try:
            try:
                rep = sync_directory(self.c.store, self.c.dense, self.c.sparse, self.s.docs_dir, full=full)
            except FileNotFoundError as e:
                raise NotFound(str(e), code="docs_dir_missing") from e
        finally:
            self._documents_changed()
            self._index_lock.release()
        return {**rep.as_dict(), "ingested_chunks": rep.chunks, "docs_dir": self.s.docs_dir}

    # -- evaluation ------------------------------------------------------------------------------
    def tests(self, client_id: str | None) -> dict:
        store, owner = self._owner(client_id)
        have = set(self.library.paths())
        return {"tests": [{**t, "missing": [p for p in t["relevant"] if p not in have]} for t in store.tests(owner)]}

    def save_test(self, client_id: str | None, question: str, relevant: list[str]) -> dict:
        """Remember which documents should answer a question, so search can be measured on real ones."""
        store, owner = self._owner(client_id)
        q = " ".join(self.clean_text(question, "question").split())
        relevant = sorted(set(relevant))
        unknown = [p for p in relevant if p not in set(self.library.paths())]
        if unknown or not relevant:
            raise BadRequest(f"No document named {unknown[0]!r}." if unknown else "Choose at least one document.", code="unknown_document")
        kind = ("multi" if len(OfflineLLM().decompose(q, 4)) > 1 else
                "identifier" if self.c.router.route(q).label == "identifier" else "concept")
        saved = store.save_test(owner, q, relevant, kind, MAX_TESTS)
        if saved is None:
            raise Conflict(f"The list is limited to {MAX_TESTS} questions. Remove some first.", code="tests_full")
        return saved

    def delete_test(self, client_id: str | None, test_id: str) -> dict:
        store, owner = self._owner(client_id)
        if not store.delete_test(owner, test_id):
            raise NotFound("That question isn’t in the list any more.", code="test_not_found")
        return {"id": test_id, "deleted": True}

    def _eval_queries(self, which: str, client_id: str | None) -> list[dict]:
        if which == "mine":
            store, owner = self._owner(client_id)
            return [{"query": t["question"], "relevant": t["relevant"], "type": t["type"]} for t in reversed(store.tests(owner))]
        path = Path(self.s.eval_file)
        if not path.is_file():
            raise NotFound(f"No evaluation set found at {self.s.eval_file}.", code="eval_set_missing")
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def evaluate(self, k: int = 5, which: str = "samples", client_id: str | None = None) -> dict:
        if not self._eval_lock.acquire(blocking=False):
            raise Conflict("An evaluation is already running.", code="eval_busy")
        try:
            listed, have = self._eval_queries(which, client_id), set(self.library.paths())
            queries = [q for q in listed if all(p in have for p in q["relevant"])]      # its document was deleted: nothing to find
            if not queries:
                raise NotFound("None of the questions can be used: their documents aren’t in the library." if listed else
                               "There are no questions yet.", code="eval_set_empty")
            t0 = time.perf_counter()
            rep = evaluate_detailed(self.c.retriever, queries, k)
        except (ValueError, KeyError) as e:
            raise BadRequest(f"The evaluation set is malformed: {e}", code="eval_set_invalid") from e
        finally:
            self._eval_lock.release()
        return {**rep, "set": which, "n": len(queries), "skipped": len(listed) - len(queries), "demo_mode": self.s.demo_mode, "took_ms": _ms(t0)}


class UploadReceiver:
    """Writes an incoming body to a temporary file, enforcing the size limit as bytes arrive."""

    def __init__(self, svc: SearchService):
        self._svc, self.path = svc, svc.library.new_temp()
        self._fh, self._hash, self.size = self.path.open("wb"), hashlib.sha256(), 0

    def write(self, block: bytes) -> None:
        self.size += len(block)
        self._svc._check_upload_size(self.size)
        self._hash.update(block)
        self._fh.write(block)

    def close(self) -> str:
        self._fh.close()
        return self._hash.hexdigest()

    def abort(self) -> None:
        self._fh.close()
        self.path.unlink(missing_ok=True)


@lru_cache(maxsize=1)
def get_service() -> SearchService:
    return SearchService(get_container())
