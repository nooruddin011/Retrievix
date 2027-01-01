"""Features of 0.6.0: versioned UI files, questions about chosen documents, answer length, pins and warm-up."""
import re
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from ahsr.agent.llm import HostedLLM, OfflineLLM
from ahsr.api import main
from ahsr.history import HistoryStore

ME = "a" * 32
Q = "how do I cancel my subscription"


@pytest.fixture
def svc(make_service):
    s = make_service()
    yield s
    s.close()


@pytest.fixture
def client():
    with TestClient(main.app) as c:
        yield c


def final(events):
    return next(e["data"] for e in events if e["event"] == "synthesize")


# ---- a browser can never mix files of two releases -----------------------------------------------
def test_page_only_points_at_files_of_its_own_build(client):
    page = client.get("/")
    urls = re.findall(r'(?:src|href)="(/[^"]+\.(?:js|css))"', page.text)
    build = client.get("/health").json()["ui_build"]
    assert urls and all(u.startswith(f"/assets/{build}/") for u in urls)
    assert page.headers["cache-control"] == "no-store"
    for u in urls:
        r = client.get(u)
        assert r.status_code == 200 and "immutable" in r.headers["cache-control"]


def test_modules_import_each_other_by_relative_path():
    """An absolute import would leave the versioned address and could pick up an old cached copy."""
    for f in (main._WEB / "js").rglob("*.js"):
        for target in re.findall(r'^\s*import\b[^;]*?["\']([^"\']+)["\']', f.read_text(encoding="utf-8"), re.M):
            assert target.startswith("."), f"{f.name} imports {target}"
            assert (f.parent / target).resolve().is_file(), f"{f.name} imports a missing file: {target}"


def test_files_of_another_build_are_refused(client):
    r = client.get("/assets/000000000000/js/main.js")
    assert r.status_code == 404 and "immutable" not in r.headers.get("cache-control", "")
    assert client.get(f"/assets/{main.ui_build()}/..%2f..%2fconfig.py").status_code == 404


def test_build_changes_with_the_files(tmp_path, monkeypatch):
    (tmp_path / "a.js").write_text("1")
    monkeypatch.setattr(main, "_WEB", tmp_path)
    before = main.ui_build()
    (tmp_path / "a.js").write_text("12")
    assert main.ui_build() != before


# ---- asking about chosen documents ---------------------------------------------------------------
@pytest.mark.parametrize("mode", ["hybrid", "hybrid_flat", "hybrid_server", "dense", "sparse"])
def test_search_stays_inside_the_chosen_documents(svc, mode):
    hits = svc.search("API token", 10, mode, ["cli.md", "auth.md"])["hits"]
    assert hits and {h["source"] for h in hits} <= {"cli.md", "auth.md"}


def test_answers_cite_only_the_chosen_documents(svc):
    everywhere, only = svc.ask(Q), svc.ask(Q, sources=["errors.md"])
    assert "billing.md" in {c["source"] for c in everywhere["citations"]}
    assert {c["source"] for c in only["citations"]} <= {"errors.md"}


def test_scope_is_saved_with_the_chat(svc):
    ev = list(svc.chat_events(Q, ME, sources=["billing.md"]))
    turn = svc.conversation(ME, ev[0]["data"]["conversation_id"])["turns"][0]
    assert turn["sources"] == ["billing.md"]


def test_saved_answers_are_kept_apart_by_scope_and_length(svc):
    keys = {svc._inputs(Q, length, docs)[1] for length in ("short", "normal") for docs in (None, ["a.md"], ["b.md"])}
    assert len(keys) == 6
    assert svc._inputs(Q, "normal", ["b.md", "a.md"])[1] == svc._inputs(Q, "normal", ["a.md", "b.md", "a.md"])[1]


# ---- answer length -------------------------------------------------------------------------------
def test_quoted_answers_follow_the_length(svc):
    short, normal, detailed = (final(svc.ask_events("token", length=n))["answer"] for n in ("short", "normal", "detailed"))
    assert len(short) < len(normal) < len(detailed)
    assert short.count("\n- ") == 1


def test_hosted_model_is_told_the_length():
    class Chain:
        targets, seen = [type("T", (), {"name": "groq"})], []

        def complete(self, system, prompt, max_tokens, **_):
            self.seen.append((system, max_tokens))
            return "ok", "groq"
    llm, results = HostedLLM(Chain()), [{"sub_query": "q", "evidence": [{"n": 1, "source": "a.md", "text": "t"}]}]
    for n in ("short", "normal", "detailed"):
        llm.answer("q", results, n)
    (s, a), (m, b), (d, c) = Chain.seen
    assert a < b < c and "three sentences" in s and "three sentences" not in m and "thorough" in d
    assert OfflineLLM().answer("q", results)[1] == "offline"


def test_bad_length_is_refused(client):
    assert client.post("/ask", json={"question": Q, "length": "epic"}).status_code == 422


# ---- pins ----------------------------------------------------------------------------------------
def test_pinned_chats_come_first_and_outlive_the_limit(tmp_path):
    db = HistoryStore(str(tmp_path / "h.db"), max_conversations=2)
    answer = {"answer": "a", "citations": [], "research": []}
    for cid in ("one", "two"):
        db.add_turn("me", cid, cid, answer, "offline", 1)
    assert db.pin("me", "one", True) and not db.pin("someone else", "one", False)
    db.add_turn("me", "three", "three", answer, "offline", 1)
    assert [c["id"] for c in db.list("me")] == ["one", "three"]
    db.close()


def test_history_from_0_5_0_is_upgraded_in_place(tmp_path):
    path = tmp_path / "h.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE conversations (id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL)")
    old.execute("INSERT INTO conversations VALUES ('x', 'me', 'kept', 1, 1)")
    old.commit()
    old.close()
    for _ in range(2):                                   # opening it again must not try to upgrade twice
        db = HistoryStore(str(path))
        assert db.list("me")[0]["title"] == "kept" and db.list("me")[0]["pinned"] == 0
        db.close()


def test_pin_and_rename_over_http(client):
    h = {"X-Client-Id": ME}
    with client.stream("POST", "/ask/stream", json={"question": Q, "conversation_id": "new"}, headers=h) as r:
        r.read()
    cid = client.get("/conversations", headers=h).json()["conversations"][0]["id"]
    assert client.patch(f"/conversations/{cid}", json={"pinned": True, "title": "Mine"}, headers=h).json() == {"id": cid, "title": "Mine", "pinned": True}
    assert client.patch(f"/conversations/{cid}", json={}, headers=h).status_code == 400
    assert client.patch(f"/conversations/{cid}", json={"pinned": False}, headers={"X-Client-Id": "b" * 32}).status_code == 404


# ---- warm-up -------------------------------------------------------------------------------------
def test_warm_up_loads_the_models_once(svc, monkeypatch):
    calls = []
    real = svc.c.dense.encode
    monkeypatch.setattr(svc.c.dense, "encode", lambda *a, **k: calls.append(1) or real(*a, **k))
    svc.warm_up()
    for _ in range(100):
        if svc.warm:
            break
        time.sleep(.02)
    assert svc.warm_up() == {"ready": True} and len(calls) == 1


def test_failed_warm_up_can_be_tried_again(svc, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("no model")
    with monkeypatch.context() as m:
        m.setattr(svc.c.dense, "encode", broken)
        assert svc._warm_lock.acquire(blocking=False)
        svc._load_models()
    assert not svc.warm
    assert svc._warm_lock.acquire(blocking=False)
    svc._load_models()
    assert svc.warm


# ---- loading models -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("on_disk", [True, False])
def test_models_on_disk_are_used_without_asking_hugging_face(on_disk):
    from ahsr.models.runtime import from_disk_first
    calls = []

    class Auto:
        @staticmethod
        def from_pretrained(name, cache_dir=None, local_files_only=False):
            calls.append(local_files_only)
            if local_files_only and not on_disk:
                raise OSError("not in the cache")
            return name

    assert from_disk_first(Auto, "some/model") == "some/model"
    assert calls == ([True] if on_disk else [True, False])
