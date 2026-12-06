"""The phone-test kit: the test tone, its stream route, the TLS details in
/v1/health and the phone's reports."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import ssl
import struct

import pytest
from aiohttp import web

from symspot_relay import diag, tls
from symspot_relay.app import create_app
from symspot_relay.audio import BYTES_PER_SECOND, AudioHub, StreamClosed


def test_tone_second_is_one_second_of_stereo_audio():
    data = diag.tone_second(1)
    assert len(data) == BYTES_PER_SECOND
    left, right = struct.unpack_from("<hh", data, 4 * 100)
    assert left == right and left != 0
    # Loud enough to hear, quiet enough not to clip.
    peak = max(abs(v) for v in struct.unpack(f"<{len(data) // 2}h", data))
    assert 2000 < peak < 32767


def test_tone_beeps_on_the_minute_and_changes_chord():
    assert diag.tone_second(60) != diag.tone_second(61)  # beep
    assert diag.tone_second(1) != diag.tone_second(diag.CHORD_SECONDS + 1)  # new chord
    assert diag.tone_second(1) == diag.tone_second(2)


def test_tone_minutes_are_clamped():
    assert diag.tone_minutes(None) == 30
    assert diag.tone_minutes("2") == 2
    assert diag.tone_minutes("0") == 1
    assert diag.tone_minutes("9999") == diag.MAX_MINUTES
    assert diag.tone_minutes("x") == 30


async def test_feed_tone_ends_the_stream_when_done():
    now = [0.0]

    async def sleep(seconds):
        now[0] += seconds

    hub = AudioHub(clock=lambda: now[0], sleep=sleep)
    client = hub.connect()
    await diag.feed_tone(hub, 1)  # nobody reads, so it only waits on the queue
    received = 0
    with pytest.raises(StreamClosed):
        while True:
            received += len(await client.get())
    assert received == BYTES_PER_SECOND


async def test_tone_stream_needs_pairing(client):
    resp = await client.get("/v1/stream", params={"test": "tone", "minutes": "1"})
    assert resp.status == 401


async def test_tone_stream_plays_without_spotify(client, token):
    resp = await client.get("/v1/stream", params={"test": "tone", "minutes": "1", "t": token})
    assert resp.status == 200
    assert resp.headers["X-Symspot-Format"] == "s16le;44100;2"
    # The start-up burst arrives at once.
    data = await asyncio.wait_for(resp.content.readexactly(BYTES_PER_SECOND), 3)
    assert data == diag.tone_second(0)
    resp.close()


async def test_aac_needs_ffmpeg(client, services, token):
    services.config = dataclasses.replace(services.config, ffmpeg=None)
    resp = await client.get("/v1/stream", params={"fmt": "aac", "test": "tone", "t": token})
    assert resp.status == 503
    assert "AAC needs ffmpeg" in await resp.text()


@pytest.mark.parametrize(("fmt", "check"), [("mp3", lambda b: b[:3] == b"ID3" or b[0] == 0xFF),
                                           ("aac", lambda b: b[0] == 0xFF and b[1] & 0xF6 == 0xF0)])
async def test_encoded_tone_streams(client, services, token, fmt, check):
    if not services.config.ffmpeg:
        pytest.skip("no ffmpeg here")
    resp = await client.get("/v1/stream", params={"fmt": fmt, "test": "tone", "minutes": "1", "t": token})
    assert resp.status == 200
    data = await asyncio.wait_for(resp.content.readexactly(4096), 10)
    assert check(data), data[:8]
    resp.close()


async def test_unknown_format_is_refused(client, token):
    resp = await client.get("/v1/stream", params={"fmt": "ogg", "t": token})
    assert resp.status == 400


async def test_health_has_no_tls_over_http(client):
    health = await (await client.get("/v1/health")).json()
    assert health["tls"] is None


async def test_health_reports_negotiated_tls(tmp_path, config):
    config = dataclasses.replace(config, tls_port=8801, config_dir=tmp_path / "c2")
    app = create_app(config, background=False)
    runner = web.AppRunner(app)
    await runner.setup()
    cert, key = tls.ensure_certificate(config.tls_dir)
    site = web.TCPSite(runner, "127.0.0.1", 0, ssl_context=tls.server_context(cert, key))
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        reader, writer = await asyncio.open_connection("127.0.0.1", port, ssl=ctx)
        writer.write(b"GET /v1/health HTTP/1.0\r\nHost: x\r\n\r\n")
        await writer.drain()
        raw = await reader.read()
        writer.close()
    finally:
        await runner.cleanup()
    health = json.loads(raw.split(b"\r\n\r\n", 1)[1])
    assert health["tls"]["protocol"] == "TLSv1.2"
    assert health["tls"]["cipher"]


async def test_report_is_saved_without_pairing(client, config):
    report = {"app": "0.3.0", "qt": "4.7.4", "ssl": True, "audio": [{"fmt": "pcm", "played_s": 1800, "stalls": 0}]}
    resp = await client.post("/v1/diag", json=report)
    assert resp.status == 200
    saved = (await resp.json())["saved"]
    body = json.loads((config.config_dir / "diag" / saved).read_text())
    assert body["report"] == report and body["from"]
    assert "pcm:1800s/0 stalls" in diag.summary(report)


async def test_report_must_be_a_small_json_object(client):
    assert (await client.post("/v1/diag", data=b"not json")).status == 400
    assert (await client.post("/v1/diag", json=[1, 2])).status == 400
    big = {"x": "a" * (diag.MAX_REPORT_BYTES + 1)}
    assert (await client.post("/v1/diag", json=big)).status == 413


def test_old_reports_are_trimmed(tmp_path):
    for i in range(diag.KEEP_REPORTS + 5):
        diag.save_report(tmp_path, {"n": i}, "phone")
    assert len(list(tmp_path.glob("*.json"))) == diag.KEEP_REPORTS


def test_summary_is_one_printable_line():
    line = diag.summary({"app": "1\r\nFAKE LOG \x1b[31m", "qt": "4.7"})
    assert "\n" not in line and "\x1b" not in line and "\r" not in line


async def test_deeply_nested_report_is_refused(client):
    raw = b"{\"a\":" + b"[" * 20000 + b"]" * 20000 + b"}"
    assert (await client.post("/v1/diag", data=raw)).status == 400


def test_unpaired_reports_only_from_the_lan():
    assert diag.is_lan_address("192.168.1.20") and diag.is_lan_address("127.0.0.1")
    assert diag.is_lan_address("fe80::1")
    assert not diag.is_lan_address("8.8.8.8") and not diag.is_lan_address("")


async def test_reports_are_rate_limited(client, services):
    limit = None
    for route in client.app.router.routes():
        handler = getattr(route.handler, "__self__", None)
        if handler is not None and hasattr(handler, "diag_limit"):
            limit = handler.diag_limit
    limit.kwargs = {"count": 2}
    assert (await client.post("/v1/diag", json={"n": 1})).status == 200
    assert (await client.post("/v1/diag", json={"n": 2})).status == 200
    assert (await client.post("/v1/diag", json={"n": 3})).status == 429


async def test_a_paired_phone_has_its_own_report_budget(client, auth_headers):
    for route in client.app.router.routes():
        handler = getattr(route.handler, "__self__", None)
        if handler is not None and hasattr(handler, "diag_limit"):
            handler.diag_limit.kwargs = {"count": 1}
    assert (await client.post("/v1/diag", json={"n": 1})).status == 200
    assert (await client.post("/v1/diag", json={"n": 2})).status == 429  # unpaired LAN sender used its budget
    assert (await client.post("/v1/diag", json={"n": 3}, headers=auth_headers)).status == 200


def test_rate_limits_forget_the_oldest_sender():
    limits = diag.RateLimits(count=1)
    limits.MAX_SENDERS = 2
    assert limits.allow("a") and limits.allow("b") and limits.allow("c")
    assert "a" not in limits.buckets and limits.allow("a")


def test_rate_limit_window_slides():
    now = [0.0]
    limit = diag.RateLimit(count=1, window=10, clock=lambda: now[0])
    assert limit.allow() and not limit.allow()
    now[0] = 11
    assert limit.allow()


async def test_unpaired_senders_share_one_overall_budget(client, auth_headers):
    for route in client.app.router.routes():
        handler = getattr(route.handler, "__self__", None)
        if handler is not None and hasattr(handler, "diag_unpaired"):
            handler.diag_unpaired.count = 1
    assert (await client.post("/v1/diag", json={"n": 1})).status == 200
    assert (await client.post("/v1/diag", json={"n": 2})).status == 429
    # A paired phone isn't held back by unpaired traffic.
    assert (await client.post("/v1/diag", json={"n": 3}, headers=auth_headers)).status == 200
