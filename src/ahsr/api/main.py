"""FastAPI adapter over ``SearchService``.

Retrieval:   POST /search  /route          Agent:  POST /ask  /ask/stream (SSE)
Library:     GET /documents, GET|PUT|DELETE /documents/{path}, POST /documents/move /uploads /links /ingest, GET /uploads/{id} /source
Chats:       GET|DELETE /conversations, GET|PATCH|DELETE /conversations/{id}, POST /turns/{id}/rating
Figures:     GET /insights   GET /map   POST /map/locate
Testing:     GET|POST /tests, DELETE /tests/{id}, POST /eval
Operations:  GET /health /metrics  POST /warmup    UI:  GET /  (static, served from ahsr/web)

Every error is returned as ``{"error": {"code", "message", "request_id"}}``.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from ahsr import __version__
from ahsr.config import get_settings
from ahsr.errors import BadRequest, RateLimited, ServiceError, Unauthorized
from ahsr.metrics import METRICS
from ahsr.ratelimit import TokenBucketLimiter
from ahsr.service import SearchService, get_service

log = logging.getLogger("ahsr.api")
_settings = get_settings()
logging.basicConfig(level=_settings.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s %(message)s")

_limiter: TokenBucketLimiter | None = None
_REQUEST_ID = re.compile(r"[^\w.\-]")
_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")
_CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
        "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


@asynccontextmanager
async def lifespan(app: FastAPI):
    svc = get_service()              # connect to Qdrant, sync the index at startup
    yield
    svc.close()
    get_service.cache_clear()


app = FastAPI(title="Retrievix", version=__version__, lifespan=lifespan)

if _settings.cors_origins:
    app.add_middleware(CORSMiddleware, allow_origins=_settings.cors_origins, allow_methods=["*"],
                       allow_headers=["*"], expose_headers=["X-Request-Id", "Retry-After"])


# --------------------------------------------------------------------------------------- guards ----
def _limiter_for(per_minute: int) -> TokenBucketLimiter:
    global _limiter
    if _limiter is None or _limiter.per_minute != per_minute:
        _limiter = TokenBucketLimiter(per_minute)
    return _limiter


def _client_id(request: Request, api_key: str | None, trust_proxy: bool) -> str:
    if api_key:
        return "key:" + hashlib.sha256(api_key.encode()).hexdigest()[:16]
    if trust_proxy and (fwd := request.headers.get("x-forwarded-for")):
        return "ip:" + fwd.split(",")[0].strip()
    return "ip:" + (request.client.host if request.client else "unknown")


def guard(cost: float = 1.0):
    """Dependency: rate-limit first (so failed auth attempts are throttled too), then check the API key."""
    def dependency(request: Request, x_api_key: str | None = Header(default=None),
                   svc: SearchService = Depends(get_service)):
        s = svc.s
        ok, retry = _limiter_for(s.rate_limit_per_min).check(_client_id(request, x_api_key, s.trust_proxy), cost)
        if not ok:
            raise RateLimited(retry)
        if s.api_key and not (x_api_key and hmac.compare_digest(x_api_key.encode(), s.api_key.encode())):
            raise Unauthorized("A valid API key is required.", code="invalid_api_key")
    return Depends(dependency)


# ------------------------------------------------------------------------------------- schemas ----
_SCOPE = "Only look in these documents, or in a collection: 'Physics/'. Empty: everywhere."


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=20_000)
    top_k: int = Field(5, ge=1, le=50)
    mode: Literal["hybrid", "hybrid_flat", "hybrid_server", "dense", "sparse"] = "hybrid"
    sources: list[str] = Field([], max_length=50, description=_SCOPE)


class RouteRequest(BaseModel):
    query: str = Field(min_length=1, max_length=20_000)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=20_000)
    fresh: bool = Field(False, description="Write a new answer even if a saved one exists.")
    length: Literal["short", "normal", "detailed"] = "normal"
    sources: list[str] = Field([], max_length=50, description=_SCOPE)
    conversation_id: str | None = Field(None, max_length=64, description=(
        "/ask/stream only: 'new' or a conversation's id. Saves the exchange and allows follow-ups. Needs X-Client-Id."))


class ConversationBody(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=400)
    pinned: bool | None = None


class RatingBody(BaseModel):
    rating: Literal[-1, 0, 1]


class DocumentBody(BaseModel):
    content: str = Field(max_length=5_000_000)


class EvalRequest(BaseModel):
    k: int = Field(5, ge=1, le=20)
    set: Literal["samples", "mine"] = Field("samples", description="'mine' uses the questions saved by this X-Client-Id.")


class TestBody(BaseModel):
    question: str = Field(min_length=1, max_length=20_000)
    relevant: list[str] = Field(min_length=1, max_length=10, description="Documents that hold the answer.")


class MoveBody(BaseModel):
    path: str = Field(min_length=1, max_length=400)
    collection: str = Field("", max_length=80, description="Empty: take it out of its collection.")


class LinkBody(BaseModel):
    url: str = Field(min_length=1, max_length=2000)
    collection: str = Field("", max_length=80)


# ------------------------------------------------------------------------------------ plumbing ----
def _error(request: Request, status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    rid = getattr(request.state, "request_id", None)
    return JSONResponse({"error": {"code": code, "message": message, "request_id": rid}},
                        status_code=status, headers=headers)


@app.exception_handler(ServiceError)
async def _service_error(request: Request, exc: ServiceError):
    return _error(request, exc.status, exc.code, exc.message, exc.headers)


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    parts = []
    for e in exc.errors():
        where = ".".join(str(x) for x in e.get("loc", ())[1:])
        parts.append(f"{where}: {e.get('msg')}" if where else str(e.get("msg")))
    return _error(request, 422, "invalid_request", "; ".join(parts) or "Invalid request.")


@app.exception_handler(StarletteHTTPException)
async def _http_error(request: Request, exc: StarletteHTTPException):
    codes = {404: "not_found", 405: "method_not_allowed"}
    return _error(request, exc.status_code, codes.get(exc.status_code, "http_error"), str(exc.detail))


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return _error(request, 500, "internal_error", "Something went wrong on the server.")


def _record(request: Request, status: int, seconds: float) -> None:
    """Label by route template, never by raw path, so callers can't create unlimited series."""
    path = getattr(request.scope.get("route"), "path", "") or "other"
    method = request.method if request.method in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS") else "other"
    METRICS.count("ahsr_http_requests_total", "HTTP requests.", method=method, path=path, status=str(status))
    METRICS.observe("ahsr_http_request_seconds", "Time until a response starts.", seconds, path=path)


@app.middleware("http")
async def _middleware(request: Request, call_next):
    rid = _REQUEST_ID.sub("", request.headers.get("x-request-id", ""))[:64] or uuid.uuid4().hex[:12]
    request.state.request_id = rid
    t0 = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        _record(request, 500, time.perf_counter() - t0)
        raise
    _record(request, response.status_code, time.perf_counter() - t0)
    ctype = response.headers.get("content-type", "")
    response.headers["X-Request-Id"] = rid
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if ctype.startswith("application/json"):
        response.headers["Cache-Control"] = "no-store"
    elif request.url.path.startswith("/assets/") and response.status_code in (200, 304):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"      # the address changes with the content
    elif ctype.startswith("font/") or request.url.path.startswith("/fonts/"):
        response.headers["Cache-Control"] = "public, max-age=604800"
    else:                                                # revalidate, so an update never mixes old and new UI files
        response.headers.setdefault("Cache-Control", "no-cache")
    if ctype.startswith("text/html") and not request.url.path.startswith(_DOCS_PATHS):
        response.headers["Content-Security-Policy"] = _CSP
    log.info("%s %s -> %d %dms rid=%s", request.method, request.url.path, response.status_code,
             (time.perf_counter() - t0) * 1000, rid)
    return response


# -------------------------------------------------------------------------------------- routes ----
@app.get("/health", tags=["operations"])
def health(svc: SearchService = Depends(get_service)):
    info = {**svc.health(), "ui_build": ui_build()}
    return JSONResponse(info, status_code=200 if info["status"] == "ok" else 503)


@app.get("/metrics", tags=["operations"], dependencies=[guard(0.25)], response_class=PlainTextResponse)
def metrics(svc: SearchService = Depends(get_service)):
    return PlainTextResponse(svc.metrics(), media_type="text/plain; version=0.0.4")


@app.post("/warmup", tags=["operations"], status_code=202, dependencies=[guard(0.5)])
def warmup(svc: SearchService = Depends(get_service)):
    return svc.warm_up()


@app.get("/suggestions", tags=["retrieval"], dependencies=[guard(1)])
def suggestions(svc: SearchService = Depends(get_service)):
    return svc.suggestions()


@app.post("/route", tags=["retrieval"], dependencies=[guard(0.25)])
def route(req: RouteRequest, svc: SearchService = Depends(get_service)):
    return svc.route(req.query)


@app.post("/search", tags=["retrieval"], dependencies=[guard(1)])
def search(req: SearchRequest, svc: SearchService = Depends(get_service)):
    return svc.search(req.query, req.top_k, req.mode, req.sources)


@app.post("/ask", tags=["agent"], dependencies=[guard(5)])
def ask(req: AskRequest, svc: SearchService = Depends(get_service)):
    return svc.ask(req.question, req.fresh, req.length, req.sources)


@app.post("/ask/stream", tags=["agent"], dependencies=[guard(5)])
def ask_stream(req: AskRequest, svc: SearchService = Depends(get_service), x_client_id: str | None = Header(default=None)):
    svc.clean_text(req.question, "question")             # fail fast with a proper 400, before streaming starts
    stream = (svc.chat_events(req.question, x_client_id, req.conversation_id, req.fresh, req.length, req.sources)
              if req.conversation_id else svc.ask_events(req.question, req.fresh, "", req.length, req.sources))

    def events():
        for ev in stream:
            yield svc.sse(ev)
    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/conversations", tags=["chats"], dependencies=[guard(0.5)])
def list_conversations(svc: SearchService = Depends(get_service), x_client_id: str | None = Header(default=None)):
    return svc.conversations(x_client_id)


@app.delete("/conversations", tags=["chats"], dependencies=[guard(1)])
def clear_conversations(svc: SearchService = Depends(get_service), x_client_id: str | None = Header(default=None)):
    return svc.delete_conversations(x_client_id)


@app.get("/conversations/{cid}", tags=["chats"], dependencies=[guard(0.5)])
def get_conversation(cid: str, svc: SearchService = Depends(get_service), x_client_id: str | None = Header(default=None)):
    return svc.conversation(x_client_id, cid)


@app.patch("/conversations/{cid}", tags=["chats"], dependencies=[guard(1)])
def update_conversation(cid: str, body: ConversationBody, svc: SearchService = Depends(get_service),
                        x_client_id: str | None = Header(default=None)):
    if body.title is None and body.pinned is None:
        raise BadRequest("Send a title, pinned, or both.", code="nothing_to_change")
    out = {"id": cid}
    if body.title is not None:
        out.update(svc.rename_conversation(x_client_id, cid, body.title))
    if body.pinned is not None:
        out.update(svc.pin_conversation(x_client_id, cid, body.pinned))
    return out


@app.delete("/conversations/{cid}", tags=["chats"], dependencies=[guard(1)])
def delete_conversation(cid: str, svc: SearchService = Depends(get_service), x_client_id: str | None = Header(default=None)):
    return svc.delete_conversations(x_client_id, cid)


@app.post("/turns/{turn_id}/rating", tags=["chats"], dependencies=[guard(0.5)])
def rate_answer(turn_id: str, body: RatingBody, svc: SearchService = Depends(get_service),
                x_client_id: str | None = Header(default=None)):
    return svc.rate(x_client_id, turn_id, body.rating)


@app.get("/insights", tags=["figures"], dependencies=[guard(1)])
def insights(days: int = Query(30, ge=1, le=365), svc: SearchService = Depends(get_service),
             x_client_id: str | None = Header(default=None)):
    return svc.insights(x_client_id, days)


@app.get("/map", tags=["figures"], dependencies=[guard(2)])
def knowledge_map(svc: SearchService = Depends(get_service)):
    return svc.knowledge_map()


@app.post("/map/locate", tags=["figures"], dependencies=[guard(1)])
def locate(req: RouteRequest, svc: SearchService = Depends(get_service)):
    return svc.locate(req.query)


@app.get("/documents", tags=["library"], dependencies=[guard(1)])
def list_documents(svc: SearchService = Depends(get_service)):
    return svc.list_documents()


@app.get("/documents/{path:path}", tags=["library"], dependencies=[guard(1)])
def get_document(path: str, svc: SearchService = Depends(get_service)):
    return svc.get_document(path)


@app.put("/documents/{path:path}", tags=["library"], dependencies=[guard(5)])
def put_document(path: str, body: DocumentBody, svc: SearchService = Depends(get_service)):
    return svc.put_document(path, body.content)


@app.delete("/documents/{path:path}", tags=["library"], dependencies=[guard(5)])
def delete_document(path: str, svc: SearchService = Depends(get_service)):
    return svc.delete_document(path)


@app.post("/documents/move", tags=["library"], dependencies=[guard(5)])
def move_document(body: MoveBody, svc: SearchService = Depends(get_service)):
    return svc.move_document(body.path, body.collection)


@app.get("/source", tags=["library"], dependencies=[guard(1)])
def source(path: str = Query(min_length=1, max_length=400), passage: str = Query("", max_length=64),
           page: int | None = Query(None, ge=1), svc: SearchService = Depends(get_service)):
    """A document around one passage. For a PDF: the page as an image, and where the passage is on it."""
    return svc.source(path, passage, page)


@app.post("/links", tags=["library"], status_code=202, dependencies=[guard(5)])
def add_link(body: LinkBody, svc: SearchService = Depends(get_service)):
    out = svc.add_link(body.url, body.collection)
    return JSONResponse(out, status_code=200 if out["duplicate"] else 202)


@app.post("/uploads", tags=["library"], status_code=202, dependencies=[guard(5)], openapi_extra={
    "requestBody": {"required": True, "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}}})
async def upload(request: Request, name: str = Query(min_length=1, max_length=400), replace: bool = False,
                 collection: str = Query("", max_length=80), svc: SearchService = Depends(get_service)):
    """The request body is the file itself. Reading it here, after the guard, means a caller without a key
    or over the size limit is refused before the body is stored."""
    declared = request.headers.get("content-length", "")
    rel = await run_in_threadpool(svc.begin_upload, name, replace, int(declared) if declared.isdigit() else None, collection)
    receiver = await run_in_threadpool(svc.open_upload)
    try:
        async for block in request.stream():
            await run_in_threadpool(receiver.write, block)
        digest = receiver.close()
    except BaseException:                                # too large, or the client went away
        receiver.abort()
        raise
    out = await run_in_threadpool(svc.finish_upload, receiver.path, rel, receiver.size, digest, replace)
    return JSONResponse(out, status_code=200 if out["duplicate"] else 202)


@app.get("/uploads/{job_id}", tags=["library"], dependencies=[guard(0.25)])
def upload_status(job_id: str, svc: SearchService = Depends(get_service)):
    return svc.upload_status(job_id)


@app.post("/ingest", tags=["library"], dependencies=[guard(20)])
def ingest(full: bool = False, svc: SearchService = Depends(get_service)):
    return svc.reindex(full=full)


@app.post("/eval", tags=["operations"], dependencies=[guard(20)])
def evaluate(req: EvalRequest | None = None, svc: SearchService = Depends(get_service), x_client_id: str | None = Header(default=None)):
    req = req or EvalRequest()
    return svc.evaluate(req.k, req.set, x_client_id)


@app.get("/tests", tags=["operations"], dependencies=[guard(0.5)])
def list_tests(svc: SearchService = Depends(get_service), x_client_id: str | None = Header(default=None)):
    return svc.tests(x_client_id)


@app.post("/tests", tags=["operations"], dependencies=[guard(1)])
def save_test(body: TestBody, svc: SearchService = Depends(get_service), x_client_id: str | None = Header(default=None)):
    return svc.save_test(x_client_id, body.question, body.relevant)


@app.delete("/tests/{test_id}", tags=["operations"], dependencies=[guard(1)])
def delete_test(test_id: str, svc: SearchService = Depends(get_service), x_client_id: str | None = Header(default=None)):
    return svc.delete_test(x_client_id, test_id)


# UI: mounted last so it never shadows an API route.
_WEB = Path(__file__).resolve().parent.parent / "web"


def ui_build() -> str:
    """Changes whenever any UI file does."""
    if not (_settings.serve_ui and _WEB.is_dir()):
        return ""
    files = sorted(p for p in _WEB.rglob("*") if p.suffix in (".js", ".css", ".html"))
    stats = ((p.relative_to(_WEB).as_posix(), p.stat()) for p in files)
    return hashlib.sha256("|".join(f"{n}:{s.st_size}:{s.st_mtime_ns}" for n, s in stats).encode()).hexdigest()[:12]


class BuildFiles(StaticFiles):
    """Serves /assets/<build>/js/main.js. Modules import each other by relative path, so one page can only ever
    load files of one build, whatever older copies a browser has kept. Any other build is a 404."""

    def get_path(self, scope) -> str:
        build, _, rest = super().get_path(scope).replace("\\", "/").partition("/")
        return rest if rest and hmac.compare_digest(build, ui_build()) else "no-such-build"


def index() -> HTMLResponse:
    page, base = (_WEB / "index.html").read_text(encoding="utf-8"), f"/assets/{ui_build()}"
    for kind in ("js", "css"):
        page = page.replace(f'="/{kind}/', f'="{base}/{kind}/')
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


if _settings.serve_ui and _WEB.is_dir():
    for _path in ("/", "/index.html"):
        app.add_api_route(_path, index, methods=["GET", "HEAD"], include_in_schema=False)
    app.mount("/assets", BuildFiles(directory=_WEB), name="assets")
    app.mount("/", StaticFiles(directory=_WEB, html=True), name="ui")
