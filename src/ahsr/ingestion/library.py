"""The documents directory as a managed library: validated paths, size limits, atomic writes.

Everything that touches user-supplied file names goes through ``normalize_doc_path`` so that an API
caller can never read or write outside the docs directory.
"""
from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ahsr.errors import BadRequest, Conflict, NotFound, PayloadTooLarge
from ahsr.ingestion.extract import FORMATS, format_of

_SEGMENT = re.compile(r"^[\w][\w .\-]*$", re.UNICODE)
_H1 = re.compile(r"^\s{0,3}#\s+(.*\S)\s*$", re.M)
MAX_PATH_CHARS = 180
TEMP_PREFIX = ".upload-"
EDITABLE = (".md",)
SUPPORTED = tuple(FORMATS)


def normalize_doc_path(raw: str, extensions: tuple[str, ...] = EDITABLE) -> str:
    """Validate a user-supplied document path and return it in canonical POSIX form."""
    if not isinstance(raw, str) or not raw.strip():
        raise BadRequest("A document path is required.", code="invalid_path")
    rel = raw.strip()
    if len(rel) > MAX_PATH_CHARS:
        raise BadRequest("The document path is too long.", code="invalid_path")
    if "\\" in rel or "\x00" in rel or rel.startswith("/"):
        raise BadRequest("Use a relative path with forward slashes, like guides/setup.md.", code="invalid_path")
    parts = rel.split("/")
    for seg in parts:
        if seg in ("", ".", "..") or seg.startswith(".") or seg.endswith((".", " ")) or not _SEGMENT.match(seg):
            raise BadRequest(
                "Paths may use letters, numbers, spaces, dots, dashes and underscores, "
                "and may not start with a dot.", code="invalid_path")
    if not parts[-1].lower().endswith(extensions):
        raise BadRequest("Only Markdown (.md) documents can be written here." if extensions == EDITABLE else
                         "Supported files are PDF, Word (.docx), text, Markdown and CSV.", code="invalid_path")
    return "/".join(parts)


def upload_path(filename: str) -> str:
    """Library path for an uploaded file name. Characters a path can't hold, like ``()``, become dashes."""
    name = (filename or "").strip().replace("\\", "/").rsplit("/", 1)[-1]
    stem, dot, ext = name.rpartition(".")
    stem = re.sub(r"\s*[^\w .\-]+\s*", "-", stem).strip(" .-_")
    if not dot or not stem:
        raise BadRequest("The file needs a name and an extension.", code="invalid_path")
    room = MAX_PATH_CHARS - len(ext) - 1
    return normalize_doc_path(f"{stem[:room].rstrip(' .-')}.{ext.lower()}", SUPPORTED)


def collection_of(rel: str) -> str:
    """A collection is the top folder a document sits in. Empty: none."""
    return rel.split("/", 1)[0] if "/" in rel else ""


def document_paths(root: str | os.PathLike) -> list[str]:
    """Supported files under ``root``, skipping hidden, temporary and out-of-tree (symlinked) ones."""
    base = Path(root)
    if not base.is_dir():
        return []
    real, out = base.resolve(), []
    for p in base.rglob("*"):
        if (p.suffix.lower() in FORMATS and not p.name.startswith((".", "~$")) and p.is_file()
                and real in p.resolve().parents):
            out.append(p.relative_to(base).as_posix())
    return sorted(out)


@dataclass
class DocInfo:
    path: str
    title: str
    bytes: int
    modified: float
    format: str = "markdown"


class DocumentLibrary:
    def __init__(self, root: str | os.PathLike, max_bytes: int = 512 * 1024, max_docs: int = 500):
        self.root = Path(root)
        self.max_bytes, self.max_docs = max_bytes, max_docs

    def _resolve(self, rel: str) -> Path:
        rel = normalize_doc_path(rel, SUPPORTED)
        root = self.root.resolve()
        target = (root / rel).resolve()
        if root not in target.parents:                          # blocks symlink and traversal escapes
            raise BadRequest("That path is outside the documents folder.", code="invalid_path")
        return target

    @staticmethod
    def _title(text: str, path: str) -> str:
        m = _H1.search(text)
        return m.group(1).strip() if m else Path(path).stem

    def paths(self) -> list[str]:
        return document_paths(self.root)

    def _info(self, rel: str, p: Path) -> DocInfo:
        st, fmt = p.stat(), format_of(rel) or ""
        title = self._title(p.read_text(encoding="utf-8", errors="replace"), rel) if fmt == "markdown" else p.stem
        return DocInfo(rel, title, st.st_size, st.st_mtime, fmt)

    def list(self) -> list[DocInfo]:
        return [self._info(rel, self.root / rel) for rel in self.paths()]

    def read(self, rel: str) -> str:
        p = self._resolve(rel)
        if not p.is_file():
            raise NotFound(f"No document named {rel!r}.")
        return p.read_text(encoding="utf-8", errors="replace")

    def stat(self, rel: str) -> DocInfo:
        p = self._resolve(rel)
        if not p.is_file():
            raise NotFound(f"No document named {rel!r}.")
        return self._info(normalize_doc_path(rel, SUPPORTED), p)

    def write(self, rel: str, content: str) -> bool:
        """Atomically write a document. Returns True if it was newly created."""
        target = self._resolve(normalize_doc_path(rel))
        if not isinstance(content, str) or not content.strip():
            raise BadRequest("The document is empty.", code="empty_document")
        if "\x00" in content:
            raise BadRequest("The document contains binary data.", code="invalid_content")
        data = content.encode("utf-8")
        if len(data) > self.max_bytes:
            raise PayloadTooLarge(f"Documents can be at most {self.max_bytes // 1024} KB.", code="document_too_large")
        created = not target.exists()
        if created:
            self.check_room()
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".upload-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.replace(tmp, target)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
        return created

    def check_room(self) -> None:
        if len(self.paths()) >= self.max_docs:
            raise BadRequest(f"The library is limited to {self.max_docs} documents.", code="library_full")

    def new_temp(self) -> Path:
        """Empty temporary file next to the documents, so moving it into place later is atomic."""
        self.root.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.root, prefix=TEMP_PREFIX, suffix=".tmp")
        os.close(fd)
        return Path(tmp)

    def adopt(self, temp: Path, rel: str, replace: bool = False) -> None:
        """Move a finished upload into the library."""
        target = self._resolve(rel)
        if target.exists():
            if not replace:
                raise Conflict(f"{rel} already exists.", code="document_exists")
        else:
            self.check_room()
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(temp, target)

    def delete(self, rel: str) -> None:
        p = self._resolve(rel)
        if not p.is_file():
            raise NotFound(f"No document named {rel!r}.")
        p.unlink()
        self._tidy(p.parent)

    def move(self, rel: str, to: str) -> None:
        source, target = self._resolve(rel), self._resolve(to)
        if not source.is_file():
            raise NotFound(f"No document named {rel!r}.")
        if target.exists():
            raise Conflict(f"{to} already exists.", code="document_exists")
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, target)
        self._tidy(source.parent)

    def _tidy(self, parent: Path) -> None:
        """Remove folders that are now empty."""
        while parent != self.root.resolve() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
