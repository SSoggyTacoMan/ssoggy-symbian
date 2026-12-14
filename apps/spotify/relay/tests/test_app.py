import io

import pytest
from PIL import Image

from symspot_relay.images import ImageCache, is_allowed_image_url

from .conftest import png_bytes

COVER_URL = "https://i.scdn.co/image/ab67616d0000b273abcdef"


async def test_health_is_public(client):
    resp = await client.get("/v1/health")
    assert resp.status == 200
    body = await resp.json()
    assert body["ok"] is True and body["api"] == 1 and body["paired"] is False
    assert isinstance(body["time_ms"], int)


async def test_health_reports_paired(client, auth_headers):
    body = await (await client.get("/v1/health", headers=auth_headers)).json()
    assert body["paired"] is True


@pytest.mark.parametrize(
    "url",
    [
        "",
        "http://i.scdn.co/image/x",  # not https
        "https://example.com/a.jpg",
        "https://i.scdn.co.evil.com/x",
        "https://user@i.scdn.co/x",
        "https://i.scdn.co:8443/x",
        "file:///etc/passwd",
    ],
)
def test_rejects_non_spotify_image_urls(url):
    assert not is_allowed_image_url(url)


def test_accepts_spotify_cdns():
    assert is_allowed_image_url(COVER_URL)
    assert is_allowed_image_url("https://mosaic.scdn.co/640/abc")
    assert is_allowed_image_url("https://image-cdn-ak.spotifycdn.com/image/abc")


async def test_img_needs_pairing(client):
    resp = await client.get("/v1/img", params={"u": COVER_URL})
    assert resp.status == 401


async def test_img_rejects_foreign_host(client, fetch_calls, token):
    resp = await client.get("/v1/img", params={"u": "https://example.com/a.jpg", "t": token})
    assert resp.status == 400
    assert fetch_calls == []


async def test_img_rejects_bad_size(client, token):
    resp = await client.get("/v1/img", params={"u": COVER_URL, "s": "big", "t": token})
    assert resp.status == 400


async def test_img_resizes_to_baseline_jpeg_and_caches(client, fetch_calls, token):
    for _ in range(2):
        resp = await client.get("/v1/img", params={"u": COVER_URL, "s": "200", "t": token})
        assert resp.status == 200
        assert resp.content_type == "image/jpeg"
        with Image.open(io.BytesIO(await resp.read())) as img:
            assert img.size == (200, 200)
            assert not img.info.get("progressive")
    assert fetch_calls == [COVER_URL]  # second request came from the disk cache


async def test_img_size_is_clamped(client, token):
    resp = await client.get("/v1/img", params={"u": COVER_URL, "s": "5000", "t": token})
    with Image.open(io.BytesIO(await resp.read())) as img:
        assert img.size == (400, 400)


async def test_img_upstream_failure_is_502(aiohttp_client, config, token, client):
    from symspot_relay.app import create_app

    async def broken_fetch(url: str) -> bytes:
        return b"not an image"

    other = await aiohttp_client(create_app(config, fetch=broken_fetch, background=False))
    # Same config dir, so the token paired on `client` works here too.
    resp = await other.get("/v1/img", params={"u": COVER_URL, "t": token})
    assert resp.status == 502


@pytest.mark.parametrize("side", [12000, 20000])
@pytest.mark.filterwarnings("ignore::PIL.Image.DecompressionBombWarning")
def test_resize_rejects_decompression_bomb(side):
    from symspot_relay.images import ImageTooLarge, resize_to_jpeg

    # A 1-bit PNG this size is tiny on the wire but hundreds of MB as RGB.
    # 12000^2 sits in the band where Pillow only warns; 20000^2 trips Pillow's own error.
    out = io.BytesIO()
    Image.new("1", (side, side)).save(out, "PNG")
    assert len(out.getvalue()) < 1024 * 1024
    with pytest.raises(ImageTooLarge):
        resize_to_jpeg(out.getvalue(), 200)


def test_ttlcache_stays_bounded_even_when_everything_is_fresh():
    from symspot_relay.api import TtlCache

    c = TtlCache()
    for i in range(500):
        c.put(f"k{i}", 3600.0, i)      # all fresh: expiry sweep alone would not shrink it
    assert len(c.entries) <= 300
    assert c.get("k499") == 499        # the newest entry survives
    assert c.get("k0") is None         # the soonest-expiring ones were dropped


def test_image_cache_trims_least_recently_used(tmp_path):
    import os
    import time

    cache = ImageCache(tmp_path, max_bytes=2500)
    for i in range(3):
        cache.put(f"https://i.scdn.co/{i}", 200, b"x" * 1000)
    # Make 0 the most recently used, so 1 is the oldest.
    old = time.time() - 100
    for i, age in ((0, 0), (1, 50), (2, 10)):
        os.utime(cache._path(f"https://i.scdn.co/{i}", 200), (old + 100 - age, old + 100 - age))
    assert cache.trim() == 1000
    assert cache.get("https://i.scdn.co/1", 200) is None
    assert cache.get("https://i.scdn.co/0", 200) is not None


async def test_image_fetch_does_not_follow_redirects(aiohttp_client, aiohttp_server, config):
    from aiohttp import web

    from symspot_relay.app import SERVICES_KEY, UpstreamError, create_app

    hits = []

    async def redirect(request):
        raise web.HTTPFound("/elsewhere")

    async def elsewhere(request):
        hits.append(request.path)
        return web.Response(body=png_bytes(8), content_type="image/png")

    upstream = web.Application()
    upstream.router.add_get("/cover", redirect)
    upstream.router.add_get("/elsewhere", elsewhere)
    server = await aiohttp_server(upstream)

    app = create_app(config, background=False)
    await aiohttp_client(app)  # runs startup, which opens the client session
    services = app[SERVICES_KEY]
    with pytest.raises(UpstreamError):
        await services.fetch(str(server.make_url("/cover")))
    assert hits == []


async def test_qml_served_without_caching(client):
    resp = await client.get("/qml/main.qml")
    assert resp.status == 200
    assert "QtQuick 1.1" in await resp.text()
    assert resp.headers["Cache-Control"] == "no-store"
    assert resp.headers["Content-Type"].startswith("text/plain")


async def test_qml_cannot_escape_its_folder(client):
    resp = await client.get("/qml/../secret.txt")
    assert resp.status in (403, 404)
    resp = await client.get("/qml/%2e%2e/secret.txt")
    assert resp.status in (403, 404)


async def test_refused_requests_and_phone_hello_are_logged_without_tokens(client, auth_headers, caplog):
    import logging

    caplog.set_level(logging.INFO, logger="symspot_relay.app")
    await client.get("/v1/health", headers=auth_headers)
    await client.get("/v1/home", headers={"X-Symspot-Token": "wrong-token"})
    text = caplog.text
    assert "phone connected" in text
    assert "/v1/home -> 401" in text or "/v1/home -> 403" in text
    assert "wrong-token" not in text and auth_headers["X-Symspot-Token"] not in text


async def test_json_body_over_64k_is_413(client):
    # Same cap as the discord/slack relays: every body here is small JSON.
    resp = await client.post("/v1/pair", json={"name": "x" * (70 * 1024)})
    assert resp.status == 413
    resp = await client.post("/v1/pair", json={"name": "Nokia N8"})
    assert resp.status == 200


def test_bad_numeric_env_var_is_a_clear_error(monkeypatch):
    import pytest

    from symspot_relay.config import Config

    monkeypatch.setenv("SYMSPOT_PORT", "nine")
    with pytest.raises(SystemExit, match="SYMSPOT_PORT must be a whole number"):
        Config.from_env()


async def test_every_response_carries_nosniff(client, auth_headers):
    r = await client.get("/v1/health")
    assert r.status == 200 and r.headers["X-Content-Type-Options"] == "nosniff"
    r = await client.get("/v1/health", headers=auth_headers)
    assert r.status == 200 and r.headers["X-Content-Type-Options"] == "nosniff"
    r = await client.get("/v1/home")                        # 401 answered by require_pairing
    assert r.status == 401 and r.headers["X-Content-Type-Options"] == "nosniff"
    r = await client.get("/v1/no-such-route", headers=auth_headers)  # 404 raised as HTTPException
    assert r.status == 404 and r.headers["X-Content-Type-Options"] == "nosniff"
