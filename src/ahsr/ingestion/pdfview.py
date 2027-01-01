"""Show one PDF page as an image, with the place a passage came from marked on it."""
from __future__ import annotations

import base64
import re
import struct
import threading
import zlib
from difflib import SequenceMatcher
from pathlib import Path

from ahsr.ingestion.extract import ExtractionError

WIDTH, MAX_HEIGHT = 1100, 2600
_WORD = re.compile(r"\w+")
_LOCK = threading.Lock()                                        # PDFium is not thread-safe


def _png(rgb) -> bytes:
    height, width = rgb.shape[:2]
    raw = b"".join(b"\x00" + row.tobytes() for row in rgb)

    def part(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + part(b"IDAT", zlib.compress(raw, 6)) + part(b"IEND", b""))


def matching_spans(page: str, passage: str, shortest: int = 3) -> list[tuple[int, int]]:
    """Character ranges of ``page`` that hold ``passage``. The two come from different PDF readers, which disagree
    on spaces and line breaks, so runs of words are compared instead of the raw text."""
    have = [(m.group().lower(), m.start(), m.end()) for m in _WORD.finditer(page)]
    want = [w.lower() for w in _WORD.findall(passage)]
    blocks = SequenceMatcher(None, [w for w, _, _ in have], want, autojunk=False).get_matching_blocks()
    return [(have[b.a][1], have[b.a + b.size - 1][2]) for b in blocks if b.size >= min(shortest, max(1, len(want)))]


def joined(boxes: list[list[float]]) -> list[list[float]]:
    """Merge neighbours on a line. Some PDFs store every letter on its own, which would make hundreds of ragged marks."""
    out: list[list[float]] = []
    for x0, y0, x1, y1 in boxes:
        if out:
            a = out[-1]
            shared, tall = min(a[3], y1) - max(a[1], y0), max(a[3] - a[1], y1 - y0)
            if shared > .3 * min(a[3] - a[1], y1 - y0) and -tall < x0 - a[2] < tall:      # a wider gap is another column
                out[-1] = [min(a[0], x0), min(a[1], y0), max(a[2], x1), max(a[3], y1)]
                continue
        out.append([x0, y0, x1, y1])
    return out


def render_page(path: Path, number: int, passage: str = "") -> dict:
    """Page ``number`` (from 1) as a PNG data address, and the boxes to mark as fractions of its size."""
    import pypdfium2 as pdfium
    with _LOCK:
        try:
            doc = pdfium.PdfDocument(str(path))
        except pdfium.PdfiumError as e:
            raise ExtractionError("This PDF can’t be displayed.") from e
        try:
            count = len(doc)
            number = max(1, min(number, count))
            page = doc[number - 1]
            width, height = page.get_size()
            bitmap = page.render(scale=min(WIDTH / max(width, 1), MAX_HEIGHT / max(height, 1)), rev_byteorder=True)
            to_image, boxes = bitmap.get_posconv(page), []
            text = page.get_textpage()
            for start, end in matching_spans(text.get_text_range(), passage) if passage else ():
                for i in range(text.count_rects(start, end - start)):
                    left, bottom, right, top = text.get_rect(i)
                    (x0, y0), (x1, y1) = to_image.to_bitmap(left, top), to_image.to_bitmap(right, bottom)
                    x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)      # also when the page is rotated
                    boxes.append([x0, y0, x1, y1])
            w, h = bitmap.width, bitmap.height
            boxes = [[round(x0 / w, 4), round(y0 / h, 4), round((x1 - x0) / w, 4), round((y1 - y0) / h, 4)] for x0, y0, x1, y1 in joined(boxes)]
            image = _png(bitmap.to_numpy()[:, :, :3])
            return {"number": number, "count": count, "width": bitmap.width, "height": bitmap.height,
                    "image": "data:image/png;base64," + base64.b64encode(image).decode(), "boxes": boxes}
        except pdfium.PdfiumError as e:
            raise ExtractionError("This page can’t be displayed.") from e
        finally:
            doc.close()
