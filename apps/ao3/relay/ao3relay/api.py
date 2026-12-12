"""HTTP API the phone talks to (JSON over plain HTTP behind nginx's TLS). All /v1 paths except health need X-Relay-Key."""
import asyncio
import base64
import hmac
import time

from aiohttp import web

from .library import Library, build_book
from .render import chunk_paragraphs, search_book

MAX_UPLOAD = 25 * 1024 * 1024
MIN_CHARS = 1000    # page size the phone asks for with ?chars= (clamped into [MIN_CHARS, MAX_CHARS])
MAX_CHARS = 20000
MAX_QUERY = 120     # longest search string accepted
MAX_NOTE = 120      # longest bookmark note
MAX_GLOBAL_HITS = 100  # cap for /v1/search across all books (per-book search stays at 25)
MAX_INLINE_COVER = 1_500_000  # cover bytes served as base64 JSON for QML Image data: URIs
UPLOAD_MIN_INTERVAL = 5.0     # seconds between uploads per key (the relay is public-facing behind nginx)
SEARCH_MIN_INTERVAL = 2.0     # /v1/search scans every book's pages: the expensive read endpoint


class _RateLimit:
    """One call per `interval` per key. In-memory: a restart resets it, which is fine."""

    def __init__(self, interval):
        self.interval = interval
        self._last = {}

    def allow(self, key) -> bool:
        now = time.monotonic()
        last = self._last.get(key)
        if last is not None and now - last < self.interval:
            return False
        self._last[key] = now
        return True


_uploads = _RateLimit(UPLOAD_MIN_INTERVAL)
_searches = _RateLimit(SEARCH_MIN_INTERVAL)

UPLOAD_PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Symao3</title>
<style>body{font-family:sans-serif;max-width:34em;margin:1em auto;padding:0 .5em}li{margin:.4em 0}
button{margin-left:.5em}pre{white-space:pre-wrap;background:#eee;padding:.5em}</style>
<h3>Symao3 — EPUB library</h3>
<p>Relay key: <input id=k type=password size=40></p>
<p><input id=f type=file accept=".epub"> <button onclick=up()>Upload</button> <span id=s></span></p>
<pre id=o></pre>
<ul id=lib></ul>
<script>
function key(){return document.getElementById('k').value}
function up(){var f=document.getElementById('f').files[0];if(!f)return;
document.getElementById('s').textContent='uploading…';
fetch('/v1/upload',{method:'POST',headers:{'X-Relay-Key':key()},body:f})
.then(function(r){return r.text().then(function(t){return {s:r.status,t:t}})})
.then(function(r){document.getElementById('o').textContent=r.t;
document.getElementById('s').textContent=r.s===200?'uploaded':'failed ('+r.s+')';list()})}
function del(id){fetch('/v1/book/'+id,{method:'DELETE',headers:{'X-Relay-Key':key()}}).then(list)}
function rechunk(id){var n=prompt('Page size in characters (1000-20000, default 5000):','5000');if(!n)return;
fetch('/v1/book/'+id+'/rechunk?chars='+encodeURIComponent(n),{method:'POST',headers:{'X-Relay-Key':key()}})
.then(function(r){return r.text().then(function(t){return {s:r.status,t:t}})})
.then(function(r){document.getElementById('o').textContent=r.s===200?'re-chunked (progress and bookmarks reset): '+r.t:'failed ('+r.s+') '+r.t;list()})}
function list(){fetch('/v1/library',{headers:{'X-Relay-Key':key()}}).then(function(r){return r.json()})
.then(function(d){var u=document.getElementById('lib');u.textContent='';
(d.books||[]).forEach(function(b){var li=document.createElement('li');
li.textContent=b.title+(b.author?' — '+b.author:'')+' · '+b.chapters+' ch'+(b.pages?', '+b.pages+' p':'')
+(b.words?', '+b.words+' words':'')+(b.progress?' · at ch '+(b.progress.ch+1)+' p '+(b.progress.page+1):'');
var btn=document.createElement('button');btn.textContent='remove';btn.onclick=function(){del(b.id)};
li.appendChild(btn);
var rb=document.createElement('button');rb.textContent='re-chunk';rb.onclick=function(){rechunk(b.id)};
li.appendChild(rb);u.appendChild(li)})})}
list();
</script>"""


def _chapter_page(book, n, page):
    if n < 0 or page < 0:  # a negative index would silently wrap to the end of the list
        raise IndexError("negative chapter or page")
    chapters = book["chapters"]
    ch = chapters[n]
    pages = len(ch["chunks"])
    prev = nxt = None
    if page > 0:
        prev = {"ch": n, "page": page - 1}
    elif n > 0:
        prev = {"ch": n - 1, "page": len(chapters[n - 1]["chunks"]) - 1}
    if page < pages - 1:
        nxt = {"ch": n, "page": page + 1}
    elif n < len(chapters) - 1:
        nxt = {"ch": n + 1, "page": 0}
    return {"ch": n, "chapters": len(chapters), "title": ch["title"], "page": page, "pages": pages,
            "book_pages": sum(len(c["chunks"]) for c in chapters), "book_words": book.get("words", 0),
            "text": ch["chunks"][page], "prev": prev, "next": nxt}


def make_app(data_dir, key: str) -> web.Application:
    if len(key) < 16:
        raise ValueError("relay key must be at least 16 characters")
    lib = Library(data_dir)

    @web.middleware
    async def auth(request, handler):
        if request.path.startswith("/v1/") and request.path != "/v1/health":
            got = request.headers.get("X-Relay-Key", "")
            if not hmac.compare_digest(got.encode(), key.encode()):
                return web.json_response({"error": "bad key"}, status=403)
        return await handler(request)

    @web.middleware
    async def cache_headers(request, handler):
        resp = await handler(request)
        if request.method == "GET" and request.path.startswith("/v1/book/"):
            if request.path.endswith("/cover"):
                # The cover file never changes for a book id: safe to cache anywhere.
                resp.headers.setdefault("Cache-Control", "max-age=3600")
            else:
                # Chapter text changes on re-chunk and book_info carries live progress:
                # must-revalidate so no cache ever serves a stale page or position.
                resp.headers.setdefault("Cache-Control", "no-cache")
        return resp

    # aiohttp handlers must be coroutines even when nothing is awaited (hence NOSONAR)
    async def health(_):  # NOSONAR
        return web.json_response({"ok": True})

    async def upload_page(_):  # NOSONAR
        return web.Response(text=UPLOAD_PAGE, content_type="text/html")

    async def upload(request):
        if not _uploads.allow(request.headers.get("X-Relay-Key", "")):
            return web.json_response({"error": "slow down: one upload per %d seconds" % UPLOAD_MIN_INTERVAL},
                                     status=429)
        data = await request.read()
        if not data:
            return web.json_response({"error": "empty body"}, status=400)
        raw_chars = request.query.get("chars")
        if raw_chars is None:
            max_chars = 5000
        else:
            try:
                max_chars = min(MAX_CHARS, max(MIN_CHARS, int(raw_chars)))
            except ValueError:
                return web.json_response({"error": "chars must be an integer"}, status=400)
        try:
            book = await asyncio.to_thread(build_book, data, max_chars)
        except Exception as e:  # bad zip, bad xml, too large, no chapters: the user's file is the problem
            return web.json_response({"error": "cannot import: %s" % e}, status=400)
        # Library I/O reads and writes whole books: keep it off the event loop so health checks stay responsive.
        # Library is safe to call from threads: saves are atomic (tmp file + os.replace) and guarded by a lock.
        await asyncio.to_thread(lib.save, book)
        return web.json_response({"id": book["id"], "title": book["title"], "chapters": len(book["chapters"]),
                                  "pages": sum(len(c["chunks"]) for c in book["chapters"]),
                                  "words": book.get("words", 0), "cover": book.get("cover")})

    async def rechunk(request):
        """Re-page an existing book (POST /v1/book/<id>/rechunk?chars=N) without re-uploading.
        Page numbers move, so the book's progress and bookmarks are reset."""
        if not _uploads.allow(request.headers.get("X-Relay-Key", "")):
            return web.json_response({"error": "slow down: one rechunk per %d seconds" % UPLOAD_MIN_INTERVAL},
                                     status=429)
        bid = request.match_info["id"]
        try:
            raw = request.query.get("chars")
            if raw is None:
                return web.json_response({"error": "chars query parameter required"}, status=400)
            max_chars = min(MAX_CHARS, max(MIN_CHARS, int(raw)))
        except ValueError:
            return web.json_response({"error": "chars must be an integer"}, status=400)

        def work():
            b = lib.get(bid)  # KeyError -> 404 below
            for ch in b["chapters"]:
                # chunks were joined with <br/><br/> between paragraphs, so splitting on it
                # recovers the paragraph list exactly (a paragraph's own <br/>s are single)
                paras = []
                for c in ch["chunks"]:
                    paras.extend(c.split("<br/><br/>"))
                ch["chunks"] = chunk_paragraphs(paras, max_chars)
            lib.save(b)  # same id: content-addressed by the original EPUB bytes
            lib.reset_reading_state(bid)
            return b

        try:
            b = await asyncio.to_thread(work)
        except KeyError:
            raise web.HTTPNotFound(text='{"error":"no such book"}', content_type="application/json")
        return web.json_response({"ok": True, "id": b["id"], "chars": max_chars,
                                  "chapters": len(b["chapters"]),
                                  "pages": sum(len(c["chunks"]) for c in b["chapters"])})

    async def library(_):
        books = await asyncio.to_thread(lib.list)
        for b in books:  # where the reader stopped, so the list can show "continue" without opening the book
            b["progress"] = await asyncio.to_thread(lib.get_progress, b["id"])
        return web.json_response({"books": books})

    async def _book(request):
        try:
            return await asyncio.to_thread(lib.get, request.match_info["id"])
        except KeyError:
            raise web.HTTPNotFound(text='{"error":"no such book"}', content_type="application/json")

    async def book_info(request):
        bid = request.match_info["id"]
        try:
            m = await asyncio.to_thread(lib.meta, bid)  # sidecar: no chunk-heavy JSON parse
        except KeyError:
            raise web.HTTPNotFound(text='{"error":"no such book"}', content_type="application/json")
        return web.json_response({"id": m["id"], "title": m["title"], "author": m["author"],
                                  "cover": m.get("cover"),
                                  "progress": await asyncio.to_thread(lib.get_progress, bid),
                                  "bookmarks": await asyncio.to_thread(lib.get_bookmarks, bid),
                                  "pages": m["pages"],
                                  "words": m.get("words", 0),
                                  "chapters": m["toc"]})

    async def chapter(request):
        b = await _book(request)
        try:
            n = int(request.match_info["n"])
            page = int(request.query.get("page", "0"))
            return web.json_response(_chapter_page(b, n, page))
        except (ValueError, IndexError):
            raise web.HTTPNotFound(text='{"error":"no such chapter or page"}', content_type="application/json")

    async def delete(request):
        try:
            await asyncio.to_thread(lib.delete, request.match_info["id"])
        except KeyError:
            raise web.HTTPNotFound(text='{"error":"no such book"}', content_type="application/json")
        return web.json_response({"ok": True})

    async def _meta_or_404(request):
        try:
            return await asyncio.to_thread(lib.meta, request.match_info["id"])
        except KeyError:
            raise web.HTTPNotFound(text='{"error":"no such book"}', content_type="application/json")

    async def set_progress(request):
        bid = request.match_info["id"]
        m = await _meta_or_404(request)  # sidecar has the chapter/page bounds; no big JSON parse
        try:
            body = await request.json()
            ch = int(body["ch"])
            page = int(body["page"])
        except (ValueError, TypeError, KeyError):
            return web.json_response({"error": "body must be JSON with integer ch and page"}, status=400)
        toc = m["toc"]
        if not (0 <= ch < len(toc)) or not (0 <= page < toc[ch]["pages"]):
            return web.json_response({"error": "no such chapter or page"}, status=400)
        prog = await asyncio.to_thread(lib.set_progress, bid, ch, page)
        return web.json_response({"ok": True, "progress": prog})

    async def add_bookmark(request):
        bid = request.match_info["id"]
        m = await _meta_or_404(request)
        try:
            body = await request.json()
            ch = int(body["ch"])
            page = int(body["page"])
            note = str(body.get("note", ""))[:MAX_NOTE]
        except (ValueError, TypeError, KeyError):
            return web.json_response({"error": "body must be JSON with integer ch and page"}, status=400)
        toc = m["toc"]
        if not (0 <= ch < len(toc)) or not (0 <= page < toc[ch]["pages"]):
            return web.json_response({"error": "no such chapter or page"}, status=400)
        try:
            entry = await asyncio.to_thread(lib.add_bookmark, bid, ch, page, note)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
        return web.json_response({"ok": True, "bookmark": entry})

    async def del_bookmark(request):
        bid = request.match_info["id"]
        if not await asyncio.to_thread(lib.exists, bid):
            raise web.HTTPNotFound(text='{"error":"no such book"}', content_type="application/json")
        try:
            index = int(request.match_info["i"])
        except ValueError:
            raise web.HTTPNotFound(text='{"error":"no such bookmark"}', content_type="application/json")
        try:
            await asyncio.to_thread(lib.del_bookmark, bid, index)
        except KeyError:
            raise web.HTTPNotFound(text='{"error":"no such bookmark"}', content_type="application/json")
        return web.json_response({"ok": True})

    async def cover(request):
        bid = request.match_info["id"]
        try:
            c = await asyncio.to_thread(lib.cover, bid)  # KeyError -> 404 below
        except KeyError:
            raise web.HTTPNotFound(text='{"error":"no such book"}', content_type="application/json")
        if c is None:
            raise web.HTTPNotFound(text='{"error":"no cover"}', content_type="application/json")
        mime, data = c
        if request.query.get("inline") == "1":
            # QML Image can't send the X-Relay-Key header, so the phone asks for the cover as a
            # base64 data: URI instead. Capped: a huge cover would choke the phone's JSON parser.
            if len(data) > MAX_INLINE_COVER:
                return web.json_response({"error": "cover too large to inline"}, status=413)
            return web.json_response({"mime": mime, "b64": base64.b64encode(data).decode("ascii")})
        return web.Response(body=data, content_type=mime)

    async def search(request):
        b = await _book(request)
        q = request.query.get("q", "").strip()
        if not q or len(q) > MAX_QUERY:
            return web.json_response({"error": "q must be 1..%d characters" % MAX_QUERY}, status=400)
        results = await asyncio.to_thread(search_book, b["chapters"], q)
        return web.json_response({"q": q, "results": results})

    async def search_all(request):
        """Search every book in the library: [{book, title, ch, page, snippet}]. Rate-limited:
        this scans every page of every book, so it is the one read endpoint worth throttling."""
        if not _searches.allow(request.headers.get("X-Relay-Key", "")):
            return web.json_response({"error": "slow down: one global search per %d seconds" % SEARCH_MIN_INTERVAL},
                                     status=429)
        q = request.query.get("q", "").strip()
        if not q or len(q) > MAX_QUERY:
            return web.json_response({"error": "q must be 1..%d characters" % MAX_QUERY}, status=400)

        def work():
            out = []
            for row in lib.list():
                if len(out) >= MAX_GLOBAL_HITS:
                    break
                b = lib.get(row["id"])
                for hit in search_book(b["chapters"], q, limit=MAX_GLOBAL_HITS - len(out)):
                    hit = dict(hit)
                    hit["book"] = row["id"]
                    hit["title"] = row["title"]
                    out.append(hit)
            return out

        return web.json_response({"q": q, "results": await asyncio.to_thread(work)})

    app = web.Application(middlewares=[auth, cache_headers], client_max_size=MAX_UPLOAD)
    app.add_routes([
        web.get("/v1/health", health),
        web.get("/upload", upload_page),
        web.post("/v1/upload", upload),
        web.post("/v1/book/{id}/rechunk", rechunk),
        web.get("/v1/library", library),
        web.get("/v1/book/{id}", book_info),
        web.get("/v1/book/{id}/ch/{n}", chapter),
        web.get("/v1/book/{id}/cover", cover),
        web.get("/v1/book/{id}/search", search),
        web.get("/v1/search", search_all),
        web.post("/v1/book/{id}/progress", set_progress),
        web.post("/v1/book/{id}/bookmark", add_bookmark),
        web.delete("/v1/book/{id}/bookmark/{i}", del_bookmark),
        web.delete("/v1/book/{id}", delete),
    ])
    return app
