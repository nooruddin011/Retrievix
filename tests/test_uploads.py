"""Uploaded files: extraction per format, safety limits, the background job and its place in the index."""
import threading
import zipfile

import pytest
from docx import Document
from fastapi.testclient import TestClient

from ahsr.config import Settings
from ahsr.errors import BadRequest, Conflict, Forbidden, NotFound, PayloadTooLarge
from ahsr.ingestion import extract
from ahsr.ingestion.extract import ExtractionError, extract_chunks
from ahsr.ingestion.library import document_paths, upload_path
from ahsr.service import get_service


def make_pdf(*pages: str) -> bytes:
    """A small valid PDF with one line of selectable text per page (empty string = blank page)."""
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    kids = []
    for text in pages:
        stream = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET".encode() if text else b""
        objs.append(b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream))
        objs.append(b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 3 0 R>>>>/Contents %d 0 R>>" % len(objs))
        kids.append(b"%d 0 R" % len(objs))
    objs[1] = b"<</Type/Pages/Kids[%s]/Count %d>>" % (b" ".join(kids), len(kids))
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)


def make_docx(path):
    d = Document()
    d.add_heading("Kafka Guide", 1)
    d.add_heading("Consumer lag", 2)
    d.add_paragraph("Tune max.poll.records when lag grows.")
    t = d.add_table(rows=2, cols=2)
    for cell, text in zip([c for r in t.rows for c in r.cells], ["Setting", "Value", "fetch.min.bytes", "1024"]):
        cell.text = text
    d.save(path)


def upload(svc, name, data, replace=False):
    rel = svc.begin_upload(name, replace, len(data))
    rx = svc.open_upload()
    rx.write(data)
    out = svc.finish_upload(rx.path, rel, rx.size, rx.close(), replace)
    svc.uploads.wait_idle()
    return svc.upload_status(out["job"]["id"]) if out["job"] else out


def no_temp_files(svc):
    return not list(svc.library.root.glob(".upload-*"))


# ---------------------------------------------------------------------------------------- extraction
def test_pdf_passages_carry_page_numbers(tmp_path):
    f = tmp_path / "r.pdf"
    f.write_bytes(make_pdf("Quarterly budget review", "", "Zebra migration checklist"))
    chunks = extract_chunks(f, "report.pdf")
    assert [c.metadata["page_number"] for c in chunks] == [1, 3]
    assert chunks[1].metadata["section"] == "report > Page 3" and "Zebra migration" in chunks[1].text
    assert [c.id for c in chunks] == [c.id for c in extract_chunks(f, "report.pdf")]        # stable ids


def test_docx_keeps_headings_and_tables(tmp_path):
    make_docx(tmp_path / "k.docx")
    chunks = extract_chunks(tmp_path / "k.docx", "k.docx")
    assert chunks[0].metadata["section"] == "Kafka Guide > Consumer lag"
    assert "max.poll.records" in chunks[0].text and "fetch.min.bytes | 1024" in chunks[0].text


def test_csv_rows_are_labelled_like_a_spreadsheet(tmp_path):
    f = tmp_path / "p.csv"
    f.write_text("sku;price\n" + "".join(f"A{i};{i}\n" for i in range(45)) + ";\nlast;9;extra\n", encoding="utf-8-sig")
    chunks = extract_chunks(f, "p.csv")
    assert [(c.metadata["row_start"], c.metadata["row_end"]) for c in chunks] == [(2, 21), (22, 41), (42, 48)]
    assert "sku: A0; price: 0" in chunks[0].text and "column 3: extra" in chunks[2].text
    f.write_bytes("name,city\nZoë,Málaga\n".encode("cp1252"))                               # Excel on Windows
    assert "Málaga" in extract_chunks(f, "p.csv")[0].text


def test_no_passage_is_oversized_even_without_spaces(tmp_path):
    f = tmp_path / "t.txt"
    f.write_text("x" * 5000 + "\n\n```" + "y " * 3000 + "\n\nshort end", encoding="utf-8")
    chunks = extract_chunks(f, "t.txt")
    assert max(c.metadata["chars"] for c in chunks) <= extract.MAX_CHARS + 10 and "short end" in chunks[-1].text
    f.write_text("a,b\n" + "z" * 4000 + ",1\nnext,2\n")
    rows = extract_chunks(f, "wide.csv")
    assert max(c.metadata["chars"] for c in rows) <= extract.MAX_CHARS
    assert rows[-1].metadata["row_start"] == 3 and "a: next" in rows[-1].text


def test_unreadable_files_get_a_plain_explanation(tmp_path, monkeypatch):
    f = tmp_path / "f"

    def error(name, data):
        f.write_bytes(data)
        with pytest.raises(ExtractionError) as e:
            extract_chunks(f, name)
        return str(e.value)
    assert "valid PDF" in error("a.pdf", b"hello")
    assert "damaged" in error("a.pdf", b"%PDF-1.4 garbage")
    assert "OCR" in error("a.pdf", make_pdf(""))
    assert "valid Word" in error("a.docx", b"hello")
    assert "damaged" in error("a.docx", b"PK\x03\x04broken")
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("other.txt", "x")
    assert "valid Word" in error("a.docx", f.read_bytes())
    assert "binary" in error("a.txt", b"ab\x00cd")
    assert "No text" in error("a.txt", b"  \n ")
    assert "no data rows" in error("a.csv", b"only,header\n")
    monkeypatch.setattr(extract, "MAX_TEXT_CHARS", 10)
    assert "too much text" in error("a.txt", b"more than ten characters")
    assert "too much text" in error("a.pdf", make_pdf("more than ten characters"))


def test_docx_zip_bomb_is_refused_before_parsing(tmp_path, monkeypatch):
    monkeypatch.setattr(extract, "MAX_DOCX_XML_BYTES", 1000)
    make_docx(tmp_path / "k.docx")
    with pytest.raises(ExtractionError, match="too much text"):
        extract_chunks(tmp_path / "k.docx", "k.docx")


def test_upload_names_become_safe_library_paths():
    assert upload_path("My Report (final).PDF") == "My Report-final.pdf"
    assert upload_path("C:\\Users\\me\\notes.txt") == "notes.txt" and upload_path("../../etc/x.csv") == "x.csv"
    assert upload_path("résumé.docx") == "résumé.docx"
    assert len(upload_path("a" * 400 + ".pdf")) <= 180
    for bad in ("noextension", ".pdf", "x.exe", "()().pdf", ""):
        with pytest.raises(BadRequest):
            upload_path(bad)


def test_library_scan_skips_temporary_and_unsupported_files(tmp_path):
    for n in ("a.md", "b.PDF", "~$b.docx", ".hidden.txt", ".upload-1.tmp", "c.exe"):
        (tmp_path / n).write_text("x")
    assert document_paths(tmp_path) == ["a.md", "b.PDF"]


# ------------------------------------------------------------------------------------------ service
def test_uploaded_pdf_is_searchable_and_survives_every_kind_of_reindex(make_service):
    svc = make_service()
    job = upload(svc, "Ops report.pdf", make_pdf("Intro", "Zebra migration checklist"))
    assert (job["status"], job["progress"], job["chunks"], job["error"]) == ("indexed", 100, 2, None)
    top = svc.search("zebra migration", top_k=1)["hits"][0]
    assert top["source"] == "Ops report.pdf" and top["page_number"] == 2 and top["section"] == "Ops report > Page 2"
    assert svc.reindex()["removed"] == 0
    assert svc.reindex(full=True)["rebuilt"] is True
    assert svc.search("zebra migration", top_k=1)["hits"][0]["source"] == "Ops report.pdf"
    doc = svc.get_document("Ops report.pdf")
    assert doc["in_sync"] and doc["editable"] is False and doc["format"] == "pdf" and doc["markdown"] == ""
    assert svc.ask("zebra migration checklist")["citations"][0]["section"] == "Ops report > Page 2"
    listed = {d["path"]: d for d in svc.list_documents()["documents"]}
    assert listed["Ops report.pdf"]["in_sync"] and listed["billing.md"]["format"] == "markdown"
    assert svc.delete_document("Ops report.pdf")["removed_chunks"] == 2
    assert all(h["source"] != "Ops report.pdf" for h in svc.search("zebra migration")["hits"])


def test_duplicates_replacement_and_failures(make_service):
    svc = make_service()
    first, second = make_pdf("Alpha text"), make_pdf("Bravo text")
    assert upload(svc, "a.pdf", first)["status"] == "indexed"
    dup = upload(svc, "copy.pdf", first)
    assert dup == {"duplicate": True, "path": "a.pdf", "job": None}
    with pytest.raises(Conflict) as e:
        svc.begin_upload("a.pdf")
    assert e.value.code == "document_exists"
    assert upload(svc, "a.pdf", second, replace=True)["status"] == "indexed"
    assert "Bravo" in svc.get_document("a.pdf")["chunks"][0]["body"]
    assert len(svc.c.store.ids_by_source("a.pdf")["a.pdf"]) == 1                    # old passage is gone
    scan = upload(svc, "scan.pdf", make_pdf(""))
    assert scan["status"] == "failed" and "OCR" in scan["error"]
    assert "scan.pdf" not in svc.library.paths() and no_temp_files(svc)
    with pytest.raises(BadRequest):
        upload(svc, "fake.pdf", b"not a pdf")
    with pytest.raises(BadRequest):
        upload(svc, "empty.txt", b"")
    assert no_temp_files(svc)


def test_failed_replacement_keeps_the_old_document(make_service):
    svc = make_service()
    upload(svc, "a.pdf", make_pdf("Alpha text"))
    assert upload(svc, "a.pdf", make_pdf(""), replace=True)["status"] == "failed"
    assert svc.get_document("a.pdf")["in_sync"] and svc.search("alpha text", 1)["hits"][0]["source"] == "a.pdf"


def test_limits_and_read_only(make_service):
    svc = make_service(max_upload_bytes=2000)
    with pytest.raises(PayloadTooLarge):
        svc.begin_upload("a.txt", size=2001)
    rx = svc.open_upload()
    with pytest.raises(PayloadTooLarge):                                            # size was not declared
        for _ in range(3):
            rx.write(b"x" * 1000)
    rx.abort()
    assert no_temp_files(svc)
    svc.s.read_only = True
    with pytest.raises(Forbidden):
        svc.begin_upload("a.txt")
    with pytest.raises(NotFound):
        svc.upload_status("nope")


def test_upload_waits_for_the_index_and_reports_progress(make_service):
    svc = make_service()
    svc._index_lock.acquire()
    rel = svc.begin_upload("wait.txt")
    rx = svc.open_upload()
    rx.write(b"waiting text")
    job = svc.finish_upload(rx.path, rel, rx.size, rx.close())["job"]
    with pytest.raises(Conflict, match="already being processed"):
        rx = svc.open_upload()
        rx.write(b"other text")
        svc.finish_upload(rx.path, rel, rx.size, rx.close())
    assert svc.upload_status(job["id"])["status"] in ("queued", "processing")
    svc._index_lock.release()
    svc.uploads.wait_idle()
    assert svc.upload_status(job["id"])["status"] == "indexed" and no_temp_files(svc)


def test_listing_never_shows_a_finished_upload_as_out_of_sync(make_service, monkeypatch):
    svc = make_service()
    rel = svc.begin_upload("late.txt")
    rx = svc.open_upload()
    rx.write(b"late text")
    size, digest, real = rx.size, rx.close(), svc.c.store.ids_by_source

    def finishes_meanwhile(*a):                    # the job completes right after the index was read
        snapshot = real(*a)
        if not a and not svc.uploads.list():
            svc.finish_upload(rx.path, rel, size, digest)
            svc.uploads.wait_idle()
        return snapshot
    monkeypatch.setattr(svc.c.store, "ids_by_source", finishes_meanwhile)
    out = svc.list_documents()
    assert not any(j["status"] == "indexed" for j in out["uploads"])
    out = svc.list_documents()
    assert out["uploads"][0]["status"] == "indexed" and all(d["in_sync"] for d in out["documents"])


def test_indexing_error_is_reported_and_reindex_recovers(make_service, monkeypatch):
    svc = make_service()
    real = svc.c.store.upsert
    monkeypatch.setattr(svc.c.store, "upsert", lambda *a: (_ for _ in ()).throw(RuntimeError("secret detail")))
    job = upload(svc, "a.txt", b"zebra text")
    assert job["status"] == "failed" and "Re-index" in job["error"] and "secret" not in job["error"]
    monkeypatch.setattr(svc.c.store, "upsert", real)
    assert svc.reindex()["added"] == 1 and svc.get_document("a.txt")["in_sync"]


def test_shutdown_stops_cleanly_and_drops_waiting_uploads(make_service):
    svc = make_service()
    svc._index_lock.acquire()
    for n in ("one.txt", "two.txt"):
        rel = svc.begin_upload(n)
        rx = svc.open_upload()
        rx.write(n.encode())
        svc.finish_upload(rx.path, rel, rx.size, rx.close())
    t = threading.Thread(target=svc.close)
    t.start()
    t.join(10)
    assert not t.is_alive() and no_temp_files(svc) and "two.txt" not in svc.library.paths()


def test_a_damaged_file_does_not_block_indexing_or_lose_other_documents(make_service, tmp_path):
    svc = make_service()
    upload(svc, "good.pdf", make_pdf("Alpha text"))
    (tmp_path / "docs" / "good.pdf").write_bytes(b"%PDF-1.4 now damaged")
    (tmp_path / "docs" / "bad.pdf").write_bytes(b"nope")
    rep = svc.reindex()
    assert {f["path"] for f in rep["failed"]} == {"good.pdf", "bad.pdf"} and rep["removed"] == 0
    listed = {d["path"]: d for d in svc.list_documents()["documents"]}
    assert listed["bad.pdf"]["error"] and not listed["bad.pdf"]["in_sync"] and listed["cli.md"]["in_sync"]
    assert svc.get_document("bad.pdf")["chunks"] == [] and svc.suggestions()["suggestions"]
    svc.delete_document("bad.pdf")


def test_suggestions_never_offer_page_numbers(make_service):
    svc = make_service({"a.md": "# A\n\n## Rotate keys\nText.\n"})
    upload(svc, "manual.pdf", make_pdf("One", "Two"))
    assert not any("page" in s["query"].lower() for s in svc.suggestions()["suggestions"])


# --------------------------------------------------------------------------------------------- HTTP
@pytest.fixture
def client():
    from ahsr.api.main import app
    with TestClient(app) as c:
        yield c


def test_upload_over_http(client):
    pdf = make_pdf("Quokka handling rules")
    r = client.post("/uploads", params={"name": "quokka.pdf"}, content=pdf)
    assert r.status_code == 202 and r.json()["job"]["status"] in ("queued", "processing", "indexed")
    get_service().uploads.wait_idle()
    job = client.get(f"/uploads/{r.json()['job']['id']}").json()
    assert job["status"] == "indexed" and "sha256" not in job
    hit = client.post("/search", json={"query": "quokka handling", "top_k": 1}).json()["hits"][0]
    assert hit["source"] == "quokka.pdf" and hit["page_number"] == 1
    assert client.get("/documents").json()["uploads"][0]["path"] == "quokka.pdf"
    assert client.post("/uploads", params={"name": "again.pdf"}, content=pdf).json()["duplicate"] is True
    assert client.post("/uploads", params={"name": "quokka.pdf"}, content=b"x").json()["error"]["code"] == "document_exists"
    assert client.delete("/documents/quokka.pdf").json()["removed_chunks"] == 1
    assert client.get("/uploads/unknown").status_code == 404


def test_upload_http_refusals(client, monkeypatch):
    s = get_service().s
    assert client.post("/uploads", params={"name": "a.exe"}, content=b"x").status_code == 400
    assert client.post("/uploads", content=b"x").status_code == 422
    monkeypatch.setattr(s, "max_upload_bytes", 10)
    r = client.post("/uploads", params={"name": "a.txt"}, content=b"x" * 11)
    assert r.status_code == 413 and r.json()["error"]["code"] == "document_too_large"
    r = client.post("/uploads", params={"name": "a.txt"}, content=iter([b"x" * 6, b"x" * 6]))       # chunked, undeclared
    assert r.status_code == 413 and no_temp_files(get_service())
    monkeypatch.setattr(s, "api_key", "k")
    assert client.post("/uploads", params={"name": "a.txt"}, content=b"x").status_code == 401
    h = client.get("/health").json()
    assert h["max_upload_bytes"] == 10 and ".pdf" in h["upload_formats"]


# ------------------------------------------------------------------------------- index model stamping
def test_switching_models_of_the_same_size_rebuilds_the_index(tmp_path):
    from ahsr.container import build_container
    from ahsr.ingestion.ingest import sync_directory
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# A\n\nText.\n")
    c = build_container(Settings(docs_dir=str(docs)))
    assert sync_directory(c.store, c.dense, c.sparse, docs).rebuilt is False
    c.store.signature = "hf|another-model"
    assert sync_directory(c.store, c.dense, c.sparse, docs).rebuilt is True
    assert sync_directory(c.store, c.dense, c.sparse, docs).rebuilt is False
