"""HTTP API the phone talks to (JSON over plain HTTP behind nginx's TLS). All /v1 paths except health need X-Relay-Key."""
import asyncio
import hmac

from aiohttp import web

from .library import Library, build_book

MAX_UPLOAD = 25 * 1024 * 1024

UPLOAD_PAGE = """<!doctype html><meta charset=utf-8><title>Symao3 upload</title>
<h3>Add an EPUB to Symao3</h3>
<p>Relay key: <input id=k type=password size=40></p>
<p><input id=f type=file accept=".epub"> <button onclick=up()>Upload</button></p><pre id=o></pre>
<script>
function up(){var f=document.getElementById('f').files[0];if(!f)return;
fetch('/v1/upload',{method:'POST',headers:{'X-Relay-Key':document.getElementById('k').value},body:f})
.then(function(r){return r.text()}).then(function(t){document.getElementById('o').textContent=t})}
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

    # aiohttp handlers must be coroutines even when nothing is awaited (hence NOSONAR)
    async def health(_):  # NOSONAR
        return web.json_response({"ok": True})

    async def upload_page(_):  # NOSONAR
        return web.Response(text=UPLOAD_PAGE, content_type="text/html")

    async def upload(request):
        data = await request.read()
        if not data:
            return web.json_response({"error": "empty body"}, status=400)
        try:
            book = await asyncio.to_thread(build_book, data)
        except Exception as e:  # bad zip, bad xml, too large, no chapters: the user's file is the problem
            return web.json_response({"error": "cannot import: %s" % e}, status=400)
        # Library I/O reads and writes whole books: keep it off the event loop so health checks stay responsive.
        # Library is safe to call from threads: saves are atomic (tmp file + os.replace), the rest only read or unlink.
        await asyncio.to_thread(lib.save, book)
        return web.json_response({"id": book["id"], "title": book["title"], "chapters": len(book["chapters"])})

    async def library(_):
        return web.json_response({"books": await asyncio.to_thread(lib.list)})

    async def _book(request):
        try:
            return await asyncio.to_thread(lib.get, request.match_info["id"])
        except KeyError:
            raise web.HTTPNotFound(text='{"error":"no such book"}', content_type="application/json")

    async def book_info(request):
        b = await _book(request)
        return web.json_response({"id": b["id"], "title": b["title"], "author": b["author"],
                                  "chapters": [{"title": c["title"], "pages": len(c["chunks"])} for c in b["chapters"]]})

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

    app = web.Application(middlewares=[auth], client_max_size=MAX_UPLOAD)
    app.add_routes([
        web.get("/v1/health", health),
        web.get("/upload", upload_page),
        web.post("/v1/upload", upload),
        web.get("/v1/library", library),
        web.get("/v1/book/{id}", book_info),
        web.get("/v1/book/{id}/ch/{n}", chapter),
        web.delete("/v1/book/{id}", delete),
    ])
    return app
