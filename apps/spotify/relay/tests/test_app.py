import io

import pytest
from PIL import Image

from symspot_relay.app import create_app
from symspot_relay.config import Config
from symspot_relay.images import is_allowed_image_url

COVER_URL = "https://i.scdn.co/image/ab67616d0000b273abcdef"


def png_bytes(size: int = 640) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (size, size), (29, 185, 84)).save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def qml_dir(tmp_path):
    d = tmp_path / "qml"
    d.mkdir()
    (d / "main.qml").write_text("import QtQuick 1.1\nItem {}\n")
    (tmp_path / "secret.txt").write_text("nope")
    return d


@pytest.fixture
def fetch_calls():
    return []


@pytest.fixture
async def client(aiohttp_client, tmp_path, qml_dir, fetch_calls):
    async def fake_fetch(url: str) -> bytes:
        fetch_calls.append(url)
        return png_bytes()

    config = Config(qml_dir=qml_dir, cache_dir=tmp_path / "cache")
    return await aiohttp_client(create_app(config, fetch=fake_fetch))


async def test_health(client):
    resp = await client.get("/v1/health")
    assert resp.status == 200
    body = await resp.json()
    assert body["ok"] is True and body["api"] == 1
    assert isinstance(body["time_ms"], int)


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


async def test_img_rejects_foreign_host(client, fetch_calls):
    resp = await client.get("/v1/img", params={"u": "https://example.com/a.jpg"})
    assert resp.status == 400
    assert fetch_calls == []


async def test_img_rejects_bad_size(client):
    resp = await client.get("/v1/img", params={"u": COVER_URL, "s": "big"})
    assert resp.status == 400


async def test_img_resizes_to_baseline_jpeg_and_caches(client, fetch_calls):
    for _ in range(2):
        resp = await client.get("/v1/img", params={"u": COVER_URL, "s": "200"})
        assert resp.status == 200
        assert resp.content_type == "image/jpeg"
        with Image.open(io.BytesIO(await resp.read())) as img:
            assert img.size == (200, 200)
            assert not img.info.get("progressive")
    assert fetch_calls == [COVER_URL]  # second request came from the disk cache


async def test_img_size_is_clamped(client):
    resp = await client.get("/v1/img", params={"u": COVER_URL, "s": "5000"})
    with Image.open(io.BytesIO(await resp.read())) as img:
        assert img.size == (400, 400)


async def test_img_upstream_failure_is_502(aiohttp_client, tmp_path, qml_dir):
    async def broken_fetch(url: str) -> bytes:
        return b"not an image"

    config = Config(qml_dir=qml_dir, cache_dir=tmp_path / "cache")
    client = await aiohttp_client(create_app(config, fetch=broken_fetch))
    resp = await client.get("/v1/img", params={"u": COVER_URL})
    assert resp.status == 502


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
