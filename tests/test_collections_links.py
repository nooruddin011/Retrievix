"""Features of 0.7.0: collections, the source viewer, web links and your own test questions."""
import base64
import socket
import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient
from test_uploads import make_pdf, upload

from ahsr.api import main
from ahsr.errors import BadRequest, Conflict, Forbidden, NotFound, PayloadTooLarge
from ahsr.history import HistoryStore
from ahsr.ingestion import weblink
from ahsr.ingestion.pdfview import joined, matching_spans
from ahsr.ingestion.weblink import WebPage, check_url, fetch, html_to_markdown

ME, OTHER = "a" * 32, "b" * 32


@pytest.fixture
def svc(make_service):
    s = make_service()
    yield s
    s.close()


@pytest.fixture
def client():
    with TestClient(main.app) as c:
        yield c


# ---- collections --------------------------------------------------------------------------------------------------
def test_moving_a_document_keeps_it_searchable_without_embedding_again(svc, monkeypatch):
    svc.save_test(ME, "how do I cancel", ["billing.md"])
    before = svc.c.store.count()
    calls = []
    monkeypatch.setattr(type(svc.c.dense), "encode", lambda self, *a, **k: calls.append(1))
    assert svc.move_document("billing.md", "Money matters") == {"path": "Money matters/billing.md", "moved": True}
    monkeypatch.undo()
    assert not calls and svc.c.store.count() == before
    listing = svc.list_documents()
    assert listing["collections"] == [{"name": "Money matters", "documents": 1}] and not listing["orphaned"]
    assert all(d["in_sync"] for d in listing["documents"])
    assert svc.search("cancel subscription")["hits"][0]["source"] == "Money matters/billing.md"
    assert svc.reindex()["added"] == 0
    assert svc.tests(ME)["tests"][0]["relevant"] == ["Money matters/billing.md"]
    assert svc.move_document("Money matters/billing.md", "")["path"] == "billing.md"
    assert not (svc.library.root / "Money matters").exists()


def test_moving_a_document_that_was_never_indexed_indexes_it(svc):
    (svc.library.root / "late.md").write_text("# Late\n\nLlamas live in the Andes.")
    svc.move_document("late.md", "Animals")
    assert svc.search("llamas Andes")["hits"][0]["source"] == "Animals/late.md"


def test_a_collection_limits_search_and_an_empty_one_finds_nothing(svc):
    svc.move_document("cli.md", "Tools")
    assert {h["source"] for h in svc.search("cancel subscription", sources=["Tools/"])["hits"]} == {"Tools/cli.md"}
    assert {h["source"] for h in svc.search("cancel", sources=["Tools/", "auth.md"], top_k=20)["hits"]} == {"Tools/cli.md", "auth.md"}
    assert svc.search("cancel subscription", sources=["Nothing here/"])["hits"] == []
    assert {c["source"] for c in svc.ask("how do I cancel my subscription", sources=["Tools/"])["citations"]} <= {"Tools/cli.md"}


def test_collection_names_are_checked_and_reused(svc):
    svc.move_document("cli.md", "Tools")
    assert svc.move_document("auth.md", " tools ")["path"] == "Tools/auth.md"
    for bad in ("../up", "a/b", ".hidden", "..", "a\\b"):
        with pytest.raises(BadRequest):
            svc.move_document("billing.md", bad)
    svc.put_document("Tools/billing.md", "# Other")
    with pytest.raises(Conflict):
        svc.move_document("billing.md", "Tools")
    assert svc.begin_upload("new.pdf", collection="TOOLS") == "Tools/new.pdf"
    svc.s.read_only = True
    with pytest.raises(Forbidden):
        svc.move_document("billing.md", "Money")


# ---- source viewer ------------------------------------------------------------------------------------------------
def test_pdf_source_shows_the_page_with_the_passage_marked(svc):
    upload(svc, "guide.pdf", make_pdf("Nothing of interest here", "Llamas live in the Andes"))
    hit = next(h for h in svc.search("llamas Andes", top_k=20)["hits"] if h["source"] == "guide.pdf" and h["page_number"] == 2)
    page = svc.source("guide.pdf", hit["id"])["page"]
    assert (page["number"], page["count"], page["home"]) == (2, 2, 2)
    assert base64.b64decode(page["image"].split(",")[1]).startswith(b"\x89PNG")
    x, y, w, h = page["boxes"][0]
    assert x == pytest.approx(50 / 612, abs=.01) and y + h == pytest.approx(1 - 700 / 792, abs=.01) and w > .1
    other = svc.source("guide.pdf", hit["id"], page=1)["page"]
    assert other["number"] == 1 and other["boxes"] == []
    assert svc.source("guide.pdf", page=99)["page"]["number"] == 2


def test_passages_are_found_despite_different_line_breaks():
    page = "Intro words.\r\nLlamas live\r\nin the high Andes mountains. End of page."
    spans = matching_spans(page, "Llamas live in the high Andes mountains.")
    assert [page[a:b] for a, b in spans] == ["Llamas live\r\nin the high Andes mountains"]
    assert matching_spans(page, "completely different text") == [] and matching_spans(page, "") == []


def test_marks_on_one_line_are_joined_but_columns_and_lines_are_not():
    letters = [[10, 10, 15, 20], [16, 12, 20, 20], [24, 10, 30, 23], [90, 10, 99, 20], [10, 30, 20, 40]]
    assert joined(letters) == [[10, 10, 30, 23], [90, 10, 99, 20], [10, 30, 20, 40]]


def test_other_sources_show_the_passage_between_its_neighbours(svc):
    answer = svc.ask("how do I cancel my subscription")
    c = answer["citations"][0]
    out = svc.source(c["source"], c["id"])
    assert out["found"] and sum(p["hit"] for p in out["passages"]) == 1 and len(out["passages"]) > 1
    gone = svc.source(c["source"], "no-such-passage")
    assert not gone["found"] and gone["passages"]
    with pytest.raises(NotFound):
        svc.source("nope.md")
    with pytest.raises(BadRequest):
        svc.source("../secrets.md")


# ---- web links ----------------------------------------------------------------------------------------------------
def at(*addresses):
    return lambda host, port, **kw: [(socket.AF_INET, 1, 6, "", (a, port)) for a in addresses]


PUBLIC = at("93.184.216.34")
PAGE = ("<html><head><title>Site | Llamas</title><script>evil()</script></head><body><nav>Menu Home</nav><main><h1>All about llamas</h1>"
        "<p>Llamas live in the <b>Andes</b> and eat <a href='/g'>grass</a>.<br>They carry loads for people in the mountains.</p>"
        "<h2>Care</h2><ul><li>Water</li><li>Shelter <code>big</code></li></ul><pre># not a heading\nfeed(llama)</pre>"
        "<table><tr><th>Age</th><th>Kg</th></tr><tr><td>1</td><td>90</td></tr></table></main><footer>Legal</footer></body></html>")


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "172.19.0.2", "169.254.169.254", "0.0.0.0", "100.64.0.1",
                                     "::1", "fe80::1", "fd00::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1", "224.0.0.1"])
def test_links_never_reach_a_private_network(address):
    with pytest.raises(BadRequest):
        check_url("https://example.com/x", at(address))
    with pytest.raises(BadRequest):
        check_url("https://example.com/x", at("93.184.216.34", address))      # one bad address is enough


@pytest.mark.parametrize("url", ["ftp://example.com", "file:///etc/passwd", "http://user:pw@example.com", "https://example.com:6333/",
                                 "https://", "https://exa mple.com", "javascript:alert(1)", "http://[::1"])
def test_odd_addresses_are_refused(url):
    with pytest.raises(BadRequest):
        check_url(url, PUBLIC)


def test_numeric_forms_of_localhost_are_refused():
    for url in ("http://127.0.0.1/", "http://2130706433/", "http://localhost/", "http://[::1]/"):
        with pytest.raises(BadRequest):
            check_url(url)


def test_redirects_are_checked_and_requests_go_to_the_checked_address():
    seen = []

    def site(request):
        seen.append((request.url.host, request.headers["host"], request.extensions.get("sni_hostname")))
        return httpx.Response(302, headers={"location": "http://inside.example/admin"})

    def resolve(host, port, **kw):
        return at("10.0.0.1" if host.startswith("inside") else "93.184.216.34")(host, port)
    with pytest.raises(BadRequest, match="private"):
        fetch("https://example.com/a", 10_000, resolve, httpx.MockTransport(site))
    assert seen == [("93.184.216.34", "example.com", "example.com")]
    with pytest.raises(BadRequest, match="too many"):
        fetch("https://example.com/a", 10_000, PUBLIC, httpx.MockTransport(lambda r: httpx.Response(301, headers={"location": "/a"})))


def test_page_becomes_clean_markdown():
    page = fetch("example.com/llamas#top", 10_000, PUBLIC, httpx.MockTransport(lambda r: httpx.Response(200, html=PAGE)))
    text = page.data.decode()
    assert page.url == "https://example.com/llamas" and page.name == "All about llamas.md"
    assert text.startswith("# All about llamas\n\nSource: https://example.com/llamas\n\nLlamas live in the Andes and eat grass. They carry")
    assert "## Care\n\n- Water\n- Shelter `big`\n\n```\n# not a heading\nfeed(llama)\n```\n\nAge | Kg\n1 | 90" in text
    assert not any(w in text for w in ("Menu", "Legal", "evil"))


def test_unusable_pages_are_explained(monkeypatch):
    def get(**kw):
        return fetch("https://example.com/a", 1000, PUBLIC, httpx.MockTransport(lambda r: httpx.Response(**{"status_code": 200, **kw})))
    with pytest.raises(BadRequest, match="Almost no text"):
        get(html="<div id=app></div>")
    with pytest.raises(BadRequest, match="404"):
        get(status_code=404)
    with pytest.raises(BadRequest, match="Only web pages"):
        get(content=b"x", headers={"content-type": "image/png"})
    with pytest.raises(PayloadTooLarge):
        get(content=b"%PDF-" + b"x" * 2000, headers={"content-type": "application/pdf"})
    monkeypatch.setattr(weblink, "MAX_PAGE_BYTES", 50)
    with pytest.raises(PayloadTooLarge):
        get(html=PAGE)


def test_text_that_looks_like_markdown_stays_text():
    _, body = html_to_markdown(b"<body><p># 1 reason to like llamas, and it is a very good reason, as everyone who has met one will agree</p></body>")
    assert body.startswith("\\# 1 reason")


def test_adding_a_link_again_updates_it_and_other_pages_keep_their_own_file(svc, monkeypatch):
    def page(url, words):
        monkeypatch.setattr(weblink, "fetch", lambda u, m: WebPage(url, "Llamas.md", f"# Llamas\n\nSource: {url}\n\n{words}\n".encode()))

    def add():
        out = svc.add_link("x", "Animals")
        svc.uploads.wait_idle()
        return out["path"]
    page("https://a.example/l", "They hum quietly.")
    assert add() == "Animals/Llamas.md"
    page("https://a.example/l", "They spit when annoyed.")
    assert add() == "Animals/Llamas.md"
    page("https://b.example/l", "A different site about llamas.")
    assert add() == "Animals/Llamas-2.md"
    assert svc.get_document("Animals/Llamas.md")["url"] == "https://a.example/l"
    hits = svc.search("llamas spit annoyed", sources=["Animals/"])["hits"]
    assert "spit" in hits[0]["body"] and not any("hum" in h["body"] for h in hits)
    svc.s.read_only = True
    with pytest.raises(Forbidden):
        svc.add_link("https://a.example/l")


# ---- your own test questions ------------------------------------------------------------------------------------------
def test_questions_are_private_typed_and_measured(svc):
    a = svc.save_test(ME, "  ERR_0x884A ", ["errors.md"])
    svc.save_test(ME, "how do I cancel my subscription", ["billing.md"])
    assert a["type"] == "identifier" and a["question"] == "ERR_0x884A"
    assert svc.save_test(ME, "ERR_0x884A", ["errors.md", "cli.md"])["id"] == a["id"]
    assert len(svc.tests(ME)["tests"]) == 2 and svc.tests(OTHER)["tests"] == []
    rep = svc.evaluate(5, "mine", ME)
    assert (rep["n"], rep["skipped"], rep["set"]) == (2, 0, "mine") and set(rep["modes"]["hybrid"]) == {"identifier", "concept", "overall"}
    with pytest.raises(NotFound):
        svc.delete_test(OTHER, a["id"])
    with pytest.raises(BadRequest):
        svc.save_test(ME, "x", ["nope.md"])
    svc.delete_document("billing.md")
    assert svc.evaluate(5, "mine", ME)["skipped"] == 1
    assert [t["missing"] for t in svc.tests(ME)["tests"]] == [["billing.md"], []]
    svc.delete_test(ME, a["id"])
    for who in (ME, OTHER):
        with pytest.raises(NotFound):
            svc.evaluate(5, "mine", who)


def test_an_older_history_file_gains_the_list(tmp_path):
    path = str(tmp_path / "h.db")
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE conversations (id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, created REAL NOT NULL, "
               "updated REAL NOT NULL, pinned INTEGER NOT NULL DEFAULT 0)")
    db.execute("INSERT INTO conversations VALUES ('c', 'o', 't', 1, 1, 0)")
    db.commit()
    db.close()
    h = HistoryStore(path)
    assert h.save_test("o", "q", ["a.md"], "concept", 1) and h.save_test("o", "other", ["a.md"], "concept", 1) is None
    assert h.list("o")[0]["id"] == "c"
    h.close()


# ---- over HTTP --------------------------------------------------------------------------------------------------------
def test_endpoints(client, monkeypatch):
    me = {"X-Client-Id": ME}
    r = client.post("/uploads?name=llama.md&collection=Animals", content=b"# Llama\n\nLlamas hum.")
    assert r.status_code == 202 and r.json()["path"] == "Animals/llama.md"
    main.get_service().uploads.wait_idle()
    try:
        assert client.post("/documents/move", json={"path": "Animals/llama.md", "collection": "Zoo"}).json()["path"] == "Zoo/llama.md"
        hit = client.post("/search", json={"query": "llamas hum", "sources": ["Zoo/"]}).json()["hits"][0]
        assert client.get("/source", params={"path": hit["source"], "passage": hit["id"]}).json()["found"]
        t = client.post("/tests", json={"question": "do llamas hum", "relevant": ["Zoo/llama.md"]}, headers=me).json()
        assert client.post("/eval", json={"set": "mine"}, headers=me).json()["n"] == 1
        assert client.delete(f"/tests/{t['id']}", headers=me).status_code == 200
        assert client.get("/tests", headers=me).json() == {"tests": []}
        assert client.get("/tests").status_code == 400
        assert client.post("/links", json={"url": "http://127.0.0.1:6333/"}).status_code == 400
    finally:
        client.delete("/documents/Zoo/llama.md")
