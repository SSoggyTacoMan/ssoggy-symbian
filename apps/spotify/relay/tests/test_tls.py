"""HTTPS: the relay's own certificate, real handshakes, and where the
fingerprint shows up."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import ssl
import stat

import pytest
from aiohttp import web
from cryptography import x509

from symspot_relay import tls
from symspot_relay.app import create_app
from symspot_relay.discovery import _Responder


def test_certificate_is_made_once_with_private_key(tmp_path):
    cert, key = tls.ensure_certificate(tmp_path / "tls")
    assert stat.S_IMODE(key.stat().st_mode) == 0o600
    first = tls.fingerprint(cert)
    assert len(first) == 64 and first == first.upper()
    assert len(tls.fingerprint_sha1(cert)) == 40
    # A second start reuses it: the phone's pin stays valid.
    again, _ = tls.ensure_certificate(tmp_path / "tls")
    assert tls.fingerprint(again) == first
    parsed = x509.load_pem_x509_certificate(cert.read_bytes())
    # Before 2050, so it's encoded as UTCTime (old TLS libraries).
    assert parsed.not_valid_after_utc.year < 2050


def test_short_fingerprint_groups_for_people():
    assert tls.short_fingerprint("ABCDEF0123456789FFFF") == "ABCD EF01 2345 6789"


async def _serve_tls(tmp_path):
    cert, key = tls.ensure_certificate(tmp_path / "tls")
    app = web.Application()
    app.router.add_get("/ping", lambda r: web.json_response({"ok": True}))
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0, ssl_context=tls.server_context(cert, key))
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    return runner, port, tls.fingerprint(cert)


async def _handshake(port, version, ciphers):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # the phone pins instead
    ctx.minimum_version = ctx.maximum_version = version
    ctx.set_ciphers(ciphers)
    reader, writer = await asyncio.open_connection("127.0.0.1", port, ssl=ctx)
    writer.write(b"GET /ping HTTP/1.0\r\nHost: x\r\n\r\n")
    await writer.drain()
    body = await reader.read()
    sslobj = writer.get_extra_info("ssl_object")
    der = sslobj.getpeercert(binary_form=True)
    info = (sslobj.version(), sslobj.cipher()[0], der)
    writer.close()
    return body, info


async def test_tls12_like_reborn_qt(tmp_path):
    import hashlib

    runner, port, fp = await _serve_tls(tmp_path)
    try:
        body, (version, cipher, der) = await _handshake(
            port, ssl.TLSVersion.TLSv1_2, "ECDHE-RSA-AES128-GCM-SHA256"
        )
    finally:
        await runner.cleanup()
    assert b'"ok": true' in body
    assert version == "TLSv1.2" and "GCM" in cipher
    # What the phone computes (SHA-256 of the DER cert) matches the setup page.
    assert hashlib.sha256(der).hexdigest().upper() == fp


async def test_tls10_like_stock_belle_qt(tmp_path):
    runner, port, _ = await _serve_tls(tmp_path)
    try:
        try:
            body, (version, cipher, _) = await _handshake(
                port, ssl.TLSVersion.TLSv1, "AES128-SHA:@SECLEVEL=0"
            )
        except (ssl.SSLError, ValueError) as exc:
            pytest.skip(f"this Python's OpenSSL can't do TLS 1.0 as a client: {exc}")
    finally:
        await runner.cleanup()
    assert b'"ok": true' in body
    assert version == "TLSv1" and cipher == "AES128-SHA"


async def test_health_and_setup_show_tls(aiohttp_client, config):
    config = dataclasses.replace(config, tls_port=8801)
    client = await aiohttp_client(create_app(config, background=False))
    health = await (await client.get("/v1/health")).json()
    assert health["tls_port"] == 8801
    status = await (await client.get("/setup/status")).json()
    fp = status["tls"]["fingerprint"]
    assert len(fp.replace(" ", "")) == 16
    assert len(status["tls"]["fingerprint_sha1"].replace(" ", "")) == 16
    page = await (await client.get("/setup")).text()
    assert 'id="tlsfp"' in page


async def test_no_tls_when_turned_off(client):
    health = await (await client.get("/v1/health")).json()
    assert health["tls_port"] is None


def test_discovery_reply_names_https_port():
    assert json.loads(_Responder(8800, 8801).reply)["tls_port"] == 8801
    assert "tls_port" not in json.loads(_Responder(8800).reply)
