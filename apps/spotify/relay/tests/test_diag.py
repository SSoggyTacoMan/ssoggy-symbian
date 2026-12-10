"""The phone-test kit: the test tone, its stream route, the TLS details in
/v1/health and the phone's reports."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import ssl
import struct
from unittest.mock import Mock

import pytest
from aiohttp import web
from aiohttp.test_utils import make_mocked_request

from symspot_relay import diag, tls
from symspot_relay.api import ACCOUNT_KEY, PhoneApi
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
    clients = [hub.connect(), hub.connect()]
    await diag.feed_tone(hub, 2)
    assert not hub.clients
    for client in clients:
        received = bytearray()
        with pytest.raises(StreamClosed):
            async with asyncio.timeout(1):
                while True:
                    received.extend(await client.get())
        assert received == diag.tone_second(0) + diag.tone_second(1)


async def test_tone_stream_cleans_up_if_response_cannot_start(services, monkeypatch):
    started = asyncio.Event()
    producer = None
    request = make_mocked_request("GET", "/v1/stream?test=tone&minutes=3")
    account = services.main
    request[ACCOUNT_KEY] = account

    async def feed_tone(hub, seconds):
        nonlocal producer
        producer = (asyncio.current_task(), hub, seconds, len(hub.clients))
        started.set()
        await asyncio.Future()

    async def fail_prepare(response, request):
        await started.wait()
        raise ConnectionResetError

    monkeypatch.setattr(diag, "feed_tone", feed_tone)
    monkeypatch.setattr(web.StreamResponse, "prepare", fail_prepare)
    async with asyncio.timeout(2):
        await PhoneApi(services).stream(request)
        assert producer is not None
        task, hub, seconds, clients_at_start = producer
        with pytest.raises(asyncio.CancelledError):
            await asyncio.shield(task)
    assert seconds == 180
    assert clients_at_start == 1
    assert hub is not account.audio
    assert not hub.clients
    assert not account.audio.clients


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


@pytest.mark.parametrize("fmt,content_type", [("mp3", "audio/mpeg"), ("aac", "audio/aac")])
async def test_encoded_tone_streams(client, services, token, fmt, content_type):
    if not services.config.ffmpeg:
        pytest.skip("no ffmpeg here")
    resp = await client.get("/v1/stream", params={"fmt": fmt, "test": "tone", "minutes": "1", "t": token})
    assert resp.status == 200
    assert resp.content_type == content_type
    assert resp.headers["Cache-Control"] == "no-store"
    data = await asyncio.wait_for(resp.content.readexactly(4096), 10)
    if fmt == "mp3":
        assert data.startswith(b"ID3") or data[0] == 0xFF, data[:8]
    else:
        assert data[0] == 0xFF and data[1] & 0xF6 == 0xF0, data[:8]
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
        cipher = writer.get_extra_info("ssl_object").cipher()[0]
        writer.write(b"GET /v1/health HTTP/1.0\r\nHost: x\r\n\r\n")
        await writer.drain()
        raw = await reader.read()
        writer.close()
    finally:
        await runner.cleanup()
    health = json.loads(raw.split(b"\r\n\r\n", 1)[1])
    assert health["tls"]["protocol"] == "TLSv1.2"
    assert health["tls"]["cipher"] == cipher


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


@pytest.mark.parametrize("extra,status", [(0, 200), (1, 413)], ids=["at-limit", "over-limit"])
async def test_report_size_boundary(client, config, extra, status):
    body = '{"notes":"café"}'.encode()
    body += b" " * (diag.MAX_REPORT_BYTES - len(body) + extra)
    resp = await client.post("/v1/diag", data=body, headers={"Content-Type": "application/json"})
    assert resp.status == status
    directory = config.config_dir / "diag"
    if extra:
        assert not list(directory.glob("*.json"))
    else:
        saved = (await resp.json())["saved"]
        assert json.loads((directory / saved).read_text(encoding="utf-8"))["report"] == {"notes": "café"}


async def test_report_with_lone_surrogates_and_unicode_is_saved(client, config):
    report = {"notes": "café\ud800"}
    resp = await client.post("/v1/diag", json=report)
    assert resp.status == 200
    saved = (await resp.json())["saved"]
    assert json.loads((config.config_dir / "diag" / saved).read_text(encoding="utf-8"))["report"] == report


def report_request(remote, headers=None, chunks=(b'{"notes":"phone test"}',)):
    async def stream_chunks(_size):
        for chunk in chunks:
            yield chunk

    payload = Mock(iter_chunked=stream_chunks)
    return make_mocked_request("POST", "/v1/diag", headers=headers, payload=payload).clone(remote=remote)


async def test_report_reads_through_eof(services, config):
    request = report_request("192.168.1.20", chunks=(b'{"notes":"caf\xc3', b'\xa9"}'))
    resp = await PhoneApi(services).diag_report(request)
    assert resp.status == 200
    saved = json.loads(resp.body)["saved"]
    assert json.loads((config.config_dir / "diag" / saved).read_text(encoding="utf-8"))["report"] == {"notes": "café"}


async def test_report_size_limit_without_content_length(services, config):
    request = report_request("192.168.1.20", chunks=(b" " * diag.MAX_REPORT_BYTES, b" "))
    assert request.content_length is None
    with pytest.raises(web.HTTPRequestEntityTooLarge):
        await PhoneApi(services).diag_report(request)
    assert not list((config.config_dir / "diag").glob("*.json"))


def test_old_reports_are_trimmed(tmp_path):
    existing = [tmp_path / f"20000101-000000-{i:04x}.json" for i in range(diag.KEEP_REPORTS + 2)]
    for i, path in enumerate(existing):
        path.write_text("{}", encoding="utf-8")
        # The previous random suffix doesn't encode receipt order.
        os.utime(path, (100 - i, 100 - i))
    other_file = tmp_path / "notes.txt"
    other_file.touch()
    new_report = diag.save_report(tmp_path, {"n": 1}, "phone")
    assert set(tmp_path.glob("*.json")) == {*existing[:-3], new_report}
    assert other_file.exists()


def test_retention_uses_receipt_order_after_clock_rollback(tmp_path, monkeypatch):
    monkeypatch.setattr(diag, "KEEP_REPORTS", 2)
    stamps = iter(("20260101-000000", "20260101-000000", "20250101-000000", "20240101-000000"))
    monkeypatch.setattr(diag.time, "strftime", lambda _format: next(stamps))
    paths = [diag.save_report(tmp_path, {"n": i}, "phone") for i in range(4)]
    assert set(tmp_path.glob("*.json")) == set(paths[-2:])
    assert json.loads(paths[-1].read_text(encoding="utf-8"))["report"] == {"n": 3}


def test_summary_is_one_printable_line():
    line = diag.summary({"app": "1\r\nFAKE LOG \x1b[31m", "qt": "4.7"})
    assert "\n" not in line and "\x1b" not in line and "\r" not in line


def test_summary_uses_recent_runs_and_handles_incomplete_results():
    report = {"tls": {"error": "unavailable"}, "audio": [
        {"fmt": "old", "played_s": 1800, "stalls": 0},
        None,
        {"fmt": "aac", "played_s": 12},
        {"fmt": "pcm", "played_s": 0, "stalls": 0},
    ]}
    assert diag.summary(report) == "tls=unavailable aac:12s/? stalls pcm:0s/0 stalls"
    assert len(diag.summary({"app": "x" * 1000})) == 300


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


async def test_unpaired_senders_share_one_overall_budget(services, auth_headers):
    api = PhoneApi(services)
    api.diag_unpaired = diag.RateLimit(count=1)
    assert (await api.diag_report(report_request("192.168.1.20"))).status == 200
    blocked = await api.diag_report(report_request("192.168.1.21"))
    assert blocked.status == 429
    assert json.loads(blocked.body)["error"] == "rate_limited"
    assert (await api.diag_report(report_request("192.168.1.21", auth_headers))).status == 200


async def test_report_from_outside_lan_requires_valid_pairing(services, config, auth_headers):
    api = PhoneApi(services)
    remote = "8.8.8.8"  # Simulated peer address; no network traffic goes to it.
    denied = await api.diag_report(report_request(remote, {"X-Symspot-Token": "invalid"}))
    assert denied.status == 401
    assert json.loads(denied.body)["error"] == "unpaired"
    directory = config.config_dir / "diag"
    assert not list(directory.glob("*.json"))

    accepted = await api.diag_report(report_request(remote, auth_headers))
    assert accepted.status == 200
    saved = json.loads(accepted.body)["saved"]
    assert json.loads((directory / saved).read_text(encoding="utf-8"))["from"] == remote


def test_markdown_excerpt_quotes_measurements_without_judging(tmp_path, monkeypatch):
    monkeypatch.setattr(diag.time, "strftime", lambda _format: "20261210-101500")
    report = {"app": "1.4", "qt": "4.7.4", "tls": {"protocol": "TLSv1", "cipher": "AES128-SHA", "ms": 900},
              "audio": [{"fmt": "mp3", "minutes": 10, "played_s": 600, "stalls": 0, "underruns": None, "end": "finished"}],
              "keys": {"available": True, "volume_up": 2, "next": 1},
              "frames": {"samples": 90, "avg_fps": 24, "worst_ms": 120, "lite": True}}
    path = diag.save_report(tmp_path, report, "phone")
    md = path.with_suffix(".md").read_text(encoding="utf-8")
    assert "| T1 HTTPS to the relay | TLSv1 AES128-SHA 900 ms | 2026-12-10 |" in md
    assert "| A MP3 long play | 600 s of 10 min, 0 stalls" in md
    assert "M frame meter" in md
    assert "pass" not in md.replace("pass/fail", "")


def test_markdown_excerpt_cannot_break_the_table():
    md = diag.hardware_excerpt({"tls": {"error": "x | y\n| injected |"}}, "20261210-000000")
    assert md.count("\n") == 4  # comment, header, rule, one row
    assert "| injected" not in md


def test_old_excerpts_go_with_their_reports(tmp_path, monkeypatch):
    monkeypatch.setattr(diag, "KEEP_REPORTS", 1)
    first = diag.save_report(tmp_path, {}, "phone")
    diag.save_report(tmp_path, {}, "phone")
    assert not first.with_suffix(".md").exists()
    assert len(list(tmp_path.glob("*.md"))) == 1
