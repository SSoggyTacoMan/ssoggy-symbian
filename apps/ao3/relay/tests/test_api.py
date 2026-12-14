import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer

import ao3relay.api as api_mod
from ao3relay.api import make_app
from test_relay import _make_epub

KEY = "k" * 20
H = {"X-Relay-Key": KEY}


@pytest.fixture(autouse=True)
def no_rate_limits(monkeypatch):
    # most tests upload/search back to back; the rate limits get their own tests below
    monkeypatch.setattr(api_mod._uploads, "interval", 0.0)
    monkeypatch.setattr(api_mod._searches, "interval", 0.0)


def run(tmp_path, scenario):
    async def go():
        async with TestClient(TestServer(make_app(tmp_path / "data", KEY))) as c:
            return await scenario(c)

    return asyncio.run(go())


def test_health_open_everything_else_needs_key(tmp_path):
    async def s(c):
        assert (await c.get("/v1/health")).status == 200
        assert (await c.get("/v1/library")).status == 403
        assert (await c.get("/v1/library", headers={"X-Relay-Key": "wrong"})).status == 403
        assert (await c.get("/v1/library", headers=H)).status == 200

    run(tmp_path, s)


def test_short_key_refused(tmp_path):
    import pytest

    with pytest.raises(ValueError):
        make_app(tmp_path, "short")


def test_upload_page_lists_and_deletes_books(tmp_path):
    async def s(c):
        r = await c.get("/upload")  # the page itself is open, like /v1/health
        assert r.status == 200
        page = await r.text()
        assert "/v1/library" in page and "DELETE" in page and "/v1/upload" in page

    run(tmp_path, s)


def test_upload_read_and_navigate(tmp_path):
    epub = tmp_path / "w.epub"
    # chapter "Two" (first in the spine) is long enough to need several pages
    _make_epub(epub, "<html><body><h2>Two</h2>" + "".join("<p>%s</p>" % ("w" * 900) for _ in range(12)) + "</body></html>")

    async def s(c):
        r = await c.post("/v1/upload", data=epub.read_bytes(), headers=H)
        assert r.status == 200
        info = await r.json()
        assert info["title"] == "T" and info["chapters"] == 2
        assert info["pages"] == 4 and info["words"] == 15  # upload answer carries the totals
        bid = info["id"]

        lib = await (await c.get("/v1/library", headers=H)).json()
        assert lib["books"] == [{"id": bid, "title": "T", "author": "Au", "chapters": 2, "pages": 4,
                                 "words": 15, "progress": None}]  # "Two"+12 paras and "One"+"first"

        b = await (await c.get("/v1/book/" + bid, headers=H)).json()
        assert [x["title"] for x in b["chapters"]] == ["Two", "One"]
        assert b["chapters"][0]["pages"] >= 2

        p0 = await (await c.get("/v1/book/%s/ch/0" % bid, headers=H)).json()
        assert p0["prev"] is None and p0["next"] == {"ch": 0, "page": 1}
        assert p0["book_words"] == 15 and p0["book_pages"] == 4  # for the phone's "min left"
        last = await (await c.get("/v1/book/%s/ch/0?page=%d" % (bid, p0["pages"] - 1), headers=H)).json()
        assert last["next"] == {"ch": 1, "page": 0}
        end = await (await c.get("/v1/book/%s/ch/1" % bid, headers=H)).json()
        assert end["next"] is None and end["prev"]["ch"] == 0 and "first" in end["text"]

        assert (await c.get("/v1/book/%s/ch/9" % bid, headers=H)).status == 404
        assert (await c.get("/v1/book/%s/ch/0?page=99" % bid, headers=H)).status == 404
        assert (await c.delete("/v1/book/" + bid, headers=H)).status == 200
        assert (await c.get("/v1/book/" + bid, headers=H)).status == 404

    run(tmp_path, s)


def test_bad_uploads_and_path_traversal(tmp_path):
    async def s(c):
        assert (await c.post("/v1/upload", data=b"", headers=H)).status == 400
        assert (await c.post("/v1/upload", data=b"not a zip", headers=H)).status == 400
        for bad in ("..%2f..%2fetc%2fpasswd", "ZZZZZZZZZZZZZZZZ", "0" * 17):
            assert (await c.get("/v1/book/" + bad, headers=H)).status == 404

    run(tmp_path, s)


async def _upload(c, tmp_path, name="w.epub", **kw):
    epub = tmp_path / name
    _make_epub(epub, **kw)
    r = await c.post("/v1/upload", data=epub.read_bytes(), headers=H)
    assert r.status == 200
    return (await r.json())["id"]


def test_progress_roundtrip_and_cleanup(tmp_path):
    async def s(c):
        bid = await _upload(c, tmp_path)
        b = await (await c.get("/v1/book/" + bid, headers=H)).json()
        assert b["progress"] is None and b["cover"] is None

        r = await c.post("/v1/book/%s/progress" % bid, json={"ch": 1, "page": 0}, headers=H)
        assert r.status == 200
        prog = (await r.json())["progress"]
        assert prog["ch"] == 1 and prog["page"] == 0 and prog["at"] > 0

        b = await (await c.get("/v1/book/" + bid, headers=H)).json()
        assert b["progress"]["ch"] == 1
        lib = await (await c.get("/v1/library", headers=H)).json()
        assert lib["books"][0]["progress"]["page"] == 0

        # out-of-range and malformed writes are refused, not clamped silently
        assert (await c.post("/v1/book/%s/progress" % bid, json={"ch": 99, "page": 0}, headers=H)).status == 400
        assert (await c.post("/v1/book/%s/progress" % bid, json={"ch": 0, "page": 99}, headers=H)).status == 400
        assert (await c.post("/v1/book/%s/progress" % bid, data="not json", headers=H)).status == 400
        assert (await c.post("/v1/book/%s/progress" % bid, json={"ch": "x"}, headers=H)).status == 400
        assert (await c.post("/v1/book/deadbeefdeadbeef/progress", json={"ch": 0, "page": 0}, headers=H)).status == 404

        # deleting the book also forgets its progress
        assert (await c.delete("/v1/book/" + bid, headers=H)).status == 200
        assert (await c.post("/v1/book/%s/progress" % bid, json={"ch": 0, "page": 0}, headers=H)).status == 404

    run(tmp_path, s)


def test_search_endpoint(tmp_path):
    async def s(c):
        long_ch = "<html><body><h2>Two</h2>" + "".join("<p>%s</p>" % ("w" * 900) for _ in range(12)) + \
                  "<p>a needle in the haystack</p></body></html>"
        bid = await _upload(c, tmp_path, c2_html=long_ch)
        r = await c.get("/v1/book/%s/search?q=needle" % bid, headers=H)
        assert r.status == 200
        res = (await r.json())["results"]
        assert len(res) == 1 and res[0]["ch"] == 0 and "needle in the haystack" in res[0]["snippet"]
        # case-insensitive, no match, and bad queries
        assert len((await (await c.get("/v1/book/%s/search?q=NEEDLE" % bid, headers=H)).json())["results"]) == 1
        assert (await (await c.get("/v1/book/%s/search?q=zebra" % bid, headers=H)).json())["results"] == []
        assert (await c.get("/v1/book/%s/search" % bid, headers=H)).status == 400
        assert (await c.get("/v1/book/%s/search?q=%s" % (bid, "x" * 121), headers=H)).status == 400
        assert (await c.get("/v1/book/deadbeefdeadbeef/search?q=x", headers=H)).status == 404

    run(tmp_path, s)


def test_only_the_cover_is_immutable_cacheable(tmp_path):
    async def s(c):
        bid = await _upload(c, tmp_path, cover="meta")  # a book that actually has a cover
        # the cover never changes for a book id: cacheable anywhere
        r = await c.get("/v1/book/%s/cover" % bid, headers=H)
        assert r.status == 200
        assert r.headers.get("Cache-Control") == "max-age=3600"
        # chapter text changes on re-chunk, book_info carries live progress, search is a query:
        # all must revalidate so no cache serves a stale page or position
        for path in ("/v1/book/%s/ch/0" % bid, "/v1/book/" + bid, "/v1/book/%s/search?q=x" % bid):
            r = await c.get(path, headers=H)
            assert r.headers.get("Cache-Control") == "no-cache", path
        # and not the library (progress changes) or writes
        assert "Cache-Control" not in (await c.get("/v1/library", headers=H)).headers
        assert "Cache-Control" not in (await c.post("/v1/book/%s/progress" % bid, json={"ch": 0, "page": 0},
                                                   headers=H)).headers

    run(tmp_path, s)


def test_global_search_across_books(tmp_path):
    async def s(c):
        a = await _upload(c, tmp_path, "a.epub", c2_html="<html><body><h2>Two</h2><p>a needle in book A</p></body></html>")
        await _upload(c, tmp_path, "b.epub", c2_html="<html><body><h2>Two</h2><p>nothing here</p></body></html>")
        c2 = await _upload(c, tmp_path, "c.epub", c2_html="<html><body><h2>Two</h2><p>another NEEDLE in book C</p></body></html>")
        r = await c.get("/v1/search?q=needle", headers=H)
        assert r.status == 200
        res = (await r.json())["results"]
        assert sorted(x["book"] for x in res) == sorted([a, c2])  # case-insensitive, both books
        assert all("title" in x and "snippet" in x for x in res)
        assert (await c.get("/v1/search?q=", headers=H)).status == 400
        assert (await c.get("/v1/search", headers=H)).status == 400

    run(tmp_path, s)


def test_global_search_caps_total_hits(tmp_path, monkeypatch):
    async def s(c):
        body = "<html><body><h2>C</h2>" + "".join("<p>hit %d needle</p>" % i for i in range(60)) + "</body></html>"
        await _upload(c, tmp_path, c2_html=body)
        monkeypatch.setattr(api_mod, "MAX_GLOBAL_HITS", 10)
        res = (await (await c.get("/v1/search?q=needle", headers=H)).json())["results"]
        assert len(res) == 10  # bounded, not 60

    run(tmp_path, s)


def test_global_search_is_rate_limited(tmp_path, monkeypatch):
    async def s(c):
        await _upload(c, tmp_path)
        monkeypatch.setattr(api_mod._searches, "interval", 30.0)
        api_mod._searches._last.clear()
        assert (await c.get("/v1/search?q=x", headers=H)).status == 200
        r = await c.get("/v1/search?q=x", headers=H)
        assert r.status == 429
        # per-book search and other endpoints are not throttled by the global-search limiter
        bid = (await (await c.get("/v1/library", headers=H)).json())["books"][0]["id"]
        assert (await c.get("/v1/book/%s/search?q=x" % bid, headers=H)).status == 200

    run(tmp_path, s)


def test_bookmarks_roundtrip_limit_and_cleanup(tmp_path, monkeypatch):
    async def s(c):
        bid = await _upload(c, tmp_path)
        b = await (await c.get("/v1/book/" + bid, headers=H)).json()
        assert b["bookmarks"] == []

        r = await c.post("/v1/book/%s/bookmark" % bid, json={"ch": 1, "page": 0, "note": "the good part"}, headers=H)
        assert r.status == 200
        bm = (await r.json())["bookmark"]
        assert bm["ch"] == 1 and bm["note"] == "the good part" and bm["at"] > 0

        b = await (await c.get("/v1/book/" + bid, headers=H)).json()
        assert len(b["bookmarks"]) == 1 and b["bookmarks"][0]["note"] == "the good part"

        # bad writes refused
        assert (await c.post("/v1/book/%s/bookmark" % bid, json={"ch": 99, "page": 0}, headers=H)).status == 400
        assert (await c.post("/v1/book/%s/bookmark" % bid, data="nope", headers=H)).status == 400
        assert (await c.post("/v1/book/deadbeefdeadbeef/bookmark", json={"ch": 0, "page": 0}, headers=H)).status == 404

        # delete by index; bad index is a 404
        assert (await c.delete("/v1/book/%s/bookmark/0" % bid, headers=H)).status == 200
        assert (await c.delete("/v1/book/%s/bookmark/0" % bid, headers=H)).status == 404
        # note is capped
        r = await c.post("/v1/book/%s/bookmark" % bid, json={"ch": 0, "page": 0, "note": "x" * 500}, headers=H)
        assert len((await r.json())["bookmark"]["note"]) == 120
        # limit enforced
        monkeypatch.setattr("ao3relay.library.MAX_BOOKMARKS", 2)
        await c.post("/v1/book/%s/bookmark" % bid, json={"ch": 0, "page": 0}, headers=H)
        assert (await c.post("/v1/book/%s/bookmark" % bid, json={"ch": 0, "page": 0}, headers=H)).status == 400
        # deleting the book forgets its bookmarks
        await c.delete("/v1/book/" + bid, headers=H)
        assert (await c.post("/v1/book/%s/bookmark" % bid, json={"ch": 0, "page": 0}, headers=H)).status == 404

    run(tmp_path, s)


def test_cover_endpoint(tmp_path):
    async def s(c):
        bid = await _upload(c, tmp_path, "cov.epub", cover="meta")
        b = await (await c.get("/v1/book/" + bid, headers=H)).json()
        assert b["cover"] == "image/png"
        lib = await (await c.get("/v1/library", headers=H)).json()
        assert lib["books"][0]["cover"] == "image/png"
        r = await c.get("/v1/book/%s/cover" % bid, headers=H)
        assert r.status == 200 and r.headers["Content-Type"].startswith("image/png")
        assert (await r.read()).startswith(b"\x89PNG")
        # inline form for QML Image (which cannot send the key header): base64 data URI payload
        import base64
        r = await c.get("/v1/book/%s/cover?inline=1" % bid, headers=H)
        assert r.status == 200
        j = await r.json()
        assert j["mime"] == "image/png" and base64.b64decode(j["b64"]).startswith(b"\x89PNG")

        plain = await _upload(c, tmp_path, "plain.epub")
        assert (await c.get("/v1/book/%s/cover" % plain, headers=H)).status == 404
        assert (await c.get("/v1/book/deadbeefdeadbeef/cover", headers=H)).status == 404
        # deleting the book removes the cover too
        assert (await c.delete("/v1/book/" + bid, headers=H)).status == 200
        assert (await c.get("/v1/book/%s/cover" % bid, headers=H)).status == 404

    run(tmp_path, s)


def test_upload_chars_parameter(tmp_path):
    async def s(c):
        # different bytes per upload: the book id is the hash of the file, so identical bytes would
        # be the same book and the second upload would overwrite the first
        body = "<html><body><h2>Two</h2>" + "".join("<p>%s</p>" % ("w" * 900) for _ in range(12)) + "</body></html>"
        small = await _upload(c, tmp_path, "s.epub", c2_html=body)
        tight_body = body.replace("w" * 900, "v" * 900)
        epub = tmp_path / "t.epub"
        _make_epub(epub, c2_html=tight_body)
        # ?chars= clamps into range; a non-integer is a 400
        r = await c.post("/v1/upload?chars=1200", data=epub.read_bytes(), headers=H)
        assert r.status == 200
        tight = (await r.json())["id"]
        assert tight != small
        assert (await c.post("/v1/upload?chars=abc", data=b"x", headers=H)).status == 400
        b_small = await (await c.get("/v1/book/%s/ch/0" % small, headers=H)).json()
        b_tight = await (await c.get("/v1/book/%s/ch/0" % tight, headers=H)).json()
        assert b_tight["pages"] > b_small["pages"]  # smaller pages -> more of them

    run(tmp_path, s)


def test_rechunk_repages_and_resets_reading_state(tmp_path):
    async def s(c):
        long_ch = "<html><body><h2>Two</h2>" + "".join("<p>%s</p>" % ("w" * 900) for _ in range(12)) + "</body></html>"
        bid = await _upload(c, tmp_path, c2_html=long_ch)
        before = await (await c.get("/v1/book/%s/ch/0" % bid, headers=H)).json()
        assert before["pages"] >= 2
        # leave progress + a bookmark, then rechunk with a bigger page size
        await c.post("/v1/book/%s/progress" % bid, json={"ch": 0, "page": 1}, headers=H)
        await c.post("/v1/book/%s/bookmark" % bid, json={"ch": 0, "page": 0, "note": "x"}, headers=H)
        r = await c.post("/v1/book/%s/rechunk?chars=20000" % bid, headers=H)
        assert r.status == 200
        info = await r.json()
        assert info["ok"] and info["chars"] == 20000 and info["id"] == bid
        after = await (await c.get("/v1/book/%s/ch/0" % bid, headers=H)).json()
        assert after["pages"] < before["pages"]  # bigger pages -> fewer of them
        assert after["book_pages"] == info["pages"]
        # text is unchanged (same words, same content), only the paging moved
        assert after["book_words"] == before["book_words"]
        # progress and bookmarks were reset (page numbers moved)
        b = await (await c.get("/v1/book/" + bid, headers=H)).json()
        assert b["progress"] is None and b["bookmarks"] == []
        # meta sidecar agrees with the new paging
        lib = await (await c.get("/v1/library", headers=H)).json()
        assert lib["books"][0]["pages"] == info["pages"]
        # bad input
        assert (await c.post("/v1/book/%s/rechunk" % bid, headers=H)).status == 400
        assert (await c.post("/v1/book/%s/rechunk?chars=abc" % bid, headers=H)).status == 400
        assert (await c.post("/v1/book/ffffffffffffffff/rechunk?chars=5000", headers=H)).status == 404

    run(tmp_path, s)


def test_upload_rate_limited_per_key(tmp_path, monkeypatch):
    async def s(c):
        epub = tmp_path / "w.epub"
        _make_epub(epub)
        monkeypatch.setattr(api_mod._uploads, "interval", 30.0)
        api_mod._uploads._last.clear()  # the limiter is module-global and earlier tests used this key
        r = await c.post("/v1/upload", data=epub.read_bytes(), headers=H)
        assert r.status == 200
        # same key again within the interval -> 429
        r2 = await c.post("/v1/upload", data=epub.read_bytes(), headers=H)
        assert r2.status == 429
        # after the interval the same key may upload again
        monkeypatch.setattr(api_mod.time, "monotonic", lambda: 10_000.0)
        api_mod._uploads._last[KEY] = 0.0
        r3 = await c.post("/v1/upload", data=epub.read_bytes(), headers=H)
        assert r3.status == 200
        # leave no trace: _last[KEY] now holds the mocked 10000.0, and a real monotonic
        # clock below that makes the next test's upload look rate-limited (CI runners)
        api_mod._uploads._last.clear()

    run(tmp_path, s)


def test_negative_chapter_and_page_are_not_found(tmp_path):
    epub = tmp_path / "w.epub"
    _make_epub(epub)

    async def s(c):
        bid = (await (await c.post("/v1/upload", data=epub.read_bytes(), headers=H)).json())["id"]
        assert (await c.get("/v1/book/%s/ch/-1" % bid, headers=H)).status == 404
        assert (await c.get("/v1/book/%s/ch/0?page=-1" % bid, headers=H)).status == 404
        assert (await c.get("/v1/book/%s/ch/0" % bid, headers=H)).status == 200

    run(tmp_path, s)
