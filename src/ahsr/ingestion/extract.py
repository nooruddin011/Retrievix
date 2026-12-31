"""Turn any supported file into passages: Markdown, plain text, PDF, Word and CSV.

Chunk ids follow the same (source, position, content) scheme as Markdown, so uploads take part in
incremental indexing and survive a re-index. Page and row numbers travel in the chunk metadata and in
the section label, which is what search results and citations show.
"""
from __future__ import annotations

import codecs
import csv
import io
import re
import zipfile
from pathlib import Path

from ahsr.ingestion.chunker import _split_long, build_chunk, chunk_markdown, pack_blocks
from ahsr.types import Chunk
from ahsr.util import LRUCache

FORMATS = {".md": "markdown", ".markdown": "markdown", ".txt": "text", ".pdf": "pdf", ".docx": "docx", ".csv": "csv"}
LOCATORS = ("page_number", "row_start", "row_end")
MAX_CHARS = 1200
MAX_TEXT_CHARS = 5_000_000
MAX_PDF_PAGES = 2000
MAX_DOCX_XML_BYTES = 30_000_000
MAX_DOCX_TOTAL_BYTES = 200_000_000
ROWS_PER_CHUNK = 20


class ExtractionError(ValueError):
    """The file cannot be read as its type. The message is written for the person who uploaded it."""


def format_of(path: str) -> str | None:
    return FORMATS.get(Path(path).suffix.lower())


def check_signature(path: Path, fmt: str) -> None:
    """Cheap check that the bytes match the extension, before anything parses the file."""
    with path.open("rb") as fh:
        head = fh.read(1024)
    if fmt == "pdf" and b"%PDF-" not in head:
        raise ExtractionError("This isn’t a valid PDF file.")
    if fmt == "docx" and not head.startswith(b"PK"):
        raise ExtractionError("This isn’t a valid Word (.docx) file.")


def _decode(raw: bytes) -> str:
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encodings = ("utf-16",)
    else:
        if b"\x00" in raw:
            raise ExtractionError("This file contains binary data, not text.")
        encodings = ("utf-8-sig", "cp1252")                     # Excel on Windows still writes cp1252
    for enc in encodings:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ExtractionError("The text encoding isn’t supported. Save the file as UTF-8 and try again.")


def _pieces(text: str) -> list[str]:
    """Paragraphs no longer than MAX_CHARS, even when the text has no spaces to break on."""
    out: list[str] = []
    for para in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        para = para.strip()
        for piece in _split_long(para, MAX_CHARS, code_atomic=False) if para else ():
            out += [piece[i:i + MAX_CHARS] for i in range(0, len(piece), MAX_CHARS)]
    return out


def _too_much_text() -> ExtractionError:
    return ExtractionError("This file holds too much text to index. Split it into smaller files.")


def _pdf(raw: bytes, source: str, title: str) -> list[Chunk]:
    from pypdf import PdfReader
    chunks: list[Chunk] = []
    total = 0
    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted and not reader.decrypt(""):
        raise ExtractionError("This PDF is password-protected. Remove the password and try again.")
    if len(reader.pages) > MAX_PDF_PAGES:
        raise ExtractionError(f"This PDF has more than {MAX_PDF_PAGES:,} pages. Split it into smaller files.")
    for number, page in enumerate(reader.pages, 1):
        text = (page.extract_text() or "").replace("\x00", "")
        total += len(text)
        if total > MAX_TEXT_CHARS:
            raise _too_much_text()
        for pack in pack_blocks(_pieces(text), MAX_CHARS):
            chunks.append(build_chunk(source, title, f"{title} > Page {number}", len(chunks), pack, page_number=number))
    if not chunks:
        raise ExtractionError("No selectable text was found. Scanned PDFs need OCR, which isn’t supported.")
    return chunks


def _docx(raw: bytes, source: str) -> list[Chunk]:
    from docx import Document
    from docx.table import Table
    with zipfile.ZipFile(io.BytesIO(raw)) as z:                 # refuse zip bombs before parsing
        infos = z.infolist()
        if "word/document.xml" not in z.namelist():
            raise ExtractionError("This isn’t a valid Word (.docx) file.")
        xml = sum(i.file_size for i in infos if i.filename.endswith((".xml", ".rels")))
        if xml > MAX_DOCX_XML_BYTES or sum(i.file_size for i in infos) > MAX_DOCX_TOTAL_BYTES:
            raise _too_much_text()
    lines: list[str] = []
    for block in Document(io.BytesIO(raw)).iter_inner_content():
        if isinstance(block, Table):
            rows = [" | ".join(" ".join(c.text.split()) for c in row.cells) for row in block.rows]
            lines.append("\n".join(r for r in rows if r.strip(" |")))
            continue
        text = block.text.strip()
        if not text:
            continue
        style = block.style.name if block.style is not None else ""
        m = re.match(r"Heading\s+(\d+)", style, re.I)
        level = 1 if style.lower() == "title" else min(6, int(m.group(1))) if m else 0
        lines.append(f"{'#' * level} {' '.join(text.split())}" if level else text)
    return chunk_markdown("\n\n".join(x for x in lines if x), source)


def _csv(text: str, source: str, title: str) -> list[Chunk]:
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), dialect))
    except csv.Error as e:
        raise ExtractionError(f"This CSV file couldn’t be read ({e}).") from e
    if len(rows) < 2:
        raise ExtractionError("This CSV file has no data rows under its header.")
    headers = [v.strip() or f"column {i}" for i, v in enumerate(rows[0], 1)]
    chunks: list[Chunk] = []
    group: list[str] = []
    first = last = 0

    def flush() -> None:
        if not group:
            return
        label = f"Row {first}" if first == last else f"Rows {first}-{last}"
        chunks.append(build_chunk(source, title, f"{title} > {label}", len(chunks), list(group),
                                  row_start=first, row_end=last))
        group.clear()

    for number, row in enumerate(rows[1:], 2):                  # row 1 is the header, as in a spreadsheet
        cells = [f"{headers[i] if i < len(headers) else f'column {i + 1}'}: {' '.join(v.split())}"
                 for i, v in enumerate(row) if v.strip()]
        if not cells:
            continue
        line = "; ".join(cells)
        if group and (len(group) >= ROWS_PER_CHUNK or sum(map(len, group)) + len(line) > MAX_CHARS):
            flush()
        if not group:
            first = number
        last = number
        if len(line) <= MAX_CHARS:
            group.append(line)
            continue
        for piece in _pieces(line):                             # one very wide row becomes several passages
            group.append(piece)
            flush()
    flush()
    return chunks


def extract_chunks(path: str | Path, source: str) -> list[Chunk]:
    """Read one file. ``source`` is its library path; its extension decides how the file is parsed."""
    path, fmt, title = Path(path), format_of(source), Path(source).stem
    if fmt is None:
        raise ExtractionError("This file type isn’t supported.")
    if fmt == "markdown":
        return chunk_markdown(path.read_text(encoding="utf-8", errors="replace"), source)
    check_signature(path, fmt)
    raw = path.read_bytes()
    try:
        if fmt == "pdf":
            return _pdf(raw, source, title)
        if fmt == "docx":
            chunks = _docx(raw, source)
        else:
            text = _decode(raw)
            if len(text) > MAX_TEXT_CHARS:
                raise _too_much_text()
            chunks = (_csv(text, source, title) if fmt == "csv" else
                      [build_chunk(source, title, title, i, p) for i, p in enumerate(pack_blocks(_pieces(text), MAX_CHARS))])
    except ExtractionError:
        raise
    except Exception as e:                                      # parser internals: many exception types
        raise ExtractionError("This file is damaged or uses a feature that isn’t supported.") from e
    if not chunks:
        raise ExtractionError("No text was found in this file.")
    return chunks


_cache = LRUCache(256)


def file_chunks(root: str | Path, rel: str) -> list[Chunk]:
    """``extract_chunks`` for a library file. Slow formats are cached until the file changes."""
    path = Path(root) / rel
    if format_of(rel) == "markdown":
        return extract_chunks(path, rel)
    st = path.stat()
    key = (str(path.resolve()), st.st_mtime_ns, st.st_size)
    hit = _cache.get(key)
    if hit is None:
        try:
            hit = extract_chunks(path, rel)
        except ExtractionError as e:
            hit = e
        _cache.set(key, hit)
    if isinstance(hit, ExtractionError):
        raise ExtractionError(str(hit))
    return hit
