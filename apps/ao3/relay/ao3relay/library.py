"""On-disk library: one JSON file per imported book, already rendered into phone-sized chunks."""
import contextlib
import hashlib
import io
import json
import os
import re
import tempfile
from pathlib import Path

from .epub import read_epub
from .render import render_chunks

_ID = re.compile(r"^[0-9a-f]{16}$")  # also what keeps ids from escaping the data directory


def book_id(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def build_book(data: bytes, max_chars: int = 5000) -> dict:
    """Parse EPUB bytes into {id, title, author, chapters:[{title, chunks:[str]}]}. CPU-heavy."""
    book = read_epub(io.BytesIO(data))
    chapters = []
    for c in book["chapters"]:
        chunks = render_chunks(c["html"], max_chars)
        if chunks:  # skips empty pages (cover, nav)
            chapters.append({"title": c["title"], "chunks": chunks})
    if not chapters:
        raise ValueError("no readable chapters in this EPUB")
    return {"id": book_id(data), "title": book["title"] or "Untitled", "author": book["author"], "chapters": chapters}


class Library:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, bid):
        if not _ID.match(bid):
            raise KeyError(bid)
        return self.root / (bid + ".json")

    def save(self, book: dict):
        p = self._path(book["id"])
        fd, tmp = tempfile.mkstemp(dir=self.root, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(book, f, ensure_ascii=False)
            os.replace(tmp, p)  # atomic: a crash never leaves half a book
        finally:
            with contextlib.suppress(FileNotFoundError):  # gone after a successful replace
                os.unlink(tmp)

    def get(self, bid) -> dict:
        try:
            return json.loads(self._path(bid).read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise KeyError(bid)

    def delete(self, bid):
        try:
            self._path(bid).unlink()
        except FileNotFoundError:
            raise KeyError(bid)

    def list(self):
        out = []
        for p in sorted(self.root.glob("*.json")):
            if not _ID.match(p.stem):
                continue
            try:
                b = json.loads(p.read_text(encoding="utf-8"))
            except (ValueError, FileNotFoundError):  # unreadable, or deleted since the glob
                continue
            out.append({"id": b["id"], "title": b["title"], "author": b["author"], "chapters": len(b["chapters"])})
        return sorted(out, key=lambda b: b["title"].lower())
