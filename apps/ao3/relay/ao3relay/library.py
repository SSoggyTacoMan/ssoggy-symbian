"""On-disk library: one JSON file per imported book (already rendered into phone-sized chunks),
one cover image file per book, and one progress.json holding where the reader stopped in each book."""
import contextlib
import hashlib
import io
import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path

from .epub import read_epub
from .render import plain_text, render_chunks

_ID = re.compile(r"^[0-9a-f]{16}$")  # also what keeps ids from escaping the data directory
MAX_BOOKMARKS = 50               # per book


def book_id(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def build_book(data: bytes, max_chars: int = 5000) -> dict:
    """Parse EPUB bytes into {id, title, author, cover, chapters:[{title, chunks:[str]}]}. CPU-heavy.

    The cover rides along as "cover_data" (bytes) next to "cover" (its MIME type); Library.save
    moves the bytes into their own file so the book JSON stays small."""
    book = read_epub(io.BytesIO(data))
    chapters = []
    for c in book["chapters"]:
        chunks = render_chunks(c["html"], max_chars)
        if chunks:  # skips empty pages (cover, nav)
            chapters.append({"title": c["title"], "chunks": chunks})
    if not chapters:
        raise ValueError("no readable chapters in this EPUB")
    words = sum(len(plain_text(c).split()) for ch in chapters for c in ch["chunks"])
    out = {"id": book_id(data), "title": book["title"] or "Untitled", "author": book["author"],
           "chapters": chapters, "words": words}
    if book.get("cover"):
        out["cover"] = book["cover"]["mime"]
        out["cover_data"] = book["cover"]["data"]
    return out


class Library:
    def __init__(self, root, cache_size=8):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        # Handlers call us from worker threads (asyncio.to_thread): one lock for book files,
        # covers and the progress map, so a save and a progress write can't interleave.
        self._lock = threading.Lock()
        # Parsed-book cache for the reader's hot path (every page turn calls get()): keyed by
        # (mtime, size) so a re-upload or delete invalidates it; tiny LRU, most-recent books first.
        self._cache = {}  # bid -> ((mtime_ns, size), book)
        self._cache_size = cache_size

    def _path(self, bid):
        if not _ID.match(bid):
            raise KeyError(bid)
        return self.root / (bid + ".json")

    def _cover_path(self, bid):
        if not _ID.match(bid):
            raise KeyError(bid)
        return self.root / (bid + ".cover")

    def _meta_path(self, bid):
        if not _ID.match(bid):
            raise KeyError(bid)
        return self.root / (bid + ".meta.json")

    @staticmethod
    def _atomic_write(path, write):
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                write(f)
            os.replace(tmp, path)  # atomic: a crash never leaves half a file
        finally:
            with contextlib.suppress(FileNotFoundError):  # gone after a successful replace
                os.unlink(tmp)

    @staticmethod
    def _row(b: dict) -> dict:
        """The small listing row for a book: counts only, never the chunk text."""
        row = {"id": b["id"], "title": b["title"], "author": b["author"], "chapters": len(b["chapters"]),
               "pages": sum(len(c["chunks"]) for c in b["chapters"]), "words": b.get("words", 0)}
        if b.get("cover"):
            row["cover"] = b["cover"]
        return row

    @staticmethod
    def _toc(b: dict) -> list:
        return [{"title": c["title"], "pages": len(c["chunks"])} for c in b["chapters"]]

    def save(self, book: dict):
        p = self._path(book["id"])
        payload = {k: v for k, v in book.items() if k != "cover_data"}  # bytes never enter the JSON
        cover_data = book.get("cover_data")
        meta = dict(self._row(book), toc=self._toc(book))
        with self._lock:
            self._cache.pop(book["id"], None)  # the (mtime, size) key would catch it, but don't hold stale parses
            if cover_data is not None:
                self._atomic_write(self._cover_path(book["id"]), lambda f: f.write(cover_data))
            self._atomic_write(p, lambda f: f.write(json.dumps(payload, ensure_ascii=False).encode("utf-8")))
            # sidecar so list()/book_info never have to parse the (chunk-heavy) book JSON
            self._atomic_write(self._meta_path(book["id"]),
                               lambda f: f.write(json.dumps(meta, ensure_ascii=False).encode("utf-8")))

    def meta(self, bid) -> dict:
        """Listing row plus "toc" (per-chapter title/page counts), without parsing the big JSON.
        Falls back to the full book for libraries saved before the sidecar existed."""
        try:
            return json.loads(self._meta_path(bid).read_text(encoding="utf-8"))
        except FileNotFoundError:
            b = self.get(bid)  # KeyError for an unknown book; parses the JSON once, then we re-save
            return dict(self._row(b), toc=self._toc(b))
        except ValueError:
            b = self.get(bid)
            return dict(self._row(b), toc=self._toc(b))

    def exists(self, bid) -> bool:
        try:
            return self._path(bid).exists()
        except KeyError:
            return False

    def get(self, bid) -> dict:
        p = self._path(bid)  # validates the id format
        try:
            st = p.stat()
        except FileNotFoundError:
            raise KeyError(bid)
        key = (st.st_mtime_ns, st.st_size)
        with self._lock:
            hit = self._cache.pop(bid, None)
            if hit is not None and hit[0] == key:
                self._cache[bid] = hit  # re-insert at the end: most-recently-used
                return hit[1]
        book = json.loads(p.read_text(encoding="utf-8"))
        with self._lock:
            self._cache[bid] = (key, book)
            while len(self._cache) > self._cache_size:
                self._cache.pop(next(iter(self._cache)))  # evict least-recently-used
        return book

    def cover(self, bid):
        """(mime, bytes) of the book's cover image, or None when the book has none."""
        mime = self.meta(bid).get("cover")  # KeyError for an unknown book; sidecar, not the big JSON
        if not mime:
            return None
        try:
            return mime, self._cover_path(bid).read_bytes()
        except FileNotFoundError:
            return None  # JSON says cover, file is gone: treat as no cover

    def delete(self, bid):
        with self._lock:
            self._cache.pop(bid, None)
            try:
                self._path(bid).unlink()
            except FileNotFoundError:
                raise KeyError(bid)
            with contextlib.suppress(FileNotFoundError):
                self._cover_path(bid).unlink()
            with contextlib.suppress(FileNotFoundError):
                self._meta_path(bid).unlink()
            self._drop_reading_state(bid)

    def _drop_reading_state(self, bid):
        """Forget progress and bookmarks for a book (caller holds the lock). Used by delete and
        by re-chunking: page numbers move, so old positions are meaningless."""
        prog = self._load_progress()
        if bid in prog:
            del prog[bid]
            self._save_progress(prog)
        marks = self._load_marks()
        if bid in marks:
            del marks[bid]
            self._save_marks(marks)

    def reset_reading_state(self, bid):
        self._path(bid)  # KeyError for an unknown book
        with self._lock:
            self._drop_reading_state(bid)

    def list(self):
        out = []
        for p in sorted(self.root.glob("*.json")):
            if not _ID.match(p.stem) or p.stem in ("progress", "bookmarks"):
                continue
            # Prefer the tiny meta sidecar: the book JSON itself carries every rendered chunk
            # and can be megabytes, which listing must not parse.
            try:
                meta = json.loads(self._meta_path(p.stem).read_text(encoding="utf-8"))
                row = {k: v for k, v in meta.items() if k != "toc"}
            except (ValueError, FileNotFoundError):
                try:
                    row = self._row(json.loads(p.read_text(encoding="utf-8")))  # legacy library, no sidecar yet
                except (ValueError, KeyError, FileNotFoundError):
                    continue  # unreadable, or deleted since the glob
            out.append(row)
        return sorted(out, key=lambda b: b["title"].lower())

    # ---- bookmarks: {book id: [{"ch", "page", "note", "at"}]} in bookmarks.json

    def _marks_path(self):
        return self.root / "bookmarks.json"

    def _load_marks(self):
        try:
            data = json.loads(self._marks_path().read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (ValueError, FileNotFoundError):
            return {}

    def _save_marks(self, marks):
        self._atomic_write(self._marks_path(),
                           lambda f: f.write(json.dumps(marks, ensure_ascii=False).encode("utf-8")))

    def get_bookmarks(self, bid):
        self._path(bid)
        with self._lock:
            return self._load_marks().get(bid, [])

    def add_bookmark(self, bid, ch, page, note) -> dict:
        self._path(bid)
        entry = {"ch": ch, "page": page, "note": note, "at": time.time()}
        with self._lock:
            marks = self._load_marks()
            lst = marks.setdefault(bid, [])
            if len(lst) >= MAX_BOOKMARKS:
                raise ValueError("bookmark limit reached (%d)" % MAX_BOOKMARKS)
            lst.append(entry)
            self._save_marks(marks)
        return entry

    def del_bookmark(self, bid, index):
        self._path(bid)
        with self._lock:
            marks = self._load_marks()
            lst = marks.get(bid, [])
            if not (0 <= index < len(lst)):
                raise KeyError(index)
            entry = lst.pop(index)
            self._save_marks(marks)
        return entry

    # ---- reading progress: {book id: {"ch", "page", "at"}} in progress.json

    def _progress_path(self):
        return self.root / "progress.json"

    def _load_progress(self):
        try:
            data = json.loads(self._progress_path().read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (ValueError, FileNotFoundError):
            return {}  # corrupt or missing: start empty rather than refuse to work

    def _save_progress(self, prog):
        self._atomic_write(self._progress_path(),
                           lambda f: f.write(json.dumps(prog, ensure_ascii=False).encode("utf-8")))

    def get_progress(self, bid):
        self._path(bid)  # validates the id format
        with self._lock:
            return self._load_progress().get(bid)

    def set_progress(self, bid, ch, page) -> dict:
        self._path(bid)
        entry = {"ch": ch, "page": page, "at": time.time()}
        with self._lock:
            prog = self._load_progress()
            prog[bid] = entry
            self._save_progress(prog)
        return entry
