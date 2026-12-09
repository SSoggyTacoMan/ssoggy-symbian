import asyncio

from aiohttp.test_utils import TestClient, TestServer

from ao3relay.api import make_app
from test_relay import _make_epub

KEY = "k" * 20
H = {"X-Relay-Key": KEY}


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


def test_upload_read_and_navigate(tmp_path):
    epub = tmp_path / "w.epub"
    # chapter "Two" (first in the spine) is long enough to need several pages
    _make_epub(epub, "<html><body><h2>Two</h2>" + "".join("<p>%s</p>" % ("w" * 900) for _ in range(12)) + "</body></html>")

    async def s(c):
        r = await c.post("/v1/upload", data=epub.read_bytes(), headers=H)
        assert r.status == 200
        info = await r.json()
        assert info["title"] == "T" and info["chapters"] == 2
        bid = info["id"]

        lib = await (await c.get("/v1/library", headers=H)).json()
        assert lib["books"] == [{"id": bid, "title": "T", "author": "Au", "chapters": 2}]

        b = await (await c.get("/v1/book/" + bid, headers=H)).json()
        assert [x["title"] for x in b["chapters"]] == ["Two", "One"]
        assert b["chapters"][0]["pages"] >= 2

        p0 = await (await c.get("/v1/book/%s/ch/0" % bid, headers=H)).json()
        assert p0["prev"] is None and p0["next"] == {"ch": 0, "page": 1}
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


def test_negative_chapter_and_page_are_not_found(tmp_path):
    epub = tmp_path / "w.epub"
    _make_epub(epub)

    async def s(c):
        bid = (await (await c.post("/v1/upload", data=epub.read_bytes(), headers=H)).json())["id"]
        assert (await c.get("/v1/book/%s/ch/-1" % bid, headers=H)).status == 404
        assert (await c.get("/v1/book/%s/ch/0?page=-1" % bid, headers=H)).status == 404
        assert (await c.get("/v1/book/%s/ch/0" % bid, headers=H)).status == 200

    run(tmp_path, s)
