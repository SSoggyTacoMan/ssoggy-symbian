"""What the relay really sends to Sentry: the shipped init_sentry() on the real SDK, with a
transport that records the envelopes instead of posting them."""

import asyncio
import logging
import sys

import pytest
from aiohttp import ClientSession, web

from symspot_relay import observability

sentry_sdk = pytest.importorskip("sentry_sdk")
Transport = pytest.importorskip("sentry_sdk.transport").Transport

# One marker per way in. None of them may show up in anything that is sent.
SECRETS = {
    "pasted login address": "pasted-oauth-code",
    "local variable": "local-refresh-token",
    "phone token header": "header-phone-token",
    "authorization header": "header-spotify-token",
    "cookie": "cookie-value",
    "page it came from": "referring-page",
    "phone token in the URL": "query-phone-token",
    "code in the path": "KQ7M4HXT",
    "token in an exception": "exception-spotify-token",
    "token in a log line": "logged-phone-token",
    "client address": "203.0.113.77",
    "info log": "alice's N8",
    "search words": "sad-songs",
    "access token given to librespot": "argument-spotify-token",
    "user agent": "phone-user-agent",
    "client address (IPv6, short)": "2a00::1234",
}


@pytest.fixture
def sent(monkeypatch):
    envelopes = []

    class Recorder(Transport):
        def capture_envelope(self, envelope):
            envelopes.append(envelope.serialize().decode())

    init = sentry_sdk.init
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: init(transport=Recorder, **options))
    monkeypatch.setenv("SENTRY_DSN", "https://public@sentry.invalid/1")
    monkeypatch.setenv("SENTRY_TRACES_SAMPLE_RATE", "1")
    assert observability.init_sentry()

    def read():
        sentry_sdk.flush()
        return "\n".join(envelopes)

    yield read
    sentry_sdk.get_global_scope().set_client(None)


async def busy_minute(upstream_saw):
    """A setup request that calls upstream, logs, starts a program and then fails."""
    log = logging.getLogger("symspot_relay.test")
    log.setLevel(logging.INFO)

    async def upstream(request):
        upstream_saw.update(request.headers)
        return web.Response(text="ok")

    async def code_link(request):
        body = await request.json()
        kept = SECRETS["local variable"]
        log.info("paired %r", SECRETS["info log"])
        log.warning("stream failed for https://relay.example/v1/stream?t=%s from %s",
                    SECRETS["token in a log line"], SECRETS["client address"])
        log.warning("refused %s", SECRETS["client address (IPv6, short)"])
        async with ClientSession() as s:
            await s.get(f"http://127.0.0.1:{port}/v1/search", params={"q": SECRETS["search words"]})
        program = await asyncio.create_subprocess_exec(
            sys.executable, "-c", "", "--access-token", SECRETS["access token given to librespot"])
        await program.wait()
        raise RuntimeError(f"refused, sent Bearer {SECRETS['token in an exception']}", len(body), len(kept))

    app = web.Application()
    app.router.add_get("/v1/search", upstream)
    app.router.add_post("/c/{code}", code_link)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    port = runner.addresses[0][1]
    async with ClientSession() as s:
        r = await s.post(
            f"http://127.0.0.1:{port}/c/{SECRETS['code in the path']}",
            params={"t": SECRETS["phone token in the URL"]},
            json={"redirect": SECRETS["pasted login address"]},
            headers={"X-Symspot-Token": SECRETS["phone token header"], "Authorization": SECRETS["authorization header"],
                     "User-Agent": SECRETS["user agent"], "Cookie": "d=" + SECRETS["cookie"], "Referer": "http://relay/" + SECRETS["page it came from"]})
        assert r.status == 500
    await runner.cleanup()


def test_nothing_private_is_sent_and_the_report_is_still_useful(sent):
    asyncio.run(busy_minute({}))
    report = sent()
    assert [what for what, secret in SECRETS.items() if secret in report] == []
    # What is left has to be enough to find the bug: the error, where, on which route, after what.
    for useful in ("RuntimeError", "code_link", "/c/{code}", "stream failed", "/v1/search"):
        assert useful in report


def test_upstream_never_sees_sentry_headers(sent):
    saw = {}
    asyncio.run(busy_minute(saw))
    assert saw and not {"sentry-trace", "baggage"} & {name.lower() for name in saw}


def test_a_span_that_cannot_be_scrubbed_goes_out_empty(sent, monkeypatch):
    # The SDK sends the original span when the hook raises, so the hook must not.
    def broken(_text):
        raise ValueError("no")

    monkeypatch.setattr(observability, "redact", broken)
    with sentry_sdk.start_span(name="span-name", attributes={"url.full": "span-attribute"}):
        pass
    report = sent()
    assert "span-name" not in report and "span-attribute" not in report


def test_off_without_a_dsn(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    monkeypatch.setattr(sentry_sdk, "init", lambda **_options: pytest.fail("started without a DSN"))
    assert observability.init_sentry() is False


@pytest.mark.parametrize("environment, rate, expected", [
    ("", "", 0.1), ("development", "", 1.0), ("", "0.5", 0.5), ("", "2", 0.1), ("", "often", 0.1),
])
def test_sample_rate(monkeypatch, environment, rate, expected):
    options = {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **given: options.update(given))
    monkeypatch.setenv("SENTRY_DSN", "https://public@sentry.invalid/1")
    monkeypatch.setenv("SENTRY_ENVIRONMENT", environment)
    monkeypatch.setenv("SENTRY_TRACES_SAMPLE_RATE", rate)
    assert observability.init_sentry()
    assert options["traces_sample_rate"] == expected


@pytest.mark.parametrize("text, kept", [
    ("from 2a00::1234 port", "from [ip] port"), ("fe80::1%wlan0", "[ip]%wlan0"), ("[2001:db8::]:443", "[[ip]]:443"),
    ("from ::1", "from [ip]"), ("[::1]:8080", "[[ip]]:8080"), ("::ffff:10.0.0.1", "[ip][ip]"), ("rows[::2]", "rows[::2]"),
    ("at 12:30:45", "at 12:30:45"), ("rows[::-1]", "rows[::-1]"), ("std::string", "std::string"),
])
def test_addresses_are_scrubbed_and_code_is_not(text, kept):
    assert observability.scrub(text) == kept
